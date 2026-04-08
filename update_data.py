#!/usr/bin/env python3
"""
性能基线数据更新工具

使用方法:
    python update_data.py              # 更新所有数据
    python update_data.py --check      # 检查数据文件
    python update_data.py --stats      # 显示统计信息
    python update_data.py --add <path> # 添加新数据文件
"""

import argparse
import json
import sys
from pathlib import Path
from datetime import datetime
from collections import Counter

# 导入导入模块
import import_baseline

DATA_DIR = Path(__file__).parent / 'data'
DATA_DIR.mkdir(exist_ok=True)

def check_data_files():
    """检查数据文件是否存在"""
    print("=" * 50)
    print("数据文件检查")
    print("=" * 50)

    sources = [
        ("vLLM_Ascend 0.11.0", "F:/资料/2025/性能数据/昇腾大模型推理性能基线--vLLM_Ascend（0.11.0）-25.1124-刷新1125.xlsx"),
        ("MindIE 2.2.RC1", "F:/资料/2025/性能数据/昇腾推理25.2.RC1大模型推理性能基线-MindIE 2.2.RC1-25.1124.xlsx"),
    ]

    all_ok = True
    for name, path in sources:
        p = Path(path)
        if p.exists():
            size = p.stat().st_size / 1024
            print(f"✓ {name}")
            print(f"  路径: {path}")
            print(f"  大小: {size:.1f} KB")
            print(f"  修改: {datetime.fromtimestamp(p.stat().st_mtime).strftime('%Y-%m-%d %H:%M')}")
        else:
            print(f"✗ {name} - 文件不存在")
            print(f"  路径: {path}")
            all_ok = False
        print()

    # 检查输出文件
    print("-" * 50)
    print("输出文件:")
    for f in ['baseline.json', 'baseline_full.json']:
        p = DATA_DIR / f
        if p.exists():
            print(f"  ✓ {f} ({p.stat().st_size / 1024:.1f} KB)")
        else:
            print(f"  ✗ {f} - 不存在")

    return all_ok

def show_stats():
    """显示数据统计"""
    baseline_file = DATA_DIR / 'baseline.json'

    if not baseline_file.exists():
        print("错误: 数据文件不存在，请先运行 python update_data.py")
        return

    with open(baseline_file, 'r', encoding='utf-8') as f:
        data = json.load(f)

    print("=" * 50)
    print("数据统计")
    print("=" * 50)

    # 基本信息
    print(f"\n总记录数: {len(data)}")

    # 模型统计
    models = Counter(d.get('model', 'Unknown') for d in data)
    print(f"\n模型种类: {len(models)}")
    print("  Top 10:")
    for m, c in models.most_common(10):
        print(f"    {m}: {c} 条")

    # 硬件统计
    hardwares = Counter(d.get('hardware', 'Unknown') for d in data)
    print(f"\n硬件种类: {len(hardwares)}")
    for h, c in hardwares.most_common():
        print(f"  {h}: {c} 条")

    # 数据类型统计
    dtypes = Counter(d.get('dtype', 'Unknown') for d in data)
    print(f"\n数据类型:")
    for dt, c in dtypes.most_common():
        print(f"  {dt}: {c} 条")

    # 来源统计
    sources = Counter(d.get('source', 'Unknown') for d in data)
    print(f"\n数据来源:")
    for s, c in sources.most_common():
        print(f"  {s}: {c} 条")

    # 更新时间
    print(f"\n数据更新时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

def update_all():
    """更新所有数据"""
    print("=" * 50)
    print("更新性能基线数据")
    print("=" * 50)
    print()

    # 调用导入脚本
    import_baseline.main()

    print("\n" + "=" * 50)
    print("更新完成!")
    print("=" * 50)

    # 显示统计
    show_stats()

def add_new_file(path: str):
    """添加新的数据文件"""
    p = Path(path)
    if not p.exists():
        print(f"错误: 文件不存在 - {path}")
        return

    print(f"处理新文件: {p.name}")
    print(f"路径: {path}")

    # 可以在这里实现增量导入
    # 目前建议直接修改 import_baseline.py 中的文件路径
    print("\n提示: 请在 import_baseline.py 中添加新的数据源路径，然后运行 python update_data.py")

def main():
    parser = argparse.ArgumentParser(description='性能基线数据更新工具')
    parser.add_argument('--check', action='store_true', help='检查数据文件')
    parser.add_argument('--stats', action='store_true', help='显示统计信息')
    parser.add_argument('--add', type=str, help='添加新数据文件路径')

    args = parser.parse_args()

    if args.check:
        check_data_files()
    elif args.stats:
        show_stats()
    elif args.add:
        add_new_file(args.add)
    else:
        update_all()

if __name__ == '__main__':
    main()
