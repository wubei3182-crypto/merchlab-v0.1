# 商策AI MerchLab V0.1.1

面向中小电商商家和分销商的经营利润诊断、策略推荐与增长实验平台。

V0.1 支持通过 CSV 独立运行，不接 ERP、不接抖店 API、不执行自动改价、自动投放、订单操作、支付或复杂企业权限。退款评价 CSV 在 L1/L2 场景可不上传。

V0.1.1 是公网演示版：面向面试展示、作品集访问和受控用户测试。公网用户可以不注册、不配置环境、不上传真实数据，直接进入会话隔离的演示店铺，查看经营总览、风险SKU、结构化诊断、策略比较和预置实验复盘。该版本不承诺真实商业数据安全，不建议直接用于公网多商家生产环境。

## 在线体验

- 公网演示：
  https://merchlab-frontend-production-4634.up.railway.app

- 后端健康检查：
  https://merchlab-frontend-production.up.railway.app/health

- 当前版本：
  V0.1.1 Public Demo

当前为作品集展示和受控用户测试版本，请勿上传真实订单、客户信息、供应商报价或其他敏感经营数据。

适合：
- 作品集展示
- 产品体验
- 受控用户测试

不适合：
- 真实商家生产经营
- 敏感数据正式托管
- 公网多商家正式协作

## 已实现功能

- 创建店铺、进入演示店铺。
- 上传 CSV：SKU经营汇总、SKU成本必需，退款评价可选。
- 数据校验：编码、空文件、必填字段、日期、数值、重复数据、成本缺失、SKU关联、成本区间。
- 启动经营分析任务。
- 经营总览：净销售收入、贡献利润、利润率、推广费用、退款金额、订单数、风险SKU、趋势、高优先级问题。
- SKU利润与风险：排序、分层、风险类型、详情、限价与成本信息、关联诊断和策略。
- AI诊断中心：标题、严重程度、SKU、分析窗口、现象、影响、证据、原因、不确定性、建议动作。
- 策略机会池：优先级、预计影响、置信度、可执行性、速度、风险扣分、限价适配、最多三项对比。
- 实验中心：从策略创建前后对比/对照SKU实验，支持手工录入结果、上传实验期经营CSV并自动复盘。
- 报告导出：HTML经营报告、策略候选CSV。
- FastAPI接口文档：`/docs`。
- SQLite开发数据库，SQLAlchemy数据访问层，表结构兼容后续PostgreSQL迁移。
- pytest自动测试。
- 第二轮修复：动态滚动窗口诊断、按生效日期解析成本、成本区间、batch移动加权成本、策略模板库、实验复盘、tenant隔离、HTML报告转义、上传批次绑定分析。
- 第三轮修复：缺成本SKU利润返回空值并排除出店铺贡献利润，batch成本按库存出入库计算移动加权平均，L1/L2/L3按字段完整度关闭不可用诊断，实验CSV复用主分析成本与利润口径，对照SKU实验按净效果给出结论，退款损失率统一使用含平台补贴分母。
- 合并前第四轮修复：对照SKU实验使用正确样本量字段；L1看板和SKU详情展示基础毛利；实验从策略继承分析批次并只使用对应批次成本。
- V0.1.1公网演示版：一键进入演示店铺、每浏览器会话临时演示数据、演示任务引导、预置实验复盘、上传安全限制、24小时临时数据清理、健康检查、基础埋点和公网错误脱敏。

## 未实现功能

- 正式 ERP 连接器和平台 API 授权。
- 正式注册登录和身份认证。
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
5. 成本按 `sku_code + effective_date <= stat_date` 匹配。`range` 成本输出利润区间；`batch` 成本按已生效批次入库和当日销量出库维护移动加权平均；`expected_rebate_per_unit` 只进入预计利润，不进入确定性贡献利润。
6. SKU缺少有效采购成本时，`contribution_profit`、`contribution_margin`、`unit_contribution_profit` 返回空值，`profit_status=cost_missing`。该SKU不计入店铺贡献利润总额，也不参与利润类异常诊断；页面只展示收入、销量、订单等非利润指标。
7. 退款损失率统一为 `refund_amount / (paid_amount + platform_subsidy_amount)`，主分析、SKU汇总、诊断和实验分析共用该口径。
8. 数据完整度分为 L1/L2/L3：L1 只开放基础毛利，并返回 `gross_profit`、`gross_margin`、`unit_gross_profit`；L2 开放贡献利润、推广和退款；L3 开放库存、转化和限价诊断。缺字段不会通过补 0 继续生成完整诊断。
9. 实验CSV自动分析复用主分析的成本解析与利润计算服务。实验从所选策略继承 `analysis_run_id` 与 `upload_batch_id`，只使用该分析批次的成本。对照SKU实验按“实验SKU前后变化 - 对照SKU同期变化”的净效果生成最终建议。
10. 开发期租户隔离通过请求头 `X-Tenant-ID` 实现，默认 `local-dev`。这是本地开发和演示用的逻辑隔离，不等同生产身份认证，不建议直接用于公网多商家敏感数据。
11. 公网演示模式通过 `PUBLIC_DEMO_MODE=true` 开启。演示店铺按匿名浏览器会话隔离，临时数据默认24小时过期；上传功能仅用于模板测试，服务器会拒绝非CSV、超过大小/行数限制或含明显个人敏感信息的文件。

## 本地运行

### 环境要求

- Python 3.10+
- 推荐使用 Python 3.12
- Node.js 20+

macOS 系统自带的 Python 3.9 可能无法正确解析当前 SQLAlchemy 模型类型注解，建议通过 Homebrew、pyenv 或虚拟环境使用 Python 3.12：

```bash
# Homebrew
brew install python@3.12

# 或 pyenv
pyenv install 3.12
pyenv local 3.12
```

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

### 公网演示模式

```bash
cp .env.example .env
npm run init-db
npm run dev
```

`.env.example` 中默认给出公网演示相关配置：

- `PUBLIC_DEMO_MODE=true`
- `DEMO_DATA_RETENTION_HOURS=24`
- `MAX_UPLOAD_MB=5`
- `MAX_UPLOAD_ROWS=5000`
- `CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000`

健康检查：

```bash
curl http://localhost:8000/health
```

临时演示数据清理：

```bash
python3 scripts/cleanup_demo_data.py
```

## 测试

```bash
python3 -m pytest backend/tests -q
```

当前结果：

- 测试数量：45
- 通过数量：45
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

### Vercel + Railway公网演示部署

推荐用 Railway 部署 FastAPI 后端，用 Vercel 部署 Next.js 前端。该方案面向作品集、面试展示和受控用户测试，不适合作为真实多商家生产环境。

#### Railway后端

在 Railway 新建项目，从 GitHub 导入：

```text
wubei3182-crypto/merchlab-v0.1
```

选择分支：

```text
release/v0.1.1-public-demo
```

项目根目录保持仓库根目录。仓库已包含 `railway.json`，配置如下：

- 构建命令：`pip install -r requirements.txt`
- 启动命令：`uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port $PORT`
- 健康检查：`/health`

创建 Railway Volume，并挂载到：

```text
/app/data
```

Railway 环境变量建议设置：

```text
APP_VERSION=0.1.1
PUBLIC_DEMO_MODE=true
DATABASE_URL=sqlite:////app/data/merchlab.db
STORAGE_PATH=/app/data/uploads
DEMO_DATA_RETENTION_HOURS=24
MAX_UPLOAD_MB=5
MAX_UPLOAD_ROWS=5000
CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
```

部署完成后访问：

```text
https://你的Railway后端域名/health
```

应返回：

```json
{
  "status": "ok",
  "database": "connected",
  "version": "0.1.1",
  "environment": "public-demo"
}
```

公网演示模式会关闭 `/docs`、`/redoc` 和 OpenAPI 地址，并隐藏内部错误细节。

#### Vercel前端

在 Vercel 导入同一 GitHub 仓库，关键设置：

```text
Root Directory: frontend
Framework Preset: Next.js
```

前端环境变量：

```text
NEXT_PUBLIC_API_BASE=https://你的Railway后端域名
```

部署完成后，回到 Railway 更新后端 CORS：

```text
CORS_ORIGINS=https://你的Vercel域名,http://localhost:3000,http://127.0.0.1:3000
```

#### 公网验收步骤

1. 打开 Vercel 前端首页。
2. 点击“一键体验演示店铺”。
3. 确认页面展示“演示数据”标识。
4. 查看经营总览、风险SKU、诊断中心和策略机会池。
5. 创建演示实验并查看预置实验复盘。
6. 访问 Railway `/health`，确认数据库连接正常。
7. 测试“立即删除测试数据”和“重置演示店铺”。

公网演示版上传入口仅用于模板测试。请勿上传真实订单、客户信息、供应商报价、手机号、地址或其他敏感经营数据。

## 数据库迁移说明

本项目当前没有引入 Alembic。第二轮修复新增了 `upload_batch_id`、SKU利润区间、策略扩展字段和 `experiment_data` 表；第三轮修复新增了 `sku_analysis_results.profit_status`，并允许贡献利润、贡献利润率、单件贡献利润为空；第四轮修复新增了 SKU 基础毛利字段和实验分析批次字段。开发环境最简单方式是停止服务后重建 SQLite：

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
