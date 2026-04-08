#!/usr/bin/env python3
"""
性能基线数据导入脚本
将 Excel 数据转换为易读的 JSON 格式
"""

import pandas as pd
import json
from pathlib import Path
import re

DATA_DIR = Path(__file__).parent / 'data'
DATA_DIR.mkdir(exist_ok=True)

# 列名映射（转换为易读名称）
COLUMN_MAP = {
    '*模型名称': 'model',
    '模型名称': 'model',
    '*产品组合': 'product',
    '产品组合': 'product',
    '*设备信息': 'device',
    '设备信息': 'device',
    '*总卡数': 'cards',
    '总卡数': 'cards',
    '数据格式': 'dtype',
    '并行策略': 'parallel',
    '*平均输入': 'input_tokens',
    '平均输入': 'input_tokens',
    '*平均输出': 'output_tokens',
    '平均输出': 'output_tokens',
    '*总请求数': 'total_requests',
    '总请求数': 'total_requests',
    '最大并发数': 'max_concurrent',
    '*TTFT平均(ms)': 'ttft_ms',
    'TTFT平均(ms)': 'ttft_ms',
    '*TPOT平均(ms)': 'tpot_ms',
    'TPOT平均(ms)': 'tpot_ms',
    '*E2E时间(s)': 'e2e_time_s',
    'E2E时间(s)': 'e2e_time_s',
    '*输出吞吐(tps)': 'output_tps',
    '输出吞吐(tps)': 'output_tps',
    '*单卡输出吞吐(tps)': 'single_card_tps',
    '单卡输出吞吐(tps)': 'single_card_tps',
    '*E2E吞吐(tps)': 'e2e_tps',
    'E2E吞吐(tps)': 'e2e_tps',
    'E2E总吞吐(tps)': 'e2e_tps',
    '*单卡E2E吞吐(tps)': 'single_card_e2e_tps',
    '单卡E2E吞吐(tps)': 'single_card_e2e_tps',
    '单卡E2E总吞吐(tps)': 'single_card_e2e_tps',
    '*QPS': 'qps',
    'QPS': 'qps',
    'QPM': 'qpm',
    '*软件版本': 'software',
    '软件版本': 'software',
    '参数配置': 'config',
}

def clean_column_name(col):
    """清理列名"""
    if pd.isna(col):
        return None
    col = str(col).strip()
    return COLUMN_MAP.get(col, col.lower().replace(' ', '_').replace('*', ''))

def extract_config_info(config_str):
    """从配置字符串中提取关键信息"""
    if pd.isna(config_str) or not config_str:
        return {}

    config = {}
    config_str = str(config_str)

    # 提取 max-model-len
    match = re.search(r'max-model-len\s*(\d+)', config_str)
    if match:
        config['max_seq_len'] = int(match.group(1))

    # 提取 max-num-seqs
    match = re.search(r'max-num-seqs\s*(\d+)', config_str)
    if match:
        config['max_seqs'] = int(match.group(1))

    return config

def parse_row(row, columns, source, sheet_name):
    """解析一行数据"""
    record = {
        'source': source,
        'sheet': sheet_name,
    }

    # 检查是否有 dtype 列，如果没有则尝试从 product 推断
    has_dtype_col = any('数据格式' in str(c) for c in columns if not pd.isna(c))

    for i, col in enumerate(columns):
        if i >= len(row):
            break
        clean_col = clean_column_name(col)
        if clean_col is None:
            continue

        val = row[i]
        if pd.isna(val):
            record[clean_col] = None
        elif isinstance(val, (int, float)):
            record[clean_col] = round(val, 4) if isinstance(val, float) else val
        else:
            record[clean_col] = str(val).strip()

    # 如果没有 dtype 列，尝试从 product 推断
    if not has_dtype_col and not record.get('dtype'):
        product = str(record.get('product', ''))
        if 'w8a8' in product.lower():
            record['dtype'] = 'W8A8'
            record['product'] = product.replace('w8a8', '').replace('W8A8', '').strip()
        elif 'fp16' in product.lower():
            record['dtype'] = 'FP16'
            record['product'] = product.replace('fp16', '').replace('FP16', '').strip()
        elif 'bf16' in product.lower():
            record['dtype'] = 'BF16'
            record['product'] = product.replace('bf16', '').replace('BF16', '').strip()

    # 从 device 信息推断硬件
    device = str(record.get('device', ''))
    if device and not record.get('hardware'):
        if '800IA3' in device or '800I A3' in device:
            record['device_hardware'] = 'Atlas 800I A3'
        elif '800IA2' in device or '800I A2' in device:
            record['device_hardware'] = 'Atlas 800I A2'

    # 提取配置信息
    if 'config' in record:
        config_info = extract_config_info(record.get('config', ''))
        record.update(config_info)

    # 解析并行策略
    parallel = record.get('parallel', '')
    if parallel:
        record['parallel_display'] = parse_parallel_strategy(parallel)

    return record

def parse_parallel_strategy(strategy):
    """解析并行策略为易读格式"""
    if not strategy:
        return ''

    parts = []
    if 'TP' in strategy or 'tp' in strategy:
        match = re.search(r'tp(\d+)', strategy, re.I)
        if match:
            parts.append(f"TP={match.group(1)}")

    if 'DP' in strategy or 'dp' in strategy:
        match = re.search(r'dp(\d+)', strategy, re.I)
        if match:
            parts.append(f"DP={match.group(1)}")

    if 'EP' in strategy or 'ep' in strategy:
        match = re.search(r'ep(\d+)', strategy, re.I)
        if match:
            parts.append(f"EP={match.group(1)}")

    return ' '.join(parts) if parts else strategy

def import_excel_file(file_path, source_name):
    """导入一个 Excel 文件"""
    print(f"\n处理文件: {file_path.name}")

    all_records = []
    xl = pd.ExcelFile(file_path)

    for sheet_name in xl.sheet_names:
        if '汇总' in sheet_name or '目录' in sheet_name:
            continue

        print(f"  Sheet: {sheet_name}")

        df = pd.read_excel(file_path, sheet_name=sheet_name, header=None)

        # 找到表头行
        header_row = 0
        for i in range(min(5, len(df))):
            row = df.iloc[i].tolist()
            if any('*模型名称' in str(v) or '模型名称' in str(v) for v in row if not pd.isna(v)):
                header_row = i
                break

        columns = df.iloc[header_row].tolist()

        # 处理数据行
        for i in range(header_row + 1, len(df)):
            row = df.iloc[i].tolist()

            # 跳过空行
            if all(pd.isna(v) or str(v).strip() == '' for v in row):
                continue

            # 跳过非数据行
            first_val = str(row[0]) if not pd.isna(row[0]) else ''
            if '性能' in first_val or '模型名称' in first_val:
                continue

            record = parse_row(row, columns, source_name, sheet_name)

            # 必须有模型名称
            if record.get('model') and record.get('output_tps') is not None:
                all_records.append(record)

    print(f"  共 {len(all_records)} 条记录")
    return all_records

def simplify_for_display(records):
    """简化数据用于展示"""
    simplified = []

    for r in records:
        simple = {
            # 基本信息
            'model': r.get('model', ''),
            'hardware': extract_hardware(r),
            'cards': r.get('cards', 1),
            'dtype': r.get('dtype', 'BF16'),

            # 输入输出
            'input_tokens': r.get('input_tokens', 0),
            'output_tokens': r.get('output_tokens', 0),

            # 性能指标
            'throughput': r.get('output_tps', 0),  # 输出吞吐
            'single_card_throughput': r.get('single_card_tps', 0),  # 单卡吞吐
            'ttft_ms': r.get('ttft_ms', 0),  # 首token延迟
            'tpot_ms': r.get('tpot_ms', 0),  # 每token延迟
            'qps': r.get('qps', 0),  # 每秒请求数

            # 并发
            'max_concurrent': r.get('max_concurrent', 1),

            # 来源
            'source': r.get('source', ''),
            'sheet': r.get('sheet', ''),

            # 原始数据（用于详情）
            '_raw': r
        }

        # 生成易读的硬件描述
        simple['hardware_display'] = generate_hardware_display(simple)

        simplified.append(simple)

    return simplified

def extract_hardware(record):
    """提取硬件型号"""
    product = str(record.get('product', ''))
    device = str(record.get('device', ''))
    sheet = str(record.get('sheet', ''))
    device_hw = record.get('device_hardware', '')

    # 从 device_hardware 直接获取（已推断）
    if device_hw:
        cards = record.get('cards', 1)
        if cards >= 16:
            return f"{device_hw} 双机"
        elif cards >= 8:
            return f"{device_hw} 单机"
        return device_hw

    # 大EP配置 - 优先判断
    if '大EP' in sheet:
        if 'A3' in sheet:
            return 'Atlas 800I A3 大EP'
        if 'A2' in sheet:
            return 'Atlas 800I A2 大EP'

    # 从 sheet 名称提取
    if 'A2单机' in sheet or 'A2单机' in product:
        return 'Atlas 800I A2 单机'
    if 'A2双机' in sheet or 'A2双机' in product:
        return 'Atlas 800I A2 双机'
    if 'A3单机' in sheet or 'A3单机' in product:
        return 'Atlas 800I A3 单机'
    if 'A3双机' in sheet or 'A3双机' in product:
        return 'Atlas 800I A3 双机'

    # 从 product 提取
    if 'A2双机' in product or 'A2 双机' in product:
        return 'Atlas 800I A2 双机'
    if 'A2单机' in product or 'A2 单机' in product:
        return 'Atlas 800I A2 单机'
    if 'A3双机' in product or 'A3 双机' in product:
        return 'Atlas 800I A3 双机'
    if 'A3单机' in product or 'A3 单机' in product:
        return 'Atlas 800I A3 单机'

    # 从 device 提取
    if '800IA3' in device or '800I A3' in device:
        cards = record.get('cards', 1)
        if cards >= 16:
            return 'Atlas 800I A3 双机'
        return 'Atlas 800I A3 单机'

    if '800IA2' in device or '800I A2' in device:
        cards = record.get('cards', 1)
        if cards >= 16:
            return 'Atlas 800I A2 双机'
        return 'Atlas 800I A2 单机'

    # Duo 设备
    if 'Duo' in device:
        return 'Atlas 300I Duo'

    # 300V 设备
    if '300V' in device or 'Atlas 300V' in device:
        return 'Atlas 300V'

    if 'A3' in device and 'A2' not in device:
        if '双机' in product:
            return 'Atlas 800I A3 双机'
        elif '单机' in product:
            return 'Atlas 800I A3 单机'
        return 'Atlas 800I A3'

    if 'A2' in device or 'A2' in product:
        if '双机' in product:
            return 'Atlas 800I A2 双机'
        elif '单机' in product:
            return 'Atlas 800I A2 单机'
        return 'Atlas 800I A2'

    # 特殊硬件
    if '310P' in product or '310P' in device:
        return 'Atlas 310P'

    if '300IDUO' in product or '300I Duo' in product or '300IDUO' in sheet:
        return 'Atlas 300I Duo'

    if '300V' in product or '300V' in sheet:
        return 'Atlas 300V'

    if 'G8600' in product:
        return 'Atlas 800I A2 (P/D分离)'

    # A3 1+2 特殊配置
    if 'A3 1+2' in product or 'A3：1*1P+1*2D' in product:
        return 'Atlas 800I A3 (1P+2D)'

    # 从 product 清理
    if product and product not in ['FP16', 'BF16', 'W8A8', 'W4A8', 'w8a8sc', 'W8A8C8', 'W4A8C8', 'w8a8 pdmix', 'pdmix', 'sc']:
        # 清理产品名称
        clean = product.replace('：2*2P+1*4D', '').replace('：4*1P+1*4D', '')
        clean = clean.replace('：2*1P+1*2D', '').replace(' 4+4', '').replace(' 2+4', '').replace(' 2+2', '')
        clean = clean.replace('w8a8 pdmix', '').replace('pdmix', '').strip()
        if clean and clean not in ['sc']:
            return clean

    return 'Unknown'

def generate_hardware_display(record):
    """生成易读的硬件描述"""
    hw = record.get('hardware', '')
    cards = record.get('cards', 1)
    dtype = record.get('dtype', 'BF16')

    return f"{hw} | {cards}卡 | {dtype}"

def main():
    print("=" * 50)
    print("性能基线数据导入")
    print("=" * 50)

    all_records = []

    # 文件1: vLLM_Ascend 0.11.0
    file1 = Path('F:/资料/2025/性能数据/昇腾大模型推理性能基线--vLLM_Ascend（0.11.0）-25.1124-刷新1125.xlsx')
    if file1.exists():
        records = import_excel_file(file1, 'vLLM_Ascend 0.11.0')
        all_records.extend(records)

    # 文件2: MindIE 2.2.RC1
    file2 = Path('F:/资料/2025/性能数据/昇腾推理25.2.RC1大模型推理性能基线-MindIE 2.2.RC1-25.1124.xlsx')
    if file2.exists():
        records = import_excel_file(file2, 'MindIE 2.2.RC1')
        all_records.extend(records)

    print(f"\n总计: {len(all_records)} 条记录")

    # 简化数据用于展示
    simplified = simplify_for_display(all_records)

    # 按吞吐量排序
    simplified.sort(key=lambda x: x.get('throughput', 0) or 0, reverse=True)

    # 保存完整数据
    output_file = DATA_DIR / 'baseline_full.json'
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(all_records, f, ensure_ascii=False, indent=2)
    print(f"完整数据: {output_file}")

    # 保存展示数据
    display_file = DATA_DIR / 'baseline.json'
    with open(display_file, 'w', encoding='utf-8') as f:
        json.dump(simplified, f, ensure_ascii=False, indent=2)
    print(f"展示数据: {display_file}")

    # 生成统计
    models = set(r.get('model') for r in simplified if r.get('model'))
    hardwares = set(r.get('hardware') for r in simplified if r.get('hardware'))

    print(f"\n统计:")
    print(f"  模型: {len(models)} 种")
    print(f"  硬件: {len(hardwares)} 种")
    print(f"  记录: {len(simplified)} 条")

    # 打印示例
    print("\n示例数据 (前3条):")
    for r in simplified[:3]:
        print(f"  {r['model']} | {r['hardware_display']} | 吞吐: {r['throughput']:.1f} t/s")

if __name__ == '__main__':
    main()
