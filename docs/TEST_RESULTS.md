# 自动测试结果

运行命令：

```bash
/Users/beibeibei/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3 -m pytest backend/tests -q
```

结果：

```text
22 passed, 32 warnings in 12.62s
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

主要验收点：

- 模拟数据可识别 8 个核心问题。
- 日期整体平移到2027年3月后仍可识别8个核心问题。
- 违反限价约束的直接降价策略不能创建实验，非价格策略可创建实验。
- tenant之间看板、店铺和实验数据隔离。
- 删除店铺业务数据后看板不可访问，原始CSV文件夹同步删除。
- HTML报告对外部内容进行转义。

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
- 手工录入实验结果并生成复盘；
- 报告导出页加载；
- 移动端首页无严重布局错误；
- 桌面端和移动端控制台无error。
