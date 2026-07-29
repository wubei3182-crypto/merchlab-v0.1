# Draft PR: Fix V0.1 business correctness and experiment loop

## 修复内容

- 第四轮补丁：修复对照SKU实验最终建议使用错误样本量字段的问题。
- 第四轮补丁：持久化并展示 L1 基础毛利、基础毛利率、单件基础毛利，看板通过 `profit_metric_mode` 区分主利润指标。
- 第四轮补丁：实验从策略继承 `analysis_run_id` 和 `upload_batch_id`，自动复盘只使用对应分析批次成本。
- 第四轮补丁：利润实验遇到目标SKU缺有效成本时返回 `inconclusive`，不再把 NaN 填为0。
- 第三轮补丁：缺成本SKU利润返回null并标记`profit_status=cost_missing`，不再按0成本计算。
- 第三轮补丁：batch成本改为扣减销量后的移动加权平均。
- 第三轮补丁：L1/L2/L3完整度真正控制诊断规则，range-only成本和无退款文件可进入L1。
- 第三轮补丁：实验CSV上传复用主分析成本解析和利润口径，前端增加实验数据上传与自动分析入口。
- 第三轮补丁：实验决策按指标方向和对照SKU净效果生成建议，样本量持久化为前后订单量之和。
- 第三轮补丁：退款损失率统一为 `refund_amount / (paid_amount + platform_subsidy_amount)`。
- 将诊断规则从固定日期改为动态滚动窗口扫描，支持日期整体平移后继续识别8个核心问题。
- 新增成本解析服务，按 `sku_code + effective_date <= stat_date` 匹配成本，支持 fixed、range、batch移动加权平均、supplier不确定性和 settlement 返利区分。
- 统一平台费基数为 `paid_amount + platform_subsidy_amount`。
- 新增策略模板库和策略约束服务，R009仅禁用直接降价，非价格策略可执行。
- 扩展每个核心问题的策略候选，并保留评分分项、策略代码、动作类型和推荐实验方式。
- 完成实验中心V0.1闭环：前后对比、对照SKU、状态流转、手工结果、实验数据上传、自动复盘。
- 增加 `X-Tenant-ID` 租户隔离，并防止跨店铺关联策略、诊断和实验。
- 删除店铺业务数据时同步删除原始上传CSV目录。
- HTML报告对店铺名、SKU、诊断和策略文本进行转义。
- 分析任务绑定 `upload_batch_id`，避免新上传失败后误跑旧数据。
- 数据校验支持 L1/L2/L3 完整度降级。
- 修复 `.env`、Docker上传目录、Playwright截图路径，并新增 GitHub Actions CI。

## 测试结果

```text
/Users/beibeibei/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3 -m pytest backend/tests -q
34 passed, 50 warnings in 17.78s

cd frontend && npm run build
Compiled successfully

node scripts/qa_screenshots.mjs
consoleMessages: []
mobileMessages: []
```

Playwright覆盖：演示店铺、看板、SKU详情、策略对比、指定策略回填实验表单、前后对比实验、对照SKU实验、实验CSV上传、自动实验分析、手工结果复盘、报告页和移动端首页。

第四轮截图验证：`screenshots/07-l1-overview.png`、`screenshots/08-l1-sku-detail.png`，L1页面控制台无error。

## 未完成项

- 未接入 ERP、抖店API、自动改价、自动投放、支付、复杂RBAC或严格随机A/B分流。
- GitHub Actions 需要分支推送后由 GitHub 运行确认。
- 本地 SQLite 旧库无 Alembic 自动迁移；开发环境可重新执行初始化脚本或删除旧本地库后启动。

## 兼容性影响

- `POST /api/shops/{shop_id}/analysis` 现在必须传入 `{ "upload_batch_id": "..." }`。
- 数据库模型新增字段和 `experiment_data` 表；旧 SQLite 开发库需重建或迁移。
- 数据库模型新增 `SkuAnalysisResult.profit_status`，并允许贡献利润相关字段为 `NULL`。
- 数据库模型新增 `SkuAnalysisResult.gross_profit/gross_margin/unit_gross_profit`、`Experiment.analysis_run_id/upload_batch_id`；旧 SQLite 开发库需重建或迁移。
- 所有接口按 `X-Tenant-ID` 过滤，未传时默认 `local-dev`。
