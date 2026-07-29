# Codex 完成报告

## 项目

- 项目名称：商策AI MerchLab
- 当前版本：V0.1.1
- 目标：面向中小电商商家和分销商的经营利润诊断、策略推荐与增长实验平台。

## 已交付内容

- `frontend/`：Next.js、React、TypeScript、Tailwind CSS、Recharts 前端。
- `backend/`：FastAPI、Pydantic、Pandas、SQLAlchemy 后端。
- 数据库模型：`backend/app/models.py`，包含 shops、data_uploads、analysis_runs、sku_daily_metrics、sku_costs、refund_events、sku_analysis_results、diagnoses、strategy_candidates、experiments、experiment_metrics、experiment_results。
- 第二轮修复新增：`ExperimentData`、`AnalysisRun.upload_batch_id`、SKU利润区间字段、策略模板字段和实验结果接口。
- 第三轮修复新增：`profit_status`、缺成本利润空值、真正移动加权batch成本、L1/L2/L3规则降级、实验CSV复用主利润口径、指标方向配置和统一退款损失率分母。
- 第四轮修复新增：SKU基础毛利字段、L1看板主利润模式、实验分析批次继承字段和批次成本隔离。
- V0.1.1公网演示新增：匿名会话演示店铺、演示任务、产品引导、预置实验复盘、上传安全限制、临时数据清理脚本、健康检查、基础产品埋点和公网错误脱敏。
- 服务层：数据校验、CSV上传、经营分析、策略候选、实验、报告导出。
- 测试代码：`backend/tests/`。
- 模拟数据：`sample_data/sku_operations.csv`、`sample_data/sku_costs.csv`、`sample_data/refunds_reviews.csv`。
- 文档：`README.md`、`docs/API.md`、`docs/TEST_RESULTS.md`。
- 配置：`package.json`、`requirements.txt`、`.env.example`、`docker-compose.yml`、`Dockerfile.backend`。
- 启动脚本：`scripts/dev.py`、`scripts/init_db.py`。
- 页面截图：`screenshots/`。

## 用户流程覆盖

已覆盖：

1. 创建店铺。
2. 进入演示店铺。
3. 上传 SKU 经营汇总、成本 CSV，退款评价 CSV 可选。
4. 查看数据校验结果。
5. 启动经营分析。
6. 查看经营总览。
7. 查看 SKU 利润与风险。
8. 查看结构化诊断。
9. 比较策略候选。
10. 选择指定策略并创建前后对比或对照SKU实验。
11. 上传实验数据或手工录入实验结果并查看复盘。
12. 导出 HTML 报告或策略 CSV。

## 验证结果

运行命令：

```bash
/Users/beibeibei/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3 -m pytest backend/tests -q
cd frontend && npm run build
node scripts/qa_screenshots.mjs
```

结果：

- 后端测试：44 passed, 0 failed。
- 前端生产构建：通过。
- Playwright 页面验证：通过，覆盖演示店铺、看板、SKU详情、策略对比、指定策略回填实验表单、前后对比实验、对照SKU实验、实验CSV上传、自动实验分析、手工结果复盘、报告页和移动端首页。
- 桌面端控制台错误：0。
- 移动端控制台错误：0。

## 约束与说明

- 未开发 ERP 连接器。
- 未开发复杂 AI Agent。
- 未开发真正随机 A/B 分流。
- 未加入自动改价、自动投放、自动订单操作、支付或复杂企业权限。
- V0.1.1 仍不是正式商业SaaS：没有真实注册登录、支付、正式认证、SLA或公网多商家数据安全承诺。
- 提供文件中没有 Notebook 引用的 `merchlab.pipeline.AnalysisPipeline` 源码，因此 V0.1 在 `AnalysisEngineService` 中实现确定性规则引擎服务层，保持“数字由代码计算，AI 不计算数字”的原则。

## 已知问题

- `npm install` 报告 2 个 high severity 依赖漏洞，未自动执行 `npm audit fix --force`，避免破坏性升级。
- FastAPI/Pydantic 有少量弃用警告，不影响 V0.1 运行。
- R009 限价转化下降：阈值集中在 `backend/app/services/rules.py`，当前为 12%，并仅禁用直接降价策略；内容优化、评价教育等非价格策略可执行。
- 成本解析已改为 `CostResolver`：按 `effective_date <= stat_date` 匹配，不再按SKU取最后一条成本；batch 使用已生效批次移动加权平均。
- 平台费基数已统一为 `paid_amount + platform_subsidy_amount`。
- 报告HTML已对店铺、SKU、诊断和策略文本转义。
- 删除店铺业务数据时会同步删除 `storage/uploads/{shop_id}`。
- 所有接口使用 `X-Tenant-ID` 做开发期租户隔离，默认 `local-dev`。
- `X-Tenant-ID` 仍是开发期逻辑隔离，不等同生产身份认证；公网多商家使用前需要接入真实认证。
- 缺成本SKU的贡献利润、利润率和单件利润返回 `null`，前端显示“成本缺失”。
- 公网演示版通过 `PUBLIC_DEMO_MODE=true` 开启，会话化演示店铺默认24小时过期，可运行 `python3 scripts/cleanup_demo_data.py` 清理。

## V0.1.1 公网演示验收状态

1. 一键进入演示店铺：已完成，`POST /api/demo/shop`、`frontend/app/page.tsx`。
2. 不要求注册、不要求上传CSV：已完成，演示店铺自动创建并分析。
3. 演示数据标识：已完成，首页、顶部状态、实验复盘文案均标注演示数据。
4. 会话隔离和重置：已完成，`X-Demo-Session-ID`、`POST /api/demo/reset`。
5. 产品引导和体验任务：已完成，前端 `DemoGuide`、`DemoTaskPanel`。
6. 上传安全限制：已完成，扩展名、Content-Type、5MB、行数、明显PII和安全文件名。
7. 演示环境接口保护：部分完成，已做会话隔离、公开模式错误脱敏、CORS配置和删除限制；未做正式认证。
8. 24小时数据生命周期：已完成，`expires_at` 和 `scripts/cleanup_demo_data.py`。
9. health接口：已完成，返回服务、数据库、版本和环境。
10. 产品行为埋点：已完成，`analytics_events` 和 `/api/events`；不记录CSV原始内容。
11. 预置实验复盘：已完成，推广效率下降前后对比、限价SKU对照SKU实验。
12. 页面优化：已完成，首页主入口、核心能力、版本限制和下一步按钮。
13. 环境变量配置：已完成，`APP_VERSION`、`DATABASE_URL`、`STORAGE_PATH`、`PUBLIC_DEMO_MODE`、`DEMO_DATA_RETENTION_HOURS`、`MAX_UPLOAD_MB`、`CORS_ORIGINS`。
14. 自动测试：已完成，44项通过。

## 第二轮验收状态

1. 诊断规则不存在固定2026年6月日期：已完成，`backend/app/services/analysis_engine.py`。
2. 日期平移后仍能识别8个核心问题：已完成，`test_shifted_dates_still_detect_core_issues`。
3. 不同生效日期的成本正确匹配：已完成，`test_cost_resolver_uses_effective_date_not_future_cost`。
4. range成本显示利润区间：已完成，`SkuAnalysisResult`区间字段与前端SKU详情。
5. batch成本有真实计算逻辑：已完成，移动加权平均，`test_range_and_batch_costs_are_calculated_explainably`。
6. R009非价格策略可以执行：已完成，`test_r009_has_disabled_discount_and_executable_non_price_strategies`。
7. 每个核心问题生成多个策略：已完成，`backend/app/services/strategy_library.py`。
8. 点击策略能够正确回填实验表单：已完成，`frontend/app/page.tsx`。
9. 支持前后对比和对照SKU实验：已完成，API与前端表单。
10. 支持录入或上传实验结果：已完成，手工录入和实验数据上传API；前端支持手工录入。
11. 能生成实验复盘：已完成，`ExperimentService.analyze/latest_result`。
12. tenant之间不能访问对方数据：已完成，`test_tenant_isolation_and_cross_shop_strategy`。
13. 删除数据后原始CSV也被删除：已完成，`test_delete_shop_data_removes_uploaded_files`。
14. HTML报告已防注入：已完成，`test_html_report_escapes_sku_names`。
15. 分析任务绑定上传批次：已完成，`AnalysisRunCreate.upload_batch_id`。
16. 数据不完整时支持L1/L2/L3降级：已完成，`DataValidationService`。
17. Docker和.env路径正确：已完成，`.env`根目录读取，Docker挂载`./storage:/app/storage`。
18. GitHub Actions通过：部分完成，已新增`.github/workflows/ci.yml`，需要推送后由GitHub运行确认。
19. 所有测试通过：已完成，本地 `34 passed, 50 warnings in 17.78s`，前端 build 通过。
20. README、API文档和完成报告已更新：已完成。

## 第三轮阻断项修复状态

1. 缺成本SKU不得按0计算利润：已完成，`test_missing_cost_sku_profit_is_null_and_excluded_from_store_profit`。
2. batch成本真正移动加权平均并扣减销量：已完成，`test_batch_cost_uses_moving_weighted_average_after_first_batch_sold_out`。
3. L1/L2/L3逻辑冲突修复：已完成，`test_range_only_cost_and_missing_refund_file_allow_l1_without_inventory_or_limit_diagnoses`。
4. 实验CSV自动分析复用主利润口径：已完成，`test_standard_experiment_csv_reuses_profit_calculation`。
5. 实验决策按净效果、指标方向和样本量判断：已完成，`test_control_sku_negative_net_effect_cannot_expand`、`test_metric_direction_and_sample_size_for_manual_results`。
6. 退款损失率统一为 `refund_amount / (paid_amount + platform_subsidy_amount)`：已完成，`test_refund_loss_rate_uses_paid_plus_platform_subsidy_denominator`。

## 第四轮合并阻断项修复状态

1. 对照SKU实验样本量字段修复：已完成，`test_control_experiment_uses_target_sample_size_not_treatment_profit`、`test_control_experiment_small_sample_stays_inconclusive_even_with_large_profit`。
2. L1基础毛利展示闭环：已完成，`test_l1_range_only_dashboard_and_sku_show_gross_profit`，截图 `screenshots/07-l1-overview.png`、`screenshots/08-l1-sku-detail.png`。
3. 实验绑定分析数据版本：已完成，`test_experiment_profit_uses_strategy_analysis_upload_batch_only`、`test_profit_experiment_missing_cost_is_inconclusive`。
