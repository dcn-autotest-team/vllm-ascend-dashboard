#!/usr/bin/env python3
"""
Ascend Dashboard 后端服务
提供数据持久化 API + 定时更新任务
"""

import json
import os
import subprocess
import sys
import threading
import time
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
import urllib.request
import urllib.error

app = Flask(__name__, static_folder='static')
CORS(app)

# 数据目录
DATA_DIR = Path(__file__).parent / 'data'
DATA_DIR.mkdir(exist_ok=True)

# 数据文件
PERF_DATA_FILE = DATA_DIR / 'performance.json'
MODELS_DATA_FILE = DATA_DIR / 'models.json'
TIMELINE_DATA_FILE = DATA_DIR / 'timeline.json'
ISSUES_CACHE_FILE = DATA_DIR / 'issues_cache.json'
STATS_CACHE_FILE = DATA_DIR / 'stats_cache.json'
BASELINE_DATA_FILE = DATA_DIR / 'baseline.json'
SYNC_STATE_FILE = DATA_DIR / 'sync_state.json'
WATCH_DIR = Path('F:/资料/2025/性能数据')

# 线程锁 — 防止并发读写同一个 JSON 文件
_file_locks: dict[str, threading.Lock] = {}


def _get_lock(file_path: Path) -> threading.Lock:
    key = str(file_path)
    if key not in _file_locks:
        _file_locks[key] = threading.Lock()
    return _file_locks[key]


def load_json(file_path: Path, default=None):
    """加载 JSON 文件（线程安全）"""
    if default is None:
        default = []
    if not file_path.exists():
        return default
    with _get_lock(file_path):
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            return default


def save_json(file_path: Path, data):
    """保存 JSON 文件（线程安全，原子写入）"""
    with _get_lock(file_path):
        tmp = file_path.with_suffix('.tmp')
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        tmp.replace(file_path)  # 原子替换


# ==================== GitHub API ====================

GITHUB_API = 'https://api.github.com'

def fetch_github(endpoint):
    """获取 GitHub API 数据"""
    url = GITHUB_API + endpoint
    try:
        req = urllib.request.Request(url, headers={
            'Accept': 'application/vnd.github.v3+json',
            'User-Agent': 'Ascend-Dashboard/1.0'
        })
        with urllib.request.urlopen(req, timeout=30) as res:
            return json.loads(res.read().decode('utf-8'))
    except Exception as e:
        print(f"GitHub API error: {e}")
        return None


def fetch_all_github_data():
    """从 GitHub 获取所有动态数据"""
    print(f"[{datetime.now()}] 开始从 GitHub 获取数据...")

    data = {
        'issues': [],
        'timeline': [],
        'stats': {
            'open_issues': 0,
            'merged_prs': 0,
            'updated': datetime.now().isoformat()
        }
    }

    # 获取 Issues
    issues = fetch_github('/repos/vllm-project/vllm-ascend/issues?state=open&per_page=10')
    if issues:
        data['issues'] = [{
            'id': i['id'],
            'number': i['number'],
            'title': i['title'],
            'html_url': i['html_url'],
            'labels': [l['name'] for l in i.get('labels', [])],
            'created_at': i['created_at'],
            'user': i['user']['login']
        } for i in issues]
        data['stats']['open_issues'] = len(issues)

    # 获取已合并 PR (用于时间线)
    prs = fetch_github('/repos/vllm-project/vllm-ascend/pulls?state=closed&sort=updated&per_page=20')
    if prs:
        merged = [p for p in prs if p.get('merged_at')]
        data['timeline'] = [{
            'number': p['number'],
            'title': p['title'],
            'merged_at': p['merged_at'],
            'user': p['user']['login'],
            'html_url': p['html_url']
        } for p in merged[:8]]

    # 获取已合并 PR 总数
    search = fetch_github('/search/issues?q=repo:vllm-project/vllm-ascend+is:pr+is:merged')
    if search:
        data['stats']['merged_prs'] = search.get('total_count', 0)

    # 保存数据
    save_json(ISSUES_CACHE_FILE, {'items': data['issues'], 'updated': datetime.now().isoformat()})
    save_json(TIMELINE_DATA_FILE, data['timeline'])
    save_json(STATS_CACHE_FILE, data['stats'])

    print(f"[{datetime.now()}] 数据更新完成: {len(data['issues'])} issues, {len(data['timeline'])} PRs")
    return data


# ==================== 定时任务 ====================

def schedule_daily_update():
    """每天 00:00 更新数据的定时任务"""
    while True:
        now = datetime.now()
        # 计算到下一个 00:00 的时间
        next_run = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        sleep_seconds = (next_run - now).total_seconds()

        print(f"[定时任务] 下次更新时间: {next_run} (等待 {int(sleep_seconds/3600)} 小时)")

        time.sleep(sleep_seconds)
        fetch_all_github_data()


def start_scheduler():
    """启动定时任务线程（仅在主进程中启动，避免 debug reloader 重复）"""
    if os.environ.get('FLASK_RUN_FROM_CLI') and os.environ.get('WERKZEUG_RUN_MAIN') != 'true':
        return
    # 启动时立即更新一次
    threading.Thread(target=fetch_all_github_data, daemon=True).start()

    # 启动定时任务
    scheduler_thread = threading.Thread(target=schedule_daily_update, daemon=True)
    scheduler_thread.start()
    print("[定时任务] 已启动，每天 00:00 自动更新数据")


# ==================== 性能数据 API ====================

@app.route('/api/performance', methods=['GET'])
def get_performance():
    """获取所有性能数据"""
    data = load_json(PERF_DATA_FILE, [])
    return jsonify({'success': True, 'data': data, 'count': len(data)})


@app.route('/api/performance', methods=['POST'])
def add_performance():
    """添加性能数据"""
    new_record = request.get_json(silent=True)
    if not new_record or not isinstance(new_record, dict):
        return jsonify({'success': False, 'error': 'Invalid JSON body'}), 400

    # 添加 ID 和时间戳
    data = load_json(PERF_DATA_FILE, [])
    new_record['id'] = max([d.get('id', 0) for d in data], default=0) + 1
    new_record['created_at'] = datetime.now().isoformat()

    if 'date' not in new_record or not new_record['date']:
        new_record['date'] = datetime.now().strftime('%Y-%m-%d')

    data.insert(0, new_record)
    save_json(PERF_DATA_FILE, data)

    return jsonify({'success': True, 'data': new_record, 'count': len(data)})


@app.route('/api/performance/<int:record_id>', methods=['DELETE'])
def delete_performance(record_id):
    """删除性能数据"""
    data = load_json(PERF_DATA_FILE, [])
    data = [d for d in data if d.get('id') != record_id]
    save_json(PERF_DATA_FILE, data)
    return jsonify({'success': True, 'count': len(data)})


@app.route('/api/performance/<int:record_id>', methods=['PUT'])
def update_performance(record_id):
    """更新性能数据"""
    updated = request.get_json(silent=True)
    if not updated or not isinstance(updated, dict):
        return jsonify({'success': False, 'error': 'Invalid JSON body'}), 400
    data = load_json(PERF_DATA_FILE, [])

    for i, d in enumerate(data):
        if d.get('id') == record_id:
            updated['id'] = record_id
            updated['updated_at'] = datetime.now().isoformat()
            data[i] = updated
            save_json(PERF_DATA_FILE, data)
            return jsonify({'success': True, 'data': updated})

    return jsonify({'success': False, 'error': 'Record not found'}), 404


@app.route('/api/performance/import', methods=['POST'])
def import_performance():
    """批量导入数据"""
    records = request.get_json()
    if not isinstance(records, list):
        return jsonify({'success': False, 'error': 'Expected array'}), 400

    data = load_json(PERF_DATA_FILE, [])
    max_id = max([d.get('id', 0) for d in data], default=0)

    for record in records:
        max_id += 1
        record['id'] = max_id
        record['created_at'] = datetime.now().isoformat()
        if 'date' not in record or not record['date']:
            record['date'] = datetime.now().strftime('%Y-%m-%d')
        data.append(record)

    save_json(PERF_DATA_FILE, data)
    return jsonify({'success': True, 'imported': len(records), 'total': len(data)})


# ==================== 模型数据 API ====================

@app.route('/api/models', methods=['GET'])
def get_models():
    """获取模型列表"""
    data = load_json(MODELS_DATA_FILE, [])
    return jsonify({'success': True, 'data': data, 'count': len(data)})


@app.route('/api/models', methods=['POST'])
def save_models():
    """保存模型列表"""
    data = request.get_json(silent=True)
    if not isinstance(data, list):
        return jsonify({'success': False, 'error': 'Expected array'}), 400
    save_json(MODELS_DATA_FILE, data)
    return jsonify({'success': True, 'count': len(data)})


# ==================== 时间线数据 API ====================

@app.route('/api/timeline', methods=['GET'])
def get_timeline():
    """获取时间线数据"""
    data = load_json(TIMELINE_DATA_FILE, [])
    return jsonify({'success': True, 'data': data, 'count': len(data)})


@app.route('/api/timeline', methods=['POST'])
def add_timeline():
    """添加时间线事件"""
    new_event = request.get_json()
    data = load_json(TIMELINE_DATA_FILE, [])

    new_event['id'] = max([d.get('id', 0) for d in data], default=0) + 1
    new_event['created_at'] = datetime.now().isoformat()

    data.insert(0, new_event)
    save_json(TIMELINE_DATA_FILE, data)

    return jsonify({'success': True, 'data': new_event})


# ==================== Issues 缓存 API ====================

@app.route('/api/issues-cache', methods=['GET'])
def get_issues_cache():
    """获取缓存的 Issues"""
    data = load_json(ISSUES_CACHE_FILE, {'items': [], 'updated': None})
    return jsonify({'success': True, **data})


@app.route('/api/issues-cache', methods=['POST'])
def save_issues_cache():
    """缓存 Issues 数据"""
    data = request.get_json()
    cache = {
        'items': data,
        'updated': datetime.now().isoformat()
    }
    save_json(ISSUES_CACHE_FILE, cache)
    return jsonify({'success': True, 'count': len(data)})


# ==================== 统计数据 API ====================

@app.route('/api/stats', methods=['GET'])
def get_stats():
    """获取统计数据"""
    data = load_json(STATS_CACHE_FILE, {
        'open_issues': 0,
        'merged_prs': 0,
        'updated': None
    })
    return jsonify({'success': True, **data})


# ==================== 手动更新 API ====================

@app.route('/api/update', methods=['POST'])
def manual_update():
    """手动触发数据更新"""
    data = fetch_all_github_data()
    return jsonify({
        'success': True,
        'issues': len(data['issues']),
        'timeline': len(data['timeline']),
        'stats': data['stats']
    })


# ==================== 性能基线数据 API ====================

@app.route('/api/baseline', methods=['GET'])
def get_baseline():
    """获取性能基线数据"""
    data = load_json(BASELINE_DATA_FILE, [])

    # 支持筛选参数
    model = request.args.get('model')
    hardware = request.args.get('hardware')
    dtype = request.args.get('dtype')
    cards = request.args.get('cards')

    if model:
        data = [d for d in data if model.lower() in (d.get('model', '') or '').lower()]
    if hardware:
        data = [d for d in data if hardware.lower() in (d.get('hardware', '') or '').lower()]
    if dtype:
        data = [d for d in data if dtype == d.get('dtype')]
    if cards:
        data = [d for d in data if int(cards) == d.get('cards')]

    return jsonify({'success': True, 'data': data, 'count': len(data)})


@app.route('/api/baseline/update', methods=['POST'])
def update_baseline():
    """手动更新性能基线数据"""
    try:
        # 运行更新脚本
        result = subprocess.run(
            [sys.executable, 'import_baseline.py'],
            cwd=str(Path(__file__).parent),
            capture_output=True,
            text=True,
            timeout=120
        )

        if result.returncode == 0:
            # 重新加载数据
            data = load_json(BASELINE_DATA_FILE, [])
            return jsonify({
                'success': True,
                'message': '数据更新成功',
                'count': len(data),
                'output': result.stdout[-500:] if len(result.stdout) > 500 else result.stdout
            })
        else:
            return jsonify({
                'success': False,
                'error': '更新失败',
                'output': result.stderr[-500:] if len(result.stderr) > 500 else result.stderr
            }), 500

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/baseline/stats', methods=['GET'])
def get_baseline_stats():
    """获取性能基线统计信息"""
    data = load_json(BASELINE_DATA_FILE, [])

    models = Counter(d.get('model', 'Unknown') for d in data)
    hardwares = Counter(d.get('hardware', 'Unknown') for d in data)
    dtypes = Counter(d.get('dtype', 'Unknown') for d in data)
    sources = Counter(d.get('source', 'Unknown') for d in data)

    return jsonify({
        'success': True,
        'total': len(data),
        'models': dict(models.most_common()),
        'hardwares': dict(hardwares.most_common()),
        'dtypes': dict(dtypes.most_common()),
        'sources': dict(sources.most_common())
    })


# ==================== 数据同步监控 ====================

@app.route('/api/sync/status', methods=['GET'])
def get_sync_status():
    """获取同步状态"""
    # 获取监控目录文件列表
    watch_files = []
    if WATCH_DIR.exists():
        for f in WATCH_DIR.glob('*.xlsx'):
            stat = f.stat()
            watch_files.append({
                'name': f.name,
                'size': round(stat.st_size / 1024, 1),
                'modified': datetime.fromtimestamp(stat.st_mtime).strftime('%Y-%m-%d %H:%M'),
                'path': str(f)
            })

    # 获取同步状态
    sync_state = load_json(SYNC_STATE_FILE, {})

    # 合并状态
    for wf in watch_files:
        path = wf['path']
        if path in sync_state:
            wf['synced'] = True
            wf['sync_time'] = sync_state[path].get('last_sync', '')
            wf['records'] = sync_state[path].get('records', 0)
        else:
            wf['synced'] = False

    return jsonify({
        'success': True,
        'watch_dir': str(WATCH_DIR),
        'watch_dir_exists': WATCH_DIR.exists(),
        'files': watch_files,
        'total_files': len(watch_files),
        'synced_files': len([f for f in watch_files if f.get('synced')])
    })


@app.route('/api/sync/scan', methods=['POST'])
def trigger_scan():
    """手动触发扫描"""
    try:
        import data_watcher
        data_watcher.scan_data_dir()

        # 重新加载数据
        data = load_json(BASELINE_DATA_FILE, [])
        return jsonify({
            'success': True,
            'message': '扫描完成',
            'total': len(data)
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/sync/file', methods=['POST'])
def sync_single_file():
    """同步单个文件"""
    filepath = request.json.get('path', '')
    if not filepath:
        return jsonify({'success': False, 'error': '缺少文件路径'}), 400

    try:
        import import_baseline
        p = Path(filepath)
        if not p.exists():
            return jsonify({'success': False, 'error': f'文件不存在: {filepath}'}), 404

        # 确定来源名称（用于匹配）
        filename = p.stem
        if 'vLLM' in filename or 'vllm' in filename:
            source_match = 'vLLM'
        elif 'MindIE' in filename:
            source_match = 'MindIE'
        else:
            source_match = filename

        # 获取新数据
        records = import_baseline.import_excel_file(p, p.stem)

        if records:
            # 加载现有数据
            existing = load_json(BASELINE_DATA_FILE, [])

            # 移除相同来源的旧数据
            def matches_source(r):
                src = str(r.get('_raw', {}).get('source', r.get('source', '')))
                return source_match in src

            existing = [r for r in existing if not matches_source(r)]

            # 简化新数据
            simplified = import_baseline.simplify_for_display(records)

            # 合并（新数据在前）
            all_data = simplified + existing

            # 排序
            all_data.sort(key=lambda x: x.get('throughput', 0) or 0, reverse=True)

            # 保存
            save_json(BASELINE_DATA_FILE, all_data)

            return jsonify({
                'success': True,
                'records': len(records),
                'total': len(all_data),
                'removed': len([r for r in load_json(BASELINE_DATA_FILE, []) if matches_source(r)]),
                'message': f'成功导入 {len(records)} 条记录'
            })
        else:
            return jsonify({'success': False, 'error': '未找到有效数据'}), 400

    except Exception as e:
        import traceback
        return jsonify({'success': False, 'error': str(e), 'trace': traceback.format_exc()[-500:]}), 500


# ==================== 静态文件服务 ====================

@app.route('/')
def index():
    return send_from_directory('static', 'index.html')


@app.route('/<path:path>')
def serve_static(path):
    return send_from_directory('static', path)


# ==================== 初始化示例数据 ====================

def init_sample_data():
    """初始化示例性能数据"""
    if PERF_DATA_FILE.exists():
        return

    sample_data = [
        {'model': 'Qwen3-72B', 'size': '72B', 'hardware': 'Atlas 800I A2',
         'throughput': 88, 'ttft': 115, 'batchSize': 32, 'tpSize': 4,
         'dtype': 'BF16', 'memory': 145, 'inputLen': 2048, 'outputLen': 256,
         'maxSeq': 8192, 'contributor': 'qwen-team', 'date': '2026-04-02',
         'notes': 'TP=4, 长上下文'},
        {'model': 'Qwen3-72B', 'size': '72B', 'hardware': 'Atlas 800I A2',
         'throughput': 142, 'ttft': 78, 'batchSize': 48, 'tpSize': 4,
         'dtype': 'W8A8', 'memory': 78, 'inputLen': 1024, 'outputLen': 128,
         'maxSeq': 4096, 'contributor': 'qwen-team', 'date': '2026-04-01',
         'notes': 'W8A8量化, 性能+60%'},
        {'model': 'DeepSeek-V3-671B', 'size': '671B MoE', 'hardware': 'Atlas A3 Training',
         'throughput': 32, 'ttft': 420, 'batchSize': 12, 'tpSize': 8,
         'dtype': 'W8A8', 'memory': 485, 'inputLen': 4096, 'outputLen': 1024,
         'maxSeq': 65536, 'contributor': 'ds-team', 'date': '2026-03-20',
         'notes': 'MoE, TP=8, EP=2'},
    ]

    for i, record in enumerate(sample_data, 1):
        record['id'] = i
        record['created_at'] = datetime.now().isoformat()

    save_json(PERF_DATA_FILE, sample_data)
    print(f"Initialized sample data: {PERF_DATA_FILE}")


if __name__ == '__main__':
    init_sample_data()
    print("=" * 50)
    print("Ascend Dashboard Server")
    print("=" * 50)
    print(f"Data directory: {DATA_DIR}")
    print("API endpoints:")
    print("  GET    /api/performance      - List all records")
    print("  POST   /api/performance      - Add new record")
    print("  DELETE /api/performance/<id> - Delete record")
    print("  PUT    /api/performance/<id> - Update record")
    print("  POST   /api/performance/import - Batch import")
    print("  GET    /api/issues-cache     - Get cached issues")
    print("  GET    /api/timeline         - Get timeline data")
    print("  GET    /api/stats            - Get statistics")
    print("  POST   /api/update           - Manual update data")
    print("=" * 50)

    # 启动定时任务
    start_scheduler()

    app.run(host='0.0.0.0', port=5000, debug=True)
