# 商策AI MerchLab API V0.1.1

本地开发模式下，FastAPI交互式文档位于：

- `http://localhost:8000/docs`
- `http://localhost:8000/redoc`

当 `PUBLIC_DEMO_MODE=true` 时，交互式 API 文档默认关闭。

## 核心接口

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/health` | 健康检查，返回服务、数据库、版本和环境状态 |
| POST | `/api/demo/shop` | 按匿名浏览器会话创建或读取临时演示店铺 |
| POST | `/api/demo/reset` | 重置当前会话的演示店铺和临时数据 |
| POST | `/api/events` | 写入产品体验埋点，不记录CSV原始内容 |
| POST | `/api/shops` | 创建店铺，可选择载入演示数据 |
| GET | `/api/shops` | 店铺列表 |
| GET | `/api/shops/{shop_id}` | 店铺详情 |
| POST | `/api/shops/{shop_id}/uploads` | 上传SKU经营CSV、成本CSV并校验；退款评价CSV可选 |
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
| PATCH | `/api/experiments/{experiment_id}` | 更新实验 |
| POST | `/api/experiments/{experiment_id}/start` | 启动实验 |
| POST | `/api/experiments/{experiment_id}/stop` | 停止实验 |
| POST | `/api/experiments/{experiment_id}/results/manual` | 手工录入实验结果 |
| POST | `/api/experiments/{experiment_id}/data?phase=baseline|treatment&group=target|control` | 上传实验期标准SKU经营CSV |
| POST | `/api/experiments/{experiment_id}/analyze` | 自动计算实验复盘 |
| GET | `/api/experiments/{experiment_id}/result` | 查看实验复盘 |
| DELETE | `/api/shops/{shop_id}/data` | 删除店铺业务数据 |
| GET | `/api/shops/{shop_id}/report?format=html` | HTML报告 |
| GET | `/api/shops/{shop_id}/report?format=csv` | 策略CSV |

## 请求头

开发期租户隔离使用：

```text
X-Tenant-ID: local-dev
```

未传时默认 `local-dev`。所有 shop、upload、analysis、SKU、diagnosis、strategy、experiment 和 report 接口都按 tenant 过滤；无权限对象返回404。

公网演示模式建议前端同时传：

```text
X-Demo-Session-ID: session-...
X-Tenant-ID: session-...
```

系统会按浏览器会话创建临时演示店铺，避免所有访客永久共享同一个可修改店铺。

## 上传限制

公网演示版保留CSV上传，但不承诺真实商业数据安全。后端会执行：

- 只允许 `.csv`；
- 单文件默认不超过 5MB；
- 单文件默认不超过 5000 行；
- 拒绝明显包含手机号、身份证号、详细地址等敏感字段或内容的CSV；
- 服务端使用固定安全文件名保存，用户文件名不会参与任意路径拼接；
- 临时演示数据默认24小时后可通过 `scripts/cleanup_demo_data.py` 清理。

## 分析请求

启动分析必须显式绑定上传批次：

```json
{
  "upload_batch_id": "..."
}
```

该批次必须属于当前 shop 和 tenant，且校验状态为 `validated`。

## 关键口径

- 退款损失率统一为 `refund_amount / (paid_amount + platform_subsidy_amount)`。
- 缺少有效采购成本的SKU返回 `profit_status="cost_missing"`，贡献利润、贡献利润率和单件贡献利润为 `null`。
- L1数据只开放基础毛利信息，返回 `gross_profit`、`gross_margin`、`unit_gross_profit`，看板返回 `profit_metric_mode="gross_profit"`，不生成贡献利润、库存、限价等完整诊断；L2开放贡献利润、推广和退款；L3开放完整诊断。
- 实验数据上传可使用标准SKU经营CSV，后端复用店铺成本表和主分析利润口径计算实验指标。实验会从策略继承 `analysis_run_id` 与 `upload_batch_id`，自动复盘只读取该批次成本。
