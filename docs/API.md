# 商策AI MerchLab API V0.1

FastAPI启动后，交互式文档位于：

- `http://localhost:8000/docs`
- `http://localhost:8000/redoc`

## 核心接口

| 方法 | 路径 | 用途 |
|---|---|---|
| POST | `/api/shops` | 创建店铺，可选择载入演示数据 |
| GET | `/api/shops` | 店铺列表 |
| GET | `/api/shops/{shop_id}` | 店铺详情 |
| POST | `/api/shops/{shop_id}/uploads` | 上传三份CSV并校验 |
| GET | `/api/uploads/{upload_id}/validation` | 查看校验结果 |
| POST | `/api/shops/{shop_id}/analysis` | 启动经营分析 |
| GET | `/api/analysis/{analysis_id}/status` | 查看分析任务状态 |
| GET | `/api/shops/{shop_id}/dashboard` | 经营总览 |
| GET | `/api/shops/{shop_id}/skus` | SKU利润与风险 |
| GET | `/api/shops/{shop_id}/skus/{sku_code}` | SKU详情 |
| GET | `/api/shops/{shop_id}/diagnoses` | 结构化诊断 |
| GET | `/api/shops/{shop_id}/strategies` | 策略机会池 |
| POST | `/api/shops/{shop_id}/experiments` | 创建实验 |
| GET | `/api/shops/{shop_id}/experiments` | 实验列表 |
| GET | `/api/experiments/{experiment_id}` | 实验详情 |
| DELETE | `/api/shops/{shop_id}/data` | 删除店铺业务数据 |
| GET | `/api/shops/{shop_id}/report?format=html` | HTML报告 |
| GET | `/api/shops/{shop_id}/report?format=csv` | 策略CSV |
