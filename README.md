# Ascend NPU Dashboard

Ascend NPU 推理动态监控仪表板，支持数据持久化。

## 功能

- **主仪表板** (`index.html`)
  - 支持模型统计
  - GitHub Issues 实时追踪
  - 技术进展时间线
  - 版本推荐

- **性能测试数据** (`performance.html`)
  - 性能数据录入与管理
  - 数据筛选与导出
  - 支持多种硬件型号

- **性能基线数据** (`baseline.html`)
  - 官方性能基线展示
  - 多维度筛选（模型/硬件/数据类型/卡数）
  - 分页显示
  - 详情查看

## 数据持久化

### 方案：JSON 文件存储

数据保存在 `data/` 目录下的 JSON 文件中：

```
data/
├── performance.json    # 性能测试数据
├── baseline.json       # 性能基线数据（展示用）
├── baseline_full.json  # 性能基线数据（完整）
├── models.json         # 模型列表
├── timeline.json       # 时间线事件
└── issues_cache.json   # Issues 缓存
```

## 快速启动

### 方式一：Windows 批处理

```bash
start.bat
```

### 方式二：手动启动

1. 安装依赖
   ```bash
   pip install -r requirements.txt
   pip install openpyxl pandas  # 基线数据处理
   ```

2. 启动后端服务
   ```bash
   python server.py
   ```

3. 访问
   - 主页: http://localhost:5000/
   - 性能数据: http://localhost:5000/performance.html
   - 性能基线: http://localhost:5000/baseline.html

## 性能基线数据更新

### 方式一：命令行

```bash
# 更新所有数据
python update_data.py

# 检查数据文件
python update_data.py --check

# 显示统计信息
python update_data.py --stats
```

### 方式二：API 调用

```bash
# 手动更新基线数据
curl -X POST http://localhost:5000/api/baseline/update

# 获取统计信息
curl http://localhost:5000/api/baseline/stats
```

### 添加新的数据文件

1. 将新的 Excel 文件放到 `F:/资料/2025/性能数据/` 目录
2. 编辑 `import_baseline.py`，添加新文件路径：

```python
file3 = Path('F:/资料/2025/性能数据/新的性能基线文件.xlsx')
if file3.exists():
    records = import_excel_file(file3, '新版本名称')
    all_records.extend(records)
```

3. 运行 `python update_data.py` 或调用 API 更新

## API 接口

### 性能数据

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/performance` | 获取所有数据 |
| POST | `/api/performance` | 添加新数据 |
| PUT | `/api/performance/<id>` | 更新数据 |
| DELETE | `/api/performance/<id>` | 删除数据 |
| POST | `/api/performance/import` | 批量导入 |

### 性能基线

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/baseline` | 获取基线数据 |
| GET | `/api/baseline/stats` | 获取统计信息 |
| POST | `/api/baseline/update` | 更新基线数据 |

### 其他

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/models` | 获取模型列表 |
| GET | `/api/timeline` | 获取时间线 |
| GET | `/api/stats` | 获取统计数据 |
| POST | `/api/update` | 更新 GitHub 数据 |

## 定时任务

- **每天 00:00** 自动从 GitHub 获取最新 Issues/PRs 数据
- 性能基线数据需手动更新

## 降级模式

当后端服务不可用时，前端会自动降级到 `localStorage` 本地存储模式。

## 目录结构

```
ascend-dashboard/
├── server.py           # Flask 后端服务
├── import_baseline.py  # 基线数据导入脚本
├── update_data.py      # 数据更新工具
├── requirements.txt    # Python 依赖
├── start.bat           # Windows 启动脚本
├── static/             # 静态文件
│   ├── index.html
│   ├── performance.html
│   └── baseline.html
├── data/               # JSON 数据存储
│   ├── performance.json
│   ├── baseline.json
│   └── ...
└── README.md
```
