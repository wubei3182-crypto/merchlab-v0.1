# 自动测试结果

运行命令：

```bash
/Users/beibeibei/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3 -m pytest backend/tests -q
```

结果：

```text
44 passed, 57 warnings in 20.32s
```

覆盖范围：

- 文件上传接口测试
- 数据校验接口测试
- 店铺数据隔离测试
- 分析任务成功测试
- 分析失败状态测试
- 看板接口响应测试
- 策略列表测试
- 创建实验测试
- 删除店铺数据测试
- 日期平移后动态诊断测试
- 固定/区间/批次成本解析测试
- 返利和平台费基数测试
- R009限价策略约束测试
- 实验校验、手工结果和护栏决策测试
- tenant隔离和跨店铺策略测试
- 原始CSV删除测试
- HTML报告转义测试
- 缺成本SKU利润为空且不计入店铺总利润测试
- batch批次售完后的移动加权平均成本测试
- range-only成本和无退款文件的L1分析测试
- 标准经营CSV上传实验后的利润自动计算测试
- 对照SKU负净效果决策测试
- 指标方向和样本量测试
- 退款损失率平台补贴分母测试
- 对照SKU实验样本量下标测试
- L1基础毛利看板和SKU详情测试
- 实验按策略分析批次读取成本测试
- 利润实验缺成本返回无法判断测试
- health接口测试
- 演示店铺自动创建、完整分析和预置实验复盘测试
- 公网演示会话隔离测试
- 非CSV、超过5MB、敏感字段上传拒绝测试
- 路径穿越文件名安全保存测试
- 过期演示数据清理测试
- 埋点写入且不保存上传原文测试
- CORS本地前端来源测试

主要验收点：

- 模拟数据可识别 8 个核心问题。
- 日期整体平移到2027年3月后仍可识别8个核心问题。
- 违反限价约束的直接降价策略不能创建实验，非价格策略可创建实验。
- tenant之间看板、店铺和实验数据隔离。
- 删除店铺业务数据后看板不可访问，原始CSV文件夹同步删除。
- HTML报告对外部内容进行转义。
- 缺少有效成本的SKU显示为成本缺失，不再按0成本计算利润。
- batch成本按库存池扣减销量后计算移动加权平均。
- L1不会生成库存或限价诊断。
- 实验CSV复用主分析利润口径，自动分析结果持久化非0样本量。
- L1看板使用基础毛利作为主利润指标，贡献利润不显示为0。
- 实验从策略继承 `analysis_run_id` 和 `upload_batch_id`，成本计算不混用历史批次。
- 公网演示店铺按匿名会话隔离，并预置两个完成实验复盘。
- 上传限制拒绝非CSV、超大文件和明显个人敏感字段。
- 临时演示数据清理会同步删除数据库记录和上传文件夹。
- 埋点事件不会保存CSV原始内容。

前端构建：

```text
cd frontend && npm run build
Compiled successfully
```

Playwright页面验证：

```text
node scripts/qa_screenshots.mjs
consoleMessages: []
mobileMessages: []
screenshots:
- screenshots/01-home.png
- screenshots/02-dashboard.png
- screenshots/03-strategies.png
- screenshots/04-experiments.png
- screenshots/05-report.png
- screenshots/06-mobile-home.png
```

覆盖步骤：

- 创建/进入演示店铺；
- 经营看板加载；
- SKU详情切换；
- 策略对比；
- 点击指定可执行策略后实验表单自动回填目标SKU；
- 创建前后对比实验；
- 创建对照SKU实验；
- 上传实验基线和实验期经营CSV；
- 启动实验自动分析；
- 手工录入实验结果并生成复盘；
- 报告导出页加载；
- 移动端首页无严重布局错误；
- 桌面端和移动端控制台无error。
- L1经营总览截图：`screenshots/07-l1-overview.png`
- L1 SKU详情截图：`screenshots/08-l1-sku-detail.png`

第三/四轮新增验收测试对应函数：

- `test_missing_cost_sku_profit_is_null_and_excluded_from_store_profit`
- `test_batch_cost_uses_moving_weighted_average_after_first_batch_sold_out`
- `test_range_only_cost_and_missing_refund_file_allow_l1_without_inventory_or_limit_diagnoses`
- `test_standard_experiment_csv_reuses_profit_calculation`
- `test_control_sku_negative_net_effect_cannot_expand`
- `test_metric_direction_and_sample_size_for_manual_results`
- `test_refund_loss_rate_uses_paid_plus_platform_subsidy_denominator`
- `test_control_experiment_uses_target_sample_size_not_treatment_profit`
- `test_control_experiment_small_sample_stays_inconclusive_even_with_large_profit`
- `test_l1_range_only_dashboard_and_sku_show_gross_profit`
- `test_experiment_profit_uses_strategy_analysis_upload_batch_only`
- `test_profit_experiment_missing_cost_is_inconclusive`
- `test_health_endpoint_reports_database_version_and_environment`
- `test_demo_shop_auto_creates_complete_analysis_and_preset_experiments`
- `test_public_demo_session_cannot_read_other_session_shop`
- `test_non_csv_upload_is_rejected`
- `test_upload_over_5mb_is_rejected`
- `test_path_traversal_filename_is_safely_stored`
- `test_sensitive_columns_are_rejected`
- `test_expired_demo_cleanup_deletes_database_and_files`
- `test_analytics_event_is_written_without_raw_upload_content`
- `test_cors_allows_local_frontend`
