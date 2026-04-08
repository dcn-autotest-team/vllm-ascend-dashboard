#!/usr/bin/env python3
"""
数据目录监控服务
自动监控指定目录下的 Excel 文件变化，自动导入更新
"""

import time
import json
import hashlib
import threading
from pathlib import Path
from datetime import datetime
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler, FileCreatedEvent, FileModifiedEvent

# 导入数据处理模块
import import_baseline

# 配置
DATA_DIR = Path(__file__).parent / 'data'
WATCH_DIR = Path('F:/资料/2025/性能数据')  # 监控的目录
STATE_FILE = DATA_DIR / 'sync_state.json'  # 同步状态记录

class DataSyncHandler(FileSystemEventHandler):
    """文件变化处理器"""

    def __init__(self, callback=None):
        self.callback = callback
        self.last_sync = {}
        self.load_state()

    def load_state(self):
        """加载同步状态"""
        if STATE_FILE.exists():
            try:
                with open(STATE_FILE, 'r', encoding='utf-8') as f:
                    self.last_sync = json.load(f)
            except (json.JSONDecodeError, IOError):
                self.last_sync = {}

    def save_state(self):
        """保存同步状态"""
        with open(STATE_FILE, 'w', encoding='utf-8') as f:
            json.dump(self.last_sync, f, ensure_ascii=False, indent=2)

    def get_file_hash(self, filepath):
        """计算文件哈希"""
        try:
            with open(filepath, 'rb') as f:
                return hashlib.md5(f.read()).hexdigest()
        except Exception:
            return None

    def on_created(self, event):
        """文件创建事件"""
        if event.is_directory:
            return
        if event.src_path.endswith(('.xlsx', '.xls')):
            self.handle_file_change(event.src_path, 'created')

    def on_modified(self, event):
        """文件修改事件"""
        if event.is_directory:
            return
        if event.src_path.endswith(('.xlsx', '.xls')):
            self.handle_file_change(event.src_path, 'modified')

    def handle_file_change(self, filepath, event_type):
        """处理文件变化"""
        filepath = Path(filepath)
        file_hash = self.get_file_hash(filepath)

        # 检查是否已处理过
        str_path = str(filepath)
        if str_path in self.last_sync:
            if self.last_sync[str_path].get('hash') == file_hash:
                return  # 哈希相同，跳过

        print(f"\n[{datetime.now().strftime('%H:%M:%S')}] 检测到文件{event_type}: {filepath.name}")

        # 导入数据
        try:
            records = import_baseline.import_excel_file(filepath, filepath.stem)
            if records:
                # 合并到主数据
                self.merge_records(records, filepath)

                # 更新状态
                self.last_sync[str_path] = {
                    'hash': file_hash,
                    'last_sync': datetime.now().isoformat(),
                    'records': len(records)
                }
                self.save_state()

                print(f"  导入成功: {len(records)} 条记录")

                if self.callback:
                    self.callback(filepath, records)
        except Exception as e:
            print(f"  导入失败: {e}")

    def merge_records(self, new_records, source_file):
        """合并新记录到主数据"""
        baseline_file = DATA_DIR / 'baseline.json'
        full_file = DATA_DIR / 'baseline_full.json'

        # 加载现有数据
        existing = []
        if baseline_file.exists():
            with open(baseline_file, 'r', encoding='utf-8') as f:
                existing = json.load(f)

        # 获取现有数据的来源
        existing_sources = set()
        for r in existing:
            raw = r.get('_raw', {})
            src = raw.get('source', '')
            if src:
                existing_sources.add(src)

        # 检查是否需要替换
        source_name = source_file.stem
        if source_name in str(existing_sources):
            # 移除旧数据
            existing = [r for r in existing if source_name not in str(r.get('_raw', {}).get('source', ''))]

        # 合并新数据
        simplified = import_baseline.simplify_for_display(new_records)
        existing = simplified + existing  # 新数据在前

        # 排序
        existing.sort(key=lambda x: x.get('throughput', 0) or 0, reverse=True)

        # 保存
        with open(baseline_file, 'w', encoding='utf-8') as f:
            json.dump(existing, f, ensure_ascii=False, indent=2)

        print(f"  数据已合并，总计: {len(existing)} 条")


class DataWatcher:
    """数据监控器"""

    def __init__(self, watch_dir=None, callback=None):
        self.watch_dir = Path(watch_dir or WATCH_DIR)
        self.callback = callback
        self.observer = None
        self.handler = None
        self.running = False

    def start(self):
        """启动监控"""
        if not self.watch_dir.exists():
            print(f"监控目录不存在: {self.watch_dir}")
            return False

        self.handler = DataSyncHandler(self.callback)
        self.observer = Observer()
        self.observer.schedule(self.handler, str(self.watch_dir), recursive=False)
        self.observer.start()
        self.running = True

        print(f"开始监控目录: {self.watch_dir}")
        return True

    def stop(self):
        """停止监控"""
        if self.observer:
            self.observer.stop()
            self.observer.join()
        self.running = False
        print("监控已停止")

    def scan_once(self):
        """单次扫描"""
        if not self.watch_dir.exists():
            print(f"监控目录不存在: {self.watch_dir}")
            return

        print(f"扫描目录: {self.watch_dir}")
        handler = DataSyncHandler()

        for f in self.watch_dir.glob('*.xlsx'):
            handler.handle_file_change(str(f), 'scan')

        print("扫描完成")


# 全局监控器实例
_watcher = None


def start_watcher():
    """启动全局监控器"""
    global _watcher
    if _watcher is None or not _watcher.running:
        _watcher = DataWatcher()
        return _watcher.start()
    return True


def stop_watcher():
    """停止全局监控器"""
    global _watcher
    if _watcher:
        _watcher.stop()


def scan_data_dir():
    """扫描数据目录"""
    watcher = DataWatcher()
    watcher.scan_once()


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='数据目录监控')
    parser.add_argument('--scan', action='store_true', help='单次扫描')
    parser.add_argument('--watch', action='store_true', help='持续监控')
    args = parser.parse_args()

    if args.scan:
        scan_data_dir()
    elif args.watch:
        watcher = DataWatcher()
        if watcher.start():
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                watcher.stop()
    else:
        parser.print_help()
