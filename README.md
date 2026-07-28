# 商策AI MerchLab V0.1

面向中小电商商家和分销商的经营利润诊断、策略推荐与增长实验平台。

V0.1 支持通过三份 CSV 独立运行，不接 ERP、不接抖店 API、不执行自动改价、自动投放、订单操作、支付或复杂企业权限。

## 已实现功能

- 创建店铺、进入演示店铺。
- 上传三份 CSV：SKU经营汇总、SKU成本、退款评价。
- 数据校验：编码、空文件、必填字段、日期、数值、重复数据、成本缺失、SKU关联、成本区间。
- 启动经营分析任务。
- 经营总览：净销售收入、贡献利润、利润率、推广费用、退款金额、订单数、风险SKU、趋势、高优先级问题。
- SKU利润与风险：排序、分层、风险类型、详情、限价与成本信息、关联诊断和策略。
- AI诊断中心：标题、严重程度、SKU、分析窗口、现象、影响、证据、原因、不确定性、建议动作。
- 策略机会池：优先级、预计影响、置信度、可执行性、速度、风险扣分、限价适配、最多三项对比。
- 实验中心：从策略创建前后对比/对照SKU实验，保存实验记录。
- 报告导出：HTML经营报告、策略候选CSV。
- FastAPI接口文档：`/docs`。
- SQLite开发数据库，SQLAlchemy数据访问层，表结构兼容后续PostgreSQL迁移。
- pytest自动测试。
- 第二轮修复：动态滚动窗口诊断、按生效日期解析成本、成本区间、batch移动加权成本、策略模板库、实验复盘、tenant隔离、HTML报告转义、上传批次绑定分析。

## 未实现功能

- 正式 ERP 连接器和平台 API 授权。
- 后台截图识别。
- 大模型解释层和 Prompt 评测。
- PDF报告。
- 严格 A/B 分流和实验统计显著性计算。
- 多层企业权限、支付计费。

## 重要口径说明

1. 现有资料中 `engine_walkthrough (1).ipynb` 引用了 `merchlab.pipeline.AnalysisPipeline`，但提供的文件夹没有该 Python 包源码。因此 V0.1 在 `backend/app/services/analysis_engine.py` 中实现了同名职责的确定性服务层，遵守 `TECHNICAL_SPEC.md`：数字由代码计算，诊断必须引用证据，AI不可用时基础分析仍然可用。
2. 技术规格写明 R009 “限价转化下降”阈值为 15%，但模拟数据中 PAPER-T010 的转化下降约 13.8%，标准答案要求识别它。V0.1 修复版将阈值集中在 `backend/app/services/rules.py`，当前为 12%。后续建议在PRD/技术规格中统一该阈值。
3. 技术规格中净销售收入口径为 `用户实付 + 平台补贴 - 退款`；数据字典中存在 `paid_amount - refund_amount` 表述。V0.1 采用技术规格口径。
4. 平台费估算基数为 `paid_amount + platform_subsidy_amount`。退款后的平台费退回暂不复杂化，这是V0.1经营估算口径。
5. 成本按 `sku_code + effective_date <= stat_date` 匹配。`range` 成本输出利润区间；`batch` 成本使用已生效批次移动加权平均；`expected_rebate_per_unit` 只进入预计利润，不进入确定性贡献利润。
6. 开发期租户隔离通过请求头 `X-Tenant-ID` 实现，默认 `local-dev`。

## 本地运行

### 1. 安装后端依赖

```bash
python3 -m pip install -r requirements.txt
```

### 2. 安装前端依赖

```bash
cd frontend
npm install
cd ..
```

### 3. 初始化数据库

```bash
npm run init-db
```

### 4. 一条命令启动

```bash
npm run dev
```

默认地址：

- 前端：`http://localhost:3000`
- 后端：`http://localhost:8000`
- API文档：`http://localhost:8000/docs`

## 测试

```bash
python3 -m pytest backend/tests -q
```

当前结果：

- 测试数量：22
- 通过数量：22
- 失败数量：0

## 项目结构

```text
.
├── backend/
│   ├── app/
│   │   ├── api/                 # FastAPI路由
│   │   ├── services/            # 数据校验、分析、实验、报告服务
│   │   ├── models.py            # SQLAlchemy表模型
│   │   ├── schemas.py           # Pydantic请求/响应模型
│   │   ├── database.py          # 数据库连接与初始化
│   │   └── main.py              # FastAPI入口
│   └── tests/                   # pytest接口与服务测试
├── frontend/
│   ├── app/                     # Next.js App Router页面
│   └── lib/api.ts               # 前端API客户端
├── sample_data/                 # 从模拟店铺Excel导出的三份标准CSV
├── docs/API.md                  # API说明
├── scripts/                     # 本地启动、数据库初始化、资料抽取脚本
├── requirements.txt
├── package.json
└── .env.example
```

## 部署说明

开发期可以直接用 `npm run dev`。容器部署可使用：

```bash
docker compose up --build
```

`.env` 从仓库根目录读取：

```bash
cp .env.example .env
```

Docker上传目录统一挂载为：

```text
./storage:/app/storage
```

## 数据库迁移说明

本项目当前没有引入 Alembic。第二轮修复新增了 `upload_batch_id`、SKU利润区间、策略扩展字段和 `experiment_data` 表。开发环境最简单方式是停止服务后重建 SQLite：

```bash
npm run init-db
```

如需保留旧数据，后续应补 Alembic 迁移脚本并对旧表执行 `ALTER TABLE`。

生产化建议：

- SQLite 替换为 PostgreSQL。
- 上传文件放对象存储。
- 分析任务改为异步队列。
- 引入真实 `AnalysisPipeline` 源码后替换 `AnalysisEngineService` 内部实现。
- 前端部署到 Vercel/静态容器，`NEXT_PUBLIC_API_BASE` 指向后端域名。

## 下一版本建议

- 接入正式经营分析引擎源码并保留当前服务接口契约。
- 增加文件字段映射 UI。
- 增加实验期数据上传和实验结果统计。
- 增加模型解释层，但禁止模型直接计算经营数字。
- 增加数据版本管理和报告快照。
