"use client";

import { FormEvent, useEffect, useMemo, useState, useTransition } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis
} from "recharts";
import { api, API_BASE, Dashboard, Diagnosis, Experiment, ExperimentResult, Shop, Sku, Strategy, UploadValidation } from "../lib/api";

const tabs = [
  ["home", "产品首页"],
  ["import", "数据导入"],
  ["overview", "经营总览"],
  ["skus", "SKU利润与风险"],
  ["diagnoses", "AI诊断中心"],
  ["strategies", "策略机会池"],
  ["experiments", "实验中心"],
  ["report", "报告导出"]
] as const;

type Tab = (typeof tabs)[number][0];
type DemoTaskId = "negative-profit" | "inventory-risk" | "non-price-strategy" | "experiment-created" | "result-viewed";

const demoTasks: Array<{ id: DemoTaskId; label: string }> = [
  { id: "negative-profit", label: "找到贡献利润为负的SKU" },
  { id: "inventory-risk", label: "找到库存积压SKU" },
  { id: "non-price-strategy", label: "找到限价下可执行的非价格策略" },
  { id: "experiment-created", label: "创建一个前后对比实验" },
  { id: "result-viewed", label: "查看实验最终建议" }
];

function money(value: number | null | undefined) {
  if (value == null || Number.isNaN(value)) return "无法计算";
  return new Intl.NumberFormat("zh-CN", { style: "currency", currency: "CNY", maximumFractionDigits: 0 }).format(value);
}

function pct(value: number | null | undefined) {
  if (value == null || Number.isNaN(value)) return "无法计算";
  return `${((value || 0) * 100).toFixed(1)}%`;
}

function tone(value: string) {
  if (value.includes("高") || value.includes("亏损") || value.includes("风险")) return "bg-red-50 text-red-700 border-red-100";
  if (value.includes("中") || value.includes("积压") || value.includes("受限")) return "bg-amber-50 text-amber-700 border-amber-100";
  return "bg-emerald-50 text-emerald-700 border-emerald-100";
}

function Pill({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return <span className={`inline-flex items-center rounded-full border px-2.5 py-1 text-xs ${className}`}>{children}</span>;
}

function Panel({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return <section className={`rounded-ui border border-line bg-white p-5 shadow-panel ${className}`}>{children}</section>;
}

function Metric({ label, value, helper }: { label: string; value: string; helper: string }) {
  return (
    <div className="rounded-ui border border-line bg-white p-4">
      <p className="mb-2 text-xs text-muted">{label}</p>
      <strong className="block text-2xl font-semibold text-ink">{value}</strong>
      <span className="mt-2 block text-xs text-muted">{helper}</span>
    </div>
  );
}

function EmptyState({ text }: { text: string }) {
  return <div className="rounded-ui border border-dashed border-line bg-white p-8 text-center text-sm text-muted">{text}</div>;
}

export default function MerchLabApp() {
  const [activeTab, setActiveTab] = useState<Tab>("home");
  const [shops, setShops] = useState<Shop[]>([]);
  const [selectedShop, setSelectedShop] = useState<Shop | null>(null);
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [skus, setSkus] = useState<Sku[]>([]);
  const [diagnoses, setDiagnoses] = useState<Diagnosis[]>([]);
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [experiments, setExperiments] = useState<Experiment[]>([]);
  const [validation, setValidation] = useState<UploadValidation | null>(null);
  const [uploadBatchId, setUploadBatchId] = useState("");
  const [selectedSku, setSelectedSku] = useState<Sku | null>(null);
  const [skuDetail, setSkuDetail] = useState<Awaited<ReturnType<typeof api.skuDetail>> | null>(null);
  const [selectedExperimentStrategy, setSelectedExperimentStrategy] = useState<Strategy | null>(null);
  const [strategyCompare, setStrategyCompare] = useState<string[]>([]);
  const [strategyPreference, setStrategyPreference] = useState("");
  const [notice, setNotice] = useState("先创建店铺，或直接进入演示店铺。");
  const [error, setError] = useState("");
  const [guideHidden, setGuideHidden] = useState(false);
  const [completedTasks, setCompletedTasks] = useState<DemoTaskId[]>([]);
  const [isPending, startTransition] = useTransition();

  useEffect(() => {
    void refreshShops();
    if (typeof window !== "undefined") {
      setGuideHidden(window.localStorage.getItem("merchlab_demo_guide_hidden") === "1");
      setCompletedTasks(JSON.parse(window.localStorage.getItem("merchlab_demo_tasks") || "[]") as DemoTaskId[]);
    }
  }, []);

  function completeTask(taskId: DemoTaskId) {
    setCompletedTasks((current) => {
      if (current.includes(taskId)) return current;
      const next = [...current, taskId];
      if (typeof window !== "undefined") window.localStorage.setItem("merchlab_demo_tasks", JSON.stringify(next));
      return next;
    });
  }

  function hideGuide() {
    setGuideHidden(true);
    if (typeof window !== "undefined") window.localStorage.setItem("merchlab_demo_guide_hidden", "1");
  }

  async function refreshShops() {
    try {
      const list = await api.shops();
      setShops(list);
      if (!selectedShop && list[0]) {
        const readyShop = list.find((shop) => shop.status === "analyzed") || list[0];
        setSelectedShop(readyShop);
        if (readyShop.status === "analyzed") {
          await loadShopData(readyShop);
        }
      }
    } catch {
      setNotice(`后端未连接。请确认 FastAPI 服务运行在 ${API_BASE}`);
    }
  }

  async function loadShopData(shop: Shop) {
    setSelectedShop(shop);
    setError("");
    if (shop.status !== "analyzed") {
      setDashboard(null);
      setSkus([]);
      setDiagnoses([]);
      setStrategies([]);
      setExperiments([]);
      setSelectedSku(null);
      setSkuDetail(null);
      return;
    }
    const dashboardReq = api.dashboard(shop.id).catch(() => null);
    const skusReq = api.skus(shop.id, "?sort_by=contribution_profit&order=asc").catch(() => []);
    const diagnosesReq = api.diagnoses(shop.id).catch(() => []);
    const strategiesReq = api.strategies(shop.id).catch(() => []);
    const experimentsReq = api.experiments(shop.id).catch(() => []);
    const [dash, skuRows, diagnosisRows, strategyRows, experimentRows] = await Promise.all([
      dashboardReq,
      skusReq,
      diagnosesReq,
      strategiesReq,
      experimentsReq
    ]);
    setDashboard(dash);
    setSkus(skuRows);
    setDiagnoses(diagnosisRows);
    setStrategies(strategyRows);
    setExperiments(experimentRows);
    setSelectedSku(skuRows[0] || null);
    setSkuDetail(null);
    if (shop.is_demo) {
      void api.track({ event_name: "dashboard_viewed", shop_id: shop.id });
    }
  }

  function runTask(task: () => Promise<void>) {
    setError("");
    startTransition(() => {
      void task().catch((err: Error) => setError(err.message));
    });
  }

  function createShop(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    runTask(async () => {
      const shop = await api.createShop({
        name: String(form.get("name") || "未命名店铺"),
        platform: String(form.get("platform") || "pinduoduo"),
        category: String(form.get("category") || "家清纸品"),
        use_demo_data: false
      });
      setNotice("店铺已创建，请上传经营和成本CSV；退款评价CSV可选。");
      await refreshShops();
      setSelectedShop(shop);
      setActiveTab("import");
    });
  }

  function createDemoShop() {
    runTask(async () => {
      const demo = await api.enterDemo();
      const shop = demo.shop;
      await refreshShops();
      await loadShopData(shop);
      setExperiments(demo.experiments);
      setNotice("已进入演示店铺。页面数据均标记为演示数据。");
      setActiveTab("overview");
    });
  }

  function resetDemoShop() {
    runTask(async () => {
      await api.resetDemo();
      setSelectedShop(null);
      setDashboard(null);
      setSkus([]);
      setDiagnoses([]);
      setStrategies([]);
      setExperiments([]);
      setSelectedSku(null);
      setSkuDetail(null);
      setCompletedTasks([]);
      if (typeof window !== "undefined") window.localStorage.setItem("merchlab_demo_tasks", "[]");
      setNotice("演示数据已重置，请重新进入演示店铺。");
      await refreshShops();
      setActiveTab("home");
    });
  }

  function uploadFiles(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedShop) {
      setError("请先创建或选择店铺。");
      return;
    }
    const form = new FormData(event.currentTarget);
    runTask(async () => {
      const result = await api.upload(selectedShop.id, form);
      setValidation(result.validation);
      setUploadBatchId(result.upload_id);
      setNotice(result.validation.can_start_analysis ? "数据校验通过，可以启动经营分析。" : "数据校验未通过，请查看错误详情。");
    });
  }

  function runAnalysis() {
    if (!selectedShop) return;
    if (!uploadBatchId) {
      setError("请先选择本次上传批次，再启动分析。");
      return;
    }
    runTask(async () => {
      const result = await api.runAnalysis(selectedShop.id, uploadBatchId);
      if (result.status !== "succeeded") throw new Error(result.error_message || "分析任务失败。");
      await loadShopData(selectedShop);
      setNotice("经营分析已完成。");
      setActiveTab("overview");
    });
  }

  function deleteCurrentData() {
    if (!selectedShop) return;
    runTask(async () => {
      await api.deleteData(selectedShop.id);
      setDashboard(null);
      setSkus([]);
      setDiagnoses([]);
      setStrategies([]);
      setExperiments([]);
      setValidation(null);
      setUploadBatchId("");
      setNotice("测试数据已删除。");
      await refreshShops();
      setActiveTab("import");
    });
  }

  function loadSkuDetail(sku: Sku) {
    if (!selectedShop) return;
    setSelectedSku(sku);
    if ((sku.contribution_profit || 0) < 0) completeTask("negative-profit");
    if (sku.risk_type.includes("库存") || sku.inventory_days > 45) completeTask("inventory-risk");
    runTask(async () => {
      setSkuDetail(await api.skuDetail(selectedShop.id, sku.sku_code));
    });
  }

  function refreshStrategies(nextPreference: string) {
    if (!selectedShop) return;
    setStrategyPreference(nextPreference);
    const query = nextPreference ? `?preference=${nextPreference}` : "";
    runTask(async () => setStrategies(await api.strategies(selectedShop.id, query)));
  }

  function toggleCompare(id: string) {
    const strategy = strategies.find((item) => item.id === id);
    if (strategy && strategy.strategy_code.startsWith("R009") && !strategy.is_disabled && !strategy.action_type.includes("price")) {
      completeTask("non-price-strategy");
    }
    void api.track({ event_name: "strategy_compared", shop_id: selectedShop?.id, strategy_id: id });
    setStrategyCompare((current) => {
      if (current.includes(id)) return current.filter((item) => item !== id);
      if (current.length >= 3) return current;
      return [...current, id];
    });
  }

  function createExperiment(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedShop) return;
    const form = new FormData(event.currentTarget);
    runTask(async () => {
      const payload = Object.fromEntries(form.entries());
      if (!payload.control_sku) delete payload.control_sku;
      await api.createExperiment(selectedShop.id, payload);
      completeTask("experiment-created");
      setExperiments(await api.experiments(selectedShop.id));
      setNotice("实验已创建。");
      setActiveTab("experiments");
    });
  }

  const comparedStrategies = useMemo(
    () => strategies.filter((strategy) => strategyCompare.includes(strategy.id)),
    [strategies, strategyCompare]
  );

  const currentStrategies = selectedSku ? strategies.filter((item) => item.sku_code === selectedSku.sku_code) : [];

  return (
    <div className="min-h-screen bg-wash">
      <aside className="fixed inset-y-0 left-0 hidden w-64 flex-col bg-[#101815] p-5 text-white lg:flex">
        <div className="mb-7 flex items-center gap-3">
          <div className="grid h-10 w-10 place-items-center rounded-ui bg-emerald-200 font-bold text-emerald-950">M</div>
          <div>
            <strong className="block">商策AI MerchLab</strong>
            <span className="text-xs text-white/55">V0.1.1 公网演示版</span>
          </div>
        </div>
        <nav className="grid gap-1">
          {tabs.map(([id, label]) => (
            <button
              key={id}
              className={`rounded-ui px-3 py-2.5 text-left text-sm ${activeTab === id ? "bg-white/12 text-white" : "text-white/65 hover:bg-white/8"}`}
              onClick={() => setActiveTab(id)}
            >
              {label}
            </button>
          ))}
        </nav>
        <div className="mt-auto rounded-ui border border-white/10 bg-white/5 p-3 text-xs leading-6 text-white/65">
          <DemoTaskPanel completedTasks={completedTasks} compact />
          <div className="my-3 h-px bg-white/10" />
          <strong className="block text-white">数据原则</strong>
          当前为产品演示版本，请勿上传真实订单、客户、供应商或地址信息。
        </div>
      </aside>

      <main className="lg:ml-64">
        <header className="sticky top-0 z-10 border-b border-line bg-wash/95 px-5 py-4 backdrop-blur lg:px-8">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="text-xs text-muted">面向中小电商商家和分销商</p>
              <h1 className="text-2xl font-semibold leading-tight">经营利润诊断、策略推荐与增长实验平台</h1>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <select
                className="h-10 rounded-ui border border-line bg-white px-3 text-sm"
                value={selectedShop?.id || ""}
                onChange={(event) => {
                  const shop = shops.find((item) => item.id === event.target.value);
                  if (shop) void loadShopData(shop);
                }}
              >
                <option value="">选择店铺</option>
                {shops.map((shop) => (
                  <option key={shop.id} value={shop.id}>
                    {shop.is_demo ? "演示｜" : ""}
                    {shop.name}
                  </option>
                ))}
              </select>
              {selectedShop?.is_demo ? <Pill className="border-emerald-100 bg-emerald-50 text-emerald-700">演示数据</Pill> : null}
              {selectedShop?.is_demo ? <button className="h-10 rounded-ui border border-line bg-white px-3 text-sm" onClick={resetDemoShop}>重置演示</button> : null}
            </div>
          </div>
          <div className="mt-3 flex flex-wrap gap-2 lg:hidden">
            {tabs.map(([id, label]) => (
              <button key={id} className={`rounded-ui border px-3 py-2 text-xs ${activeTab === id ? "border-brand bg-emerald-50 text-brandDark" : "border-line bg-white"}`} onClick={() => setActiveTab(id)}>
                {label}
              </button>
            ))}
          </div>
        </header>

        <div className="px-5 py-5 lg:px-8">
          {notice ? <div className="mb-4 rounded-ui border border-emerald-100 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">{notice}</div> : null}
          {error ? <div className="mb-4 rounded-ui border border-red-100 bg-red-50 px-4 py-3 text-sm text-red-800">{error}</div> : null}
          {isPending ? <div className="mb-4 rounded-ui border border-line bg-white px-4 py-3 text-sm text-muted">正在处理...</div> : null}
          {selectedShop?.is_demo && !guideHidden ? <DemoGuide hideGuide={hideGuide} /> : null}
          {selectedShop?.is_demo ? <div className="mb-4 lg:hidden"><DemoTaskPanel completedTasks={completedTasks} /></div> : null}

          {activeTab === "home" ? (
            <HomeView shops={shops} createShop={createShop} createDemoShop={createDemoShop} loadShopData={loadShopData} setActiveTab={setActiveTab} />
          ) : null}
          {activeTab === "import" ? (
            <ImportView selectedShop={selectedShop} validation={validation} uploadFiles={uploadFiles} runAnalysis={runAnalysis} deleteCurrentData={deleteCurrentData} />
          ) : null}
          {activeTab === "overview" ? <OverviewView dashboard={dashboard} setActiveTab={setActiveTab} /> : null}
          {activeTab === "skus" ? (
            <SkuView skus={skus} selectedSku={selectedSku} skuDetail={skuDetail} loadSkuDetail={loadSkuDetail} strategies={currentStrategies} setActiveTab={setActiveTab} />
          ) : null}
          {activeTab === "diagnoses" ? <DiagnosisView diagnoses={diagnoses} setActiveTab={setActiveTab} /> : null}
          {activeTab === "strategies" ? (
            <StrategyView
              strategies={strategies}
              strategyPreference={strategyPreference}
              refreshStrategies={refreshStrategies}
              comparedStrategies={comparedStrategies}
              toggleCompare={toggleCompare}
              selectedExperimentStrategy={selectedExperimentStrategy}
              setSelectedExperimentStrategy={setSelectedExperimentStrategy}
              createExperiment={createExperiment}
            />
          ) : null}
          {activeTab === "experiments" ? <ExperimentView experiments={experiments} completeTask={completeTask} /> : null}
          {activeTab === "report" ? <ReportView selectedShop={selectedShop} dashboard={dashboard} /> : null}
        </div>
      </main>
    </div>
  );
}

function DemoGuide({ hideGuide }: { hideGuide: () => void }) {
  return (
    <Panel className="mb-4 border-emerald-100 bg-emerald-50">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="mb-2 text-xs font-medium text-emerald-700">5分钟演示路径</p>
          <div className="grid gap-2 text-sm text-emerald-900 md:grid-cols-5">
            {["查看店铺整体利润", "找到高风险SKU", "查看问题诊断", "比较推荐策略", "创建实验并查看复盘"].map((item, index) => (
              <div key={item} className="rounded-ui border border-emerald-100 bg-white/70 p-3">
                <strong className="block">第{index + 1}步</strong>
                <span>{item}</span>
              </div>
            ))}
          </div>
        </div>
        <button className="rounded-ui border border-emerald-200 bg-white px-3 py-2 text-sm text-emerald-800" onClick={hideGuide}>跳过引导</button>
      </div>
    </Panel>
  );
}

function DemoTaskPanel({ completedTasks, compact = false }: { completedTasks: DemoTaskId[]; compact?: boolean }) {
  return (
    <div className={compact ? "" : "rounded-ui border border-line bg-white p-4"}>
      <strong className={compact ? "mb-2 block text-white" : "mb-3 block text-ink"}>体验任务</strong>
      <div className="grid gap-2">
        {demoTasks.map((task) => {
          const done = completedTasks.includes(task.id);
          return (
            <div key={task.id} className={`flex items-center gap-2 text-xs ${compact ? "text-white/70" : "text-muted"}`}>
              <span className={`grid h-5 w-5 shrink-0 place-items-center rounded-full border ${done ? "border-emerald-300 bg-emerald-200 text-emerald-950" : compact ? "border-white/20" : "border-line"}`}>
                {done ? "✓" : ""}
              </span>
              <span>{task.label}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function HomeView({
  shops,
  createShop,
  createDemoShop,
  loadShopData,
  setActiveTab
}: {
  shops: Shop[];
  createShop: (event: FormEvent<HTMLFormElement>) => void;
  createDemoShop: () => void;
  loadShopData: (shop: Shop) => Promise<void>;
  setActiveTab: (tab: Tab) => void;
}) {
  return (
    <div className="grid gap-5 xl:grid-cols-[1.15fr_0.85fr]">
      <Panel>
        <p className="mb-2 text-xs text-muted">公网演示版 · 演示数据</p>
        <h2 className="mb-3 text-3xl font-semibold leading-tight">从经营数据中发现利润问题，生成可执行策略，并通过实验验证策略是否有效。</h2>
        <p className="max-w-3xl leading-7 text-muted">
          商策AI MerchLab 面向中小电商商家和分销商，帮助你在5分钟内看懂店铺利润、定位风险SKU、比较策略并查看实验复盘。当前版本适合面试展示、作品集访问和受控用户测试。
        </p>
        <div className="mt-5 grid gap-3 sm:grid-cols-3">
          <div className="rounded-ui border border-line p-4"><strong>利润诊断</strong><p className="mt-2 text-sm text-muted">看清收入、成本、退款、推广对利润的影响。</p></div>
          <div className="rounded-ui border border-line p-4"><strong>策略机会</strong><p className="mt-2 text-sm text-muted">把问题转成可比较、可执行、有约束说明的策略。</p></div>
          <div className="rounded-ui border border-line p-4"><strong>实验复盘</strong><p className="mt-2 text-sm text-muted">用前后对比或对照SKU判断策略是否值得扩大。</p></div>
        </div>
        <button className="mt-5 h-12 rounded-ui bg-brand px-5 text-white" type="button" onClick={createDemoShop}>一键体验演示店铺</button>
        <p className="mt-3 text-xs text-muted">演示数据不代表真实商家经营结果。请勿上传真实订单、客户信息、供应商报价、手机号、地址或其他敏感数据。</p>
      </Panel>

      <Panel>
        <h2 className="mb-4 text-xl font-semibold">上传测试数据</h2>
        <form className="grid gap-3" onSubmit={createShop}>
          <input className="h-11 rounded-ui border border-line px-3" name="name" placeholder="店铺名称" required />
          <select className="h-11 rounded-ui border border-line px-3" name="platform" defaultValue="pinduoduo">
            <option value="pinduoduo">拼多多</option>
            <option value="douyin">抖音</option>
            <option value="taobao">淘宝</option>
            <option value="other">其他</option>
          </select>
          <input className="h-11 rounded-ui border border-line px-3" name="category" placeholder="主营类目，例如家清纸品" />
          <button className="h-11 rounded-ui border border-line bg-white" type="submit">创建测试店铺并上传CSV</button>
          <button className="h-11 rounded-ui bg-brand text-white" type="button" onClick={createDemoShop}>一键体验演示店铺</button>
          <p className="text-xs leading-5 text-muted">当前不是正式商家数据托管服务。上传功能仅用于测试标准CSV模板。</p>
        </form>
      </Panel>

      <Panel className="xl:col-span-2">
        <div className="mb-4 flex items-center justify-between gap-3">
          <h2 className="text-xl font-semibold">最近分析任务</h2>
          <span className="text-xs text-muted">来自 shops / analysis_runs 状态</span>
        </div>
        {shops.length ? (
          <div className="table-scroll">
            <table>
              <thead><tr><th>店铺</th><th>平台</th><th>状态</th><th>数据类型</th><th>创建时间</th><th>操作</th></tr></thead>
              <tbody>
                {shops.map((shop) => (
                  <tr key={shop.id}>
                    <td>{shop.name}</td>
                    <td>{shop.platform}</td>
                    <td><Pill className={tone(shop.status)}>{shop.status}</Pill></td>
                    <td>{shop.is_demo ? "演示数据" : "上传数据"}</td>
                    <td>{new Date(shop.created_at).toLocaleString("zh-CN")}</td>
                    <td>
                      <button
                        className="rounded-ui border border-line px-3 py-1.5 text-sm"
                        onClick={() => {
                          void loadShopData(shop);
                          setActiveTab(shop.status === "created" ? "import" : "overview");
                        }}
                      >
                        打开
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState text="暂无店铺。创建店铺或进入演示店铺开始。" />
        )}
      </Panel>
    </div>
  );
}

function ImportView({
  selectedShop,
  validation,
  uploadFiles,
  runAnalysis,
  deleteCurrentData
}: {
  selectedShop: Shop | null;
  validation: UploadValidation | null;
  uploadFiles: (event: FormEvent<HTMLFormElement>) => void;
  runAnalysis: () => void;
  deleteCurrentData: () => void;
}) {
  return (
    <div className="grid gap-5 xl:grid-cols-[0.85fr_1.15fr]">
      <Panel>
        <h2 className="mb-4 text-xl font-semibold">上传CSV</h2>
        <p className="mb-4 text-sm leading-6 text-muted">当前店铺：{selectedShop?.name || "未选择"}</p>
        <div className="mb-4 rounded-ui border border-amber-100 bg-amber-50 p-3 text-sm leading-6 text-amber-800">
          当前为产品演示版本，请勿上传真实订单、客户信息、供应商报价、手机号、地址或其他敏感数据。服务器只接受 `.csv`，单文件不超过5MB，并会拒绝明显个人信息字段。
        </div>
        <form className="grid gap-4" onSubmit={uploadFiles}>
          <label className="grid gap-2 text-sm">SKU经营汇总CSV<input className="rounded-ui border border-line bg-white p-2" type="file" name="sku_operations" accept=".csv" required /></label>
          <label className="grid gap-2 text-sm">SKU成本CSV<input className="rounded-ui border border-line bg-white p-2" type="file" name="sku_costs" accept=".csv" required /></label>
          <label className="grid gap-2 text-sm">退款评价CSV（可选）<input className="rounded-ui border border-line bg-white p-2" type="file" name="refunds_reviews" accept=".csv" /></label>
          <button className="h-11 rounded-ui bg-brand text-white" type="submit" disabled={!selectedShop}>上传并校验</button>
          <button className="h-11 rounded-ui border border-brand bg-emerald-50 text-brandDark disabled:opacity-50" type="button" onClick={runAnalysis} disabled={!validation?.can_start_analysis}>
            启动经营分析
          </button>
          <button className="h-11 rounded-ui border border-red-100 bg-red-50 text-red-700 disabled:opacity-50" type="button" onClick={deleteCurrentData} disabled={!selectedShop}>
            立即删除测试数据
          </button>
        </form>
      </Panel>

      <Panel>
        <h2 className="mb-4 text-xl font-semibold">数据校验结果</h2>
        {!validation ? <EmptyState text="上传后会显示文件名、行数、日期范围、SKU数量、必填字段、重复数据、无法识别SKU和错误详情。" /> : null}
        {validation ? (
          <div className="grid gap-4">
            <div className={`rounded-ui border p-4 ${validation.can_start_analysis ? "border-emerald-100 bg-emerald-50 text-emerald-800" : "border-red-100 bg-red-50 text-red-800"}`}>
              {validation.can_start_analysis ? "校验通过，可以启动分析。" : "校验未通过，禁止启动分析。"}
            </div>
            <div className="grid gap-3 rounded-ui border border-line bg-wash p-4 text-sm md:grid-cols-2">
              <div><strong>数据完整度：{validation.completeness_level}</strong><p className="mt-1 text-muted">可用：{validation.available_features.join("、") || "-"}</p></div>
              <div><strong>暂不可用</strong><p className="mt-1 text-muted">{validation.unavailable_features.join("、") || "无"}；缺失：{validation.missing_for_next_level.join("、") || "无"}</p></div>
            </div>
            <div className="table-scroll">
              <table>
                <thead><tr><th>文件</th><th>行数</th><th>日期范围</th><th>SKU数</th><th>必填字段</th><th>重复数据</th></tr></thead>
                <tbody>
                  {validation.files.map((file) => (
                    <tr key={file.file_type}>
                      <td>{file.filename}</td>
                      <td>{file.row_count}</td>
                      <td>{file.date_range[0] || "-"} 至 {file.date_range[1] || "-"}</td>
                      <td>{file.sku_count}</td>
                      <td>{file.required_fields_ok ? "通过" : file.missing_fields.join("、")}</td>
                      <td>{file.duplicate_count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {[...validation.blocking_errors, ...validation.warnings].map((issue, index) => (
              <div key={`${issue.file_type}-${index}`} className={`rounded-ui border p-3 text-sm ${issue.level === "error" ? "border-red-100 bg-red-50 text-red-800" : "border-amber-100 bg-amber-50 text-amber-800"}`}>
                <strong>{issue.file_type}</strong> {issue.field ? `· ${issue.field}` : ""}：{issue.message}
                {issue.rows.length ? <span> 行：{issue.rows.join(", ")}</span> : null}
              </div>
            ))}
          </div>
        ) : null}
      </Panel>
    </div>
  );
}

function OverviewView({ dashboard, setActiveTab }: { dashboard: Dashboard | null; setActiveTab: (tab: Tab) => void }) {
  if (!dashboard) return <EmptyState text="暂无看板数据。请先上传数据并启动经营分析，或进入演示店铺。" />;
  const k = dashboard.kpis;
  const usesGrossProfit = dashboard.profit_metric_mode === "gross_profit";
  const primaryProfitLabel = usesGrossProfit ? "基础毛利" : "贡献利润";
  const primaryProfit = usesGrossProfit ? k.gross_profit : k.contribution_profit;
  const primaryMargin = usesGrossProfit ? k.gross_margin : k.contribution_margin;
  const primaryTrendKey = usesGrossProfit ? "gross_profit" : "contribution_profit";
  return (
    <div className="grid gap-5">
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        <Metric label="净销售收入" value={money(k.net_sales_revenue)} helper={`${dashboard.period.start} 至 ${dashboard.period.end}`} />
        <Metric label={primaryProfitLabel} value={money(primaryProfit)} helper={`${primaryProfitLabel}率 ${pct(primaryMargin)} · ${dashboard.completeness_level}`} />
        <Metric label="推广费用" value={money(k.ad_spend)} helper={`退款金额 ${money(k.refund_amount)}`} />
        <Metric label="风险SKU" value={`${k.loss_sku_count || 0} / ${k.inventory_risk_sku_count || 0}`} helper="亏损SKU / 库存风险SKU" />
      </div>
      <Panel className="border-emerald-100 bg-emerald-50">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold">建议先处理什么</h2>
            <p className="mt-1 text-sm text-emerald-800">{dashboard.high_priority_issues[0]?.title || "先查看风险SKU和策略机会。"}</p>
          </div>
          <button className="rounded-ui bg-brand px-4 py-2 text-sm text-white" onClick={() => setActiveTab("skus")}>查看风险SKU</button>
        </div>
      </Panel>
      <Panel>
        <h2 className="mb-4 text-xl font-semibold">经营趋势</h2>
        <div className="h-80">
          <ResponsiveContainer>
            <LineChart data={dashboard.trend}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="stat_date" tick={{ fontSize: 12 }} />
              <YAxis tick={{ fontSize: 12 }} />
              <Tooltip />
              <Legend />
              <Line type="monotone" dataKey="net_sales_revenue" name="净销售收入" stroke="#62706a" dot={false} />
              <Line type="monotone" dataKey={primaryTrendKey} name={primaryProfitLabel} stroke="#0f8f72" dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </Panel>
      <div className="grid gap-5 xl:grid-cols-2">
        <Panel>
          <h2 className="mb-4 text-xl font-semibold">高优先级问题</h2>
          <div className="grid gap-3">
            {dashboard.high_priority_issues.map((item) => (
              <div className="rounded-ui border border-line p-4" key={`${item.rule_id}-${item.sku_code}`}>
                <div className="mb-2 flex justify-between gap-3"><strong>{item.title}</strong><Pill className={tone(item.severity)}>{item.severity}</Pill></div>
                <p className="text-sm text-muted">{item.sku_code} · {item.analysis_window}</p>
                <p className="mt-2 text-sm">{item.evidence.join("；")}</p>
              </div>
            ))}
          </div>
        </Panel>
        <Panel>
          <h2 className="mb-4 text-xl font-semibold">推荐处理动作</h2>
          <div className="grid gap-3">
            {dashboard.recommended_actions.map((item) => (
              <div className="rounded-ui border border-line p-4" key={item.id || `${item.sku_code}-${item.strategy_name}`}>
                <div className="mb-2 flex justify-between gap-3"><strong>{item.strategy_name}</strong><Pill className={item.is_disabled ? tone("受限") : "border-emerald-100 bg-emerald-50 text-emerald-700"}>{item.is_disabled ? "受限" : "可执行"}</Pill></div>
                <p className="text-sm text-muted">{item.sku_code} · 优先级 {item.priority_score}</p>
                <p className="mt-2 text-sm">{item.recommended_action}</p>
              </div>
            ))}
          </div>
        </Panel>
      </div>
    </div>
  );
}

function SkuView({
  skus,
  selectedSku,
  skuDetail,
  loadSkuDetail,
  strategies,
  setActiveTab
}: {
  skus: Sku[];
  selectedSku: Sku | null;
  skuDetail: Awaited<ReturnType<typeof api.skuDetail>> | null;
  loadSkuDetail: (sku: Sku) => void;
  strategies: Strategy[];
  setActiveTab: (tab: Tab) => void;
}) {
  const [sortBy, setSortBy] = useState<keyof Sku>("contribution_profit");
  const [order, setOrder] = useState<"asc" | "desc">("asc");
  const [riskFilter, setRiskFilter] = useState("");
  const [segmentFilter, setSegmentFilter] = useState("");
  const riskOptions = Array.from(new Set(skus.map((sku) => sku.risk_type)));
  const segmentOptions = Array.from(new Set(skus.map((sku) => sku.sku_segment)));
  const profitLabel = (sku: Sku) => {
    if (sku.profit_status === "calculated") return "贡献利润";
    if (sku.profit_status === "basic_profit_only") return "基础毛利";
    return "利润";
  };
  const profitValue = (sku: Sku) => {
    if (sku.profit_status === "calculated") return money(sku.contribution_profit);
    if (sku.profit_status === "basic_profit_only") return money(sku.gross_profit);
    return "成本缺失";
  };
  const marginValue = (sku: Sku) => {
    if (sku.profit_status === "calculated") return pct(sku.contribution_margin);
    if (sku.profit_status === "basic_profit_only") return pct(sku.gross_margin);
    return "无法计算";
  };
  const unitProfitValue = (sku: Sku) => {
    if (sku.profit_status === "calculated") return money(sku.unit_contribution_profit);
    if (sku.profit_status === "basic_profit_only") return money(sku.unit_gross_profit);
    return "成本缺失";
  };
  const visibleSkus = [...skus]
    .filter((sku) => !riskFilter || sku.risk_type === riskFilter)
    .filter((sku) => !segmentFilter || sku.sku_segment === segmentFilter)
    .sort((a, b) => {
      const av = Number(a[sortBy] || 0);
      const bv = Number(b[sortBy] || 0);
      return order === "asc" ? av - bv : bv - av;
    });
  if (!skus.length) return <EmptyState text="暂无SKU结果。请先运行经营分析。" />;
  return (
    <div className="grid gap-5">
      <Panel>
        <div className="mb-4 flex items-center justify-between gap-3">
          <h2 className="text-xl font-semibold">SKU利润与风险</h2>
          <span className="text-xs text-muted">点击SKU查看详情、诊断、限价和策略候选</span>
        </div>
        <div className="mb-4 grid gap-2 md:grid-cols-4">
          <select className="h-10 rounded-ui border border-line px-3 text-sm" value={String(sortBy)} onChange={(event) => setSortBy(event.target.value as keyof Sku)}>
            <option value="contribution_profit">贡献利润</option>
            <option value="net_sales_revenue">净销售收入</option>
            <option value="ad_roas">推广ROAS</option>
            <option value="refund_loss_rate">退款率</option>
            <option value="inventory_days">库存天数</option>
          </select>
          <select className="h-10 rounded-ui border border-line px-3 text-sm" value={order} onChange={(event) => setOrder(event.target.value as "asc" | "desc")}>
            <option value="asc">升序</option>
            <option value="desc">降序</option>
          </select>
          <select className="h-10 rounded-ui border border-line px-3 text-sm" value={segmentFilter} onChange={(event) => setSegmentFilter(event.target.value)}>
            <option value="">全部分层</option>
            {segmentOptions.map((item) => <option key={item} value={item}>{item}</option>)}
          </select>
          <select className="h-10 rounded-ui border border-line px-3 text-sm" value={riskFilter} onChange={(event) => setRiskFilter(event.target.value)}>
            <option value="">全部风险</option>
            {riskOptions.map((item) => <option key={item} value={item}>{item}</option>)}
          </select>
        </div>
        <div className="table-scroll">
          <table>
              <thead><tr><th>SKU</th><th>商品</th><th>分层</th><th>风险</th><th>净销售收入</th><th>利润指标</th><th>利润率</th><th>单件利润</th><th>ROAS</th><th>退款率</th><th>库存天数</th></tr></thead>
            <tbody>
              {visibleSkus.map((sku) => (
                <tr key={sku.id} className={selectedSku?.id === sku.id ? "bg-emerald-50" : ""} onClick={() => loadSkuDetail(sku)}>
                  <td><strong>{sku.sku_code}</strong></td>
                  <td>{sku.sku_name}</td>
                  <td><Pill className={tone(sku.sku_segment)}>{sku.sku_segment}</Pill></td>
                  <td>{sku.risk_type}</td>
                  <td>{money(sku.net_sales_revenue)}</td>
                  <td>{profitValue(sku)}</td>
                  <td>{marginValue(sku)}</td>
                  <td>{unitProfitValue(sku)}</td>
                  <td>{sku.ad_roas.toFixed(2)}</td>
                  <td>{pct(sku.refund_loss_rate)}</td>
                  <td>{sku.inventory_days.toFixed(1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
      {selectedSku ? (
        <div className="grid gap-5 xl:grid-cols-2">
          <Panel>
            <h2 className="mb-4 text-xl font-semibold">{selectedSku.sku_code} 详情</h2>
            <div className="grid gap-3 sm:grid-cols-3">
              <Metric label="收入" value={money(selectedSku.net_sales_revenue)} helper="净销售收入" />
              <Metric label={profitLabel(selectedSku)} value={profitValue(selectedSku)} helper={selectedSku.profit_status === "calculated" ? `区间 ${money(selectedSku.contribution_profit_lower || selectedSku.contribution_profit)}—${money(selectedSku.contribution_profit_upper || selectedSku.contribution_profit)}` : selectedSku.profit_status === "basic_profit_only" ? `基础毛利率 ${pct(selectedSku.gross_margin)}` : "成本缺失，暂无法计算利润"} />
              <Metric label="库存" value={`${selectedSku.inventory_days.toFixed(1)}天`} helper={selectedSku.risk_type} />
            </div>
            {skuDetail?.costs?.[0] ? (
              <div className="mt-4 grid gap-2 text-sm">
                <p>最低允许售价：{String(skuDetail.costs[0].min_allowed_price || "-")}</p>
                <p>成本模式：{String(skuDetail.costs[0].cost_mode || "-")}</p>
                <p>采购提前期：{String(skuDetail.costs[0].lead_time_days || "-")} 天</p>
              </div>
            ) : null}
          </Panel>
          <Panel>
            <h2 className="mb-4 text-xl font-semibold">关联诊断与策略</h2>
            <div className="mb-3 flex flex-wrap gap-2">
              <button className="rounded-ui bg-brand px-4 py-2 text-sm text-white" onClick={() => setActiveTab("diagnoses")}>查看诊断</button>
              <button className="rounded-ui border border-line bg-white px-4 py-2 text-sm" onClick={() => setActiveTab("strategies")}>比较策略</button>
            </div>
            <div className="grid gap-3">
              {(skuDetail?.diagnoses || []).map((diagnosis) => (
                <div className="rounded-ui border border-line p-3" key={diagnosis.id}>
                  <strong>{diagnosis.title}</strong>
                  <p className="mt-1 text-sm text-muted">{diagnosis.evidence.join("；")}</p>
                </div>
              ))}
              {strategies.map((strategy) => (
                <div className="rounded-ui border border-line p-3" key={strategy.id}>
                  <strong>{strategy.strategy_name}</strong>
                  <p className="mt-1 text-sm text-muted">优先级 {strategy.priority_score} · {strategy.recommended_action}</p>
                </div>
              ))}
            </div>
          </Panel>
        </div>
      ) : null}
    </div>
  );
}

function DiagnosisView({ diagnoses, setActiveTab }: { diagnoses: Diagnosis[]; setActiveTab: (tab: Tab) => void }) {
  if (!diagnoses.length) return <EmptyState text="暂无结构化诊断。请先运行经营分析。" />;
  return (
    <Panel>
      <h2 className="mb-4 text-xl font-semibold">AI诊断中心</h2>
      <div className="grid gap-4">
        {diagnoses.map((diagnosis) => (
          <article className="rounded-ui border border-line p-4" key={diagnosis.id}>
            <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
              <div><h3 className="text-lg font-semibold">{diagnosis.title}</h3><p className="text-sm text-muted">{diagnosis.rule_id} · {diagnosis.sku_code} · {diagnosis.analysis_window}</p></div>
              <Pill className={tone(diagnosis.severity)}>{diagnosis.severity}</Pill>
            </div>
            <p className="text-sm leading-6">{diagnosis.observation}</p>
            <div className="mt-3 grid gap-2 md:grid-cols-3">
              {diagnosis.evidence.map((item) => <div className="rounded-ui border border-line bg-wash p-3 text-sm" key={item}>{item}</div>)}
            </div>
            <div className="mt-3 grid gap-3 md:grid-cols-3">
              <div><strong className="text-sm">可能原因</strong><p className="mt-1 text-sm text-muted">{diagnosis.possible_causes.join("；")}</p></div>
              <div><strong className="text-sm">不确定性</strong><p className="mt-1 text-sm text-muted">{diagnosis.uncertainty}</p></div>
              <div><strong className="text-sm">建议动作</strong><p className="mt-1 text-sm text-muted">{diagnosis.recommended_actions.join("；")}</p></div>
            </div>
            <button className="mt-4 rounded-ui bg-brand px-4 py-2 text-sm text-white" onClick={() => setActiveTab("strategies")}>查看策略</button>
          </article>
        ))}
      </div>
    </Panel>
  );
}

function StrategyView({
  strategies,
  strategyPreference,
  refreshStrategies,
  comparedStrategies,
  toggleCompare,
  selectedExperimentStrategy,
  setSelectedExperimentStrategy,
  createExperiment
}: {
  strategies: Strategy[];
  strategyPreference: string;
  refreshStrategies: (preference: string) => void;
  comparedStrategies: Strategy[];
  toggleCompare: (id: string) => void;
  selectedExperimentStrategy: Strategy | null;
  setSelectedExperimentStrategy: (strategy: Strategy) => void;
  createExperiment: (event: FormEvent<HTMLFormElement>) => void;
}) {
  const [actionFilter, setActionFilter] = useState("");
  const [executionFilter, setExecutionFilter] = useState("");
  const actionOptions = Array.from(new Set(strategies.map((strategy) => strategy.action_type)));
  const visibleStrategies = strategies
    .filter((strategy) => !actionFilter || strategy.action_type === actionFilter)
    .filter((strategy) => executionFilter === "enabled" ? !strategy.is_disabled : executionFilter === "disabled" ? strategy.is_disabled : true);
  if (!strategies.length) return <EmptyState text="暂无策略候选。请先运行经营分析。" />;
  return (
    <div className="grid gap-5">
      <Panel>
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-xl font-semibold">策略机会池</h2>
          <div className="flex flex-wrap gap-2">
            {[["", "优先级"], ["low_risk", "低风险"], ["fast", "快速见效"], ["high_profit", "高利润影响"]].map(([id, label]) => (
              <button key={id} className={`rounded-ui border px-3 py-2 text-sm ${strategyPreference === id ? "border-brand bg-emerald-50 text-brandDark" : "border-line bg-white"}`} onClick={() => refreshStrategies(id)}>
                {label}
              </button>
            ))}
          </div>
        </div>
        <div className="mb-4 grid gap-2 md:grid-cols-2">
          <select className="h-10 rounded-ui border border-line px-3 text-sm" value={actionFilter} onChange={(event) => setActionFilter(event.target.value)}>
            <option value="">全部动作类型</option>
            {actionOptions.map((item) => <option key={item} value={item}>{item}</option>)}
          </select>
          <select className="h-10 rounded-ui border border-line px-3 text-sm" value={executionFilter} onChange={(event) => setExecutionFilter(event.target.value)}>
            <option value="">全部执行状态</option>
            <option value="enabled">可执行</option>
            <option value="disabled">受限</option>
          </select>
        </div>
        <div className="grid gap-4 xl:grid-cols-3">
          {visibleStrategies.map((strategy) => (
            <article className="rounded-ui border border-line p-4" key={strategy.id}>
              <div className="mb-3 flex justify-between gap-3">
                <div><h3 className="font-semibold">{strategy.strategy_name}</h3><p className="text-sm text-muted">{strategy.sku_code} · {strategy.issue_type}</p></div>
                <Pill className={strategy.is_disabled ? tone("受限") : "border-emerald-100 bg-emerald-50 text-emerald-700"}>{strategy.is_disabled ? "受限" : "可执行"}</Pill>
              </div>
              <div className="mb-3 grid grid-cols-3 gap-2 text-center text-xs">
                <div className="rounded-ui bg-wash p-2"><strong className="block text-base">{strategy.priority_score}</strong>总分</div>
                <div className="rounded-ui bg-wash p-2"><strong className="block text-base">{strategy.expected_impact}</strong>影响</div>
                <div className="rounded-ui bg-wash p-2"><strong className="block text-base">{strategy.risk_penalty}</strong>风险扣分</div>
              </div>
              <p className="text-sm leading-6 text-muted">{strategy.strategy_code} · {strategy.action_type} · 推荐实验：{strategy.recommended_experiment_method}</p>
              <p className="mt-2 text-sm leading-6 text-muted">{strategy.recommended_action}</p>
              <p className="mt-2 text-xs text-muted">预计利润影响：{strategy.estimated_profit_impact_lower == null ? "暂无法可靠量化" : `${money(strategy.estimated_profit_impact_lower)}—${money(strategy.estimated_profit_impact_upper || 0)}`}</p>
              {strategy.disabled_reason ? <p className="mt-2 rounded-ui bg-amber-50 p-2 text-xs text-amber-800">{strategy.disabled_reason}</p> : null}
              <div className="mt-4 flex gap-2">
                <button className="rounded-ui border border-line px-3 py-2 text-sm" onClick={() => toggleCompare(strategy.id)}>对比</button>
                <a className={`rounded-ui px-3 py-2 text-sm ${strategy.is_disabled ? "pointer-events-none bg-gray-100 text-gray-400" : "bg-brand text-white"}`} href="#create-experiment" onClick={() => {
                  if (!strategy.is_disabled) setSelectedExperimentStrategy(strategy);
                }}>
                  创建实验
                </a>
              </div>
            </article>
          ))}
        </div>
      </Panel>
      <Panel>
        <h2 className="mb-4 text-xl font-semibold">策略对比</h2>
        <div className="table-scroll">
          <table>
            <thead><tr><th>策略</th><th>SKU</th><th>总分</th><th>置信度</th><th>可执行性</th><th>速度</th><th>限价适配</th></tr></thead>
            <tbody>
              {comparedStrategies.length ? comparedStrategies.map((strategy) => (
                <tr key={strategy.id}><td>{strategy.strategy_name}</td><td>{strategy.sku_code}</td><td>{strategy.priority_score}</td><td>{strategy.data_confidence}</td><td>{strategy.feasibility}</td><td>{strategy.speed}</td><td>{strategy.constraint_fit}</td></tr>
              )) : <tr><td colSpan={7}>最多选择三个策略进入对比。</td></tr>}
            </tbody>
          </table>
        </div>
      </Panel>
      <Panel className="scroll-mt-8" >
        <h2 id="create-experiment" className="mb-4 text-xl font-semibold">从策略创建实验</h2>
        <ExperimentForm strategies={strategies} selectedStrategy={selectedExperimentStrategy} createExperiment={createExperiment} />
      </Panel>
    </div>
  );
}

function ExperimentForm({ strategies, selectedStrategy, createExperiment }: { strategies: Strategy[]; selectedStrategy: Strategy | null; createExperiment: (event: FormEvent<HTMLFormElement>) => void }) {
  const first = selectedStrategy || strategies.find((item) => !item.is_disabled) || strategies[0];
  const metricOptions = ["贡献利润", "转化率", "退款损失率", "推广ROAS", "单件贡献利润"];
  return (
    <form key={first?.id} className="grid gap-3 md:grid-cols-2" onSubmit={createExperiment}>
      <input className="h-10 rounded-ui border border-line px-3" name="name" defaultValue={`${first?.strategy_name || "策略"}实验`} placeholder="实验名称" required />
      <select className="h-10 rounded-ui border border-line px-3" name="strategy_id" defaultValue={first?.id}>
        {strategies.map((strategy) => <option key={strategy.id} value={strategy.id} disabled={strategy.is_disabled}>{strategy.strategy_name}｜{strategy.sku_code}</option>)}
      </select>
      <input type="hidden" name="diagnosis_id" value={first?.diagnosis_id || ""} />
      <select className="h-10 rounded-ui border border-line px-3" name="method" defaultValue={first?.recommended_experiment_method || "before_after"}>
        <option value="before_after">前后对比</option>
        <option value="control_sku">对照SKU</option>
      </select>
      <input className="h-10 rounded-ui border border-line px-3" name="target_sku" defaultValue={first?.sku_code} placeholder="实验SKU" required />
      <input className="h-10 rounded-ui border border-line px-3" name="control_sku" placeholder="对照SKU，可选" />
      <input className="h-10 rounded-ui border border-line px-3" name="start_date" type="date" defaultValue="2026-07-01" required />
      <input className="h-10 rounded-ui border border-line px-3" name="end_date" type="date" defaultValue="2026-07-14" required />
      <select className="h-10 rounded-ui border border-line px-3" name="core_metric" defaultValue="贡献利润">
        {metricOptions.map((item) => <option key={item} value={item}>{item}</option>)}
      </select>
      <select className="h-10 rounded-ui border border-line px-3" name="guardrail_metric" defaultValue="退款损失率">
        {metricOptions.map((item) => <option key={item} value={item}>{item}</option>)}
      </select>
      <textarea className="min-h-24 rounded-ui border border-line p-3 md:col-span-2" name="hypothesis" defaultValue={`如果执行「${first?.strategy_name || "该策略"}」，则 ${first?.sku_code || "目标SKU"} 的核心指标会改善，且护栏指标不显著恶化。`} placeholder="实验假设" required />
      <textarea className="min-h-20 rounded-ui border border-line p-3 md:col-span-2" name="stop_condition" defaultValue="贡献利润连续3天低于基线且退款损失率上升超过2个百分点" placeholder="停止条件" required />
      <textarea className="min-h-20 rounded-ui border border-line p-3 md:col-span-2" name="notes" placeholder="备注" />
      <button className="h-11 rounded-ui bg-brand text-white md:col-span-2" type="submit">创建实验</button>
    </form>
  );
}

function ExperimentView({ experiments, completeTask }: { experiments: Experiment[]; completeTask: (taskId: DemoTaskId) => void }) {
  const [selectedExperimentId, setSelectedExperimentId] = useState(experiments[0]?.id || "");
  const [resultText, setResultText] = useState("");
  const [uploadText, setUploadText] = useState("");
  const [result, setResult] = useState<ExperimentResult | null>(null);
  useEffect(() => {
    if (experiments[0]?.id && !selectedExperimentId) setSelectedExperimentId(experiments[0].id);
  }, [experiments, selectedExperimentId]);
  async function loadResult(experimentId = selectedExperimentId) {
    if (!experimentId) return;
    const next = await api.experimentResult(experimentId);
    setResult(next);
    setResultText(`建议：${next.recommendation}｜样本量：${next.sample_size}｜净效果：${next.net_effect ?? "-"}｜${next.uncertainty}`);
    completeTask("result-viewed");
  }
  async function submitManualResult(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedExperimentId) return;
    const form = new FormData(event.currentTarget);
    const payload = Object.fromEntries([...form.entries()].map(([key, value]) => [key, Number(value) || value]));
    await api.manualExperimentResult(selectedExperimentId, payload);
    const result = await api.experimentResult(selectedExperimentId);
    setResult(result);
    completeTask("result-viewed");
    setResultText(`建议：${result.recommendation}｜样本量：${result.sample_size}｜核心指标变化：${result.core_metric_change ?? "-"}｜${result.uncertainty}`);
  }
  async function submitExperimentData(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedExperimentId) return;
    const form = new FormData(event.currentTarget);
    const uploadForm = new FormData();
    const file = form.get("file");
    if (file instanceof File) uploadForm.append("file", file);
    const phase = String(form.get("phase") || "treatment");
    const group = String(form.get("group") || "target");
    const upload = await api.uploadExperimentData(selectedExperimentId, uploadForm, phase, group);
    setUploadText(`已上传 ${upload.rows} 行实验数据：${upload.phase}/${upload.group}`);
  }
  async function analyzeSelectedExperiment() {
    if (!selectedExperimentId) return;
    const result = await api.analyzeExperiment(selectedExperimentId);
    setResult(result);
    completeTask("result-viewed");
    setResultText(`建议：${result.recommendation}｜样本量：${result.sample_size}｜净效果：${result.net_effect ?? "-"}｜${result.uncertainty}`);
  }
  return (
    <div className="grid gap-5">
      <Panel>
        <h2 className="mb-4 text-xl font-semibold">实验中心</h2>
        {experiments.length ? (
          <div className="table-scroll">
            <table>
              <thead><tr><th>实验</th><th>状态</th><th>方式</th><th>目标SKU</th><th>对照SKU</th><th>核心指标</th><th>护栏指标</th><th>进度</th><th>创建时间</th></tr></thead>
              <tbody>
                {experiments.map((experiment) => (
                  <tr key={experiment.id} className={selectedExperimentId === experiment.id ? "bg-emerald-50" : ""} onClick={() => setSelectedExperimentId(experiment.id)}><td>{experiment.name}</td><td>{experiment.status}</td><td>{experiment.method === "control_sku" ? "对照SKU" : "前后对比"}</td><td>{experiment.target_sku}</td><td>{experiment.control_sku || "-"}</td><td>{experiment.core_metric}</td><td>{experiment.guardrail_metric}</td><td>{Math.round(experiment.progress * 100)}%</td><td>{new Date(experiment.created_at).toLocaleString("zh-CN")}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <EmptyState text="暂无实验。请从策略机会池创建第一个前后对比或对照SKU实验。" />}
      </Panel>
      {experiments.length ? (
        <Panel>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="mb-1 text-xl font-semibold">实验复盘</h2>
              <p className="text-sm text-muted">演示店铺已预置两个完成实验，所有结果均为演示数据。</p>
            </div>
            <button className="rounded-ui bg-brand px-4 py-2 text-sm text-white" onClick={() => void loadResult()}>查看实验复盘</button>
          </div>
          {result ? (
            <div className="mt-4 grid gap-3 md:grid-cols-4">
              <Metric label="最终建议" value={result.recommendation} helper={result.data_sufficiency} />
              <Metric label="样本量" value={`${result.sample_size}`} helper="前后订单量合计" />
              <Metric label="核心指标变化" value={result.core_metric_change_rate == null ? "无法计算" : pct(result.core_metric_change_rate)} helper={`变化值 ${result.core_metric_change ?? "-"}`} />
              <Metric label="净实验效果" value={result.net_effect == null ? "无法计算" : pct(result.net_effect)} helper={result.method === "control_sku" ? "准实验净效果" : "前后变化率"} />
              <div className="rounded-ui border border-line bg-wash p-4 text-sm leading-6 md:col-span-4">
                <strong>不确定性：</strong>{result.uncertainty}<br />
                <strong>下一轮建议：</strong>{result.next_step}
              </div>
            </div>
          ) : null}
        </Panel>
      ) : null}
      {experiments.length ? (
        <Panel>
          <h2 className="mb-4 text-xl font-semibold">上传实验期数据并自动复盘</h2>
          <p className="mb-3 text-sm text-muted">可上传标准SKU经营汇总CSV。系统会复用店铺成本表和主分析利润口径，不要求CSV自带贡献利润字段。</p>
          <form className="grid gap-3 md:grid-cols-5" onSubmit={submitExperimentData}>
            <select className="h-10 rounded-ui border border-line px-3" value={selectedExperimentId} onChange={(event) => setSelectedExperimentId(event.target.value)}>
              {experiments.map((experiment) => <option key={experiment.id} value={experiment.id}>{experiment.name}</option>)}
            </select>
            <select className="h-10 rounded-ui border border-line px-3" name="phase" defaultValue="treatment">
              <option value="baseline">基线数据</option>
              <option value="treatment">实验期数据</option>
            </select>
            <select className="h-10 rounded-ui border border-line px-3" name="group" defaultValue="target">
              <option value="target">实验SKU</option>
              <option value="control">对照SKU</option>
            </select>
            <input className="h-10 rounded-ui border border-line px-3" name="file" type="file" accept=".csv" required />
            <button className="h-10 rounded-ui bg-brand px-4 text-white" type="submit">上传实验数据</button>
          </form>
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <button className="rounded-ui border border-brand bg-emerald-50 px-4 py-2 text-sm text-brandDark" onClick={analyzeSelectedExperiment}>启动实验分析</button>
            <span className="text-sm text-muted">{uploadText || "上传基线、实验期和对照数据后可生成复盘。"}</span>
          </div>
        </Panel>
      ) : null}
      {experiments.length ? (
        <Panel>
          <h2 className="mb-4 text-xl font-semibold">手工录入实验结果与复盘</h2>
          <p className="mb-3 text-sm text-muted">对照SKU实验属于准实验，不等同随机A/B测试。</p>
          <form className="grid gap-3 md:grid-cols-4" onSubmit={submitManualResult}>
            <select className="h-10 rounded-ui border border-line px-3" value={selectedExperimentId} onChange={(event) => setSelectedExperimentId(event.target.value)}>
              {experiments.map((experiment) => <option key={experiment.id} value={experiment.id}>{experiment.name}</option>)}
            </select>
            <input className="h-10 rounded-ui border border-line px-3" name="baseline_core_metric" placeholder="实验前核心指标" required />
            <input className="h-10 rounded-ui border border-line px-3" name="treatment_core_metric" placeholder="实验后核心指标" required />
            <input className="h-10 rounded-ui border border-line px-3" name="baseline_guardrail_metric" placeholder="实验前护栏指标" required />
            <input className="h-10 rounded-ui border border-line px-3" name="treatment_guardrail_metric" placeholder="实验后护栏指标" required />
            <input className="h-10 rounded-ui border border-line px-3" name="baseline_orders" placeholder="实验前订单量" required />
            <input className="h-10 rounded-ui border border-line px-3" name="treatment_orders" placeholder="实验后订单量" required />
            <input className="h-10 rounded-ui border border-line px-3" name="baseline_contribution_profit" placeholder="实验前贡献利润" required />
            <input className="h-10 rounded-ui border border-line px-3" name="treatment_contribution_profit" placeholder="实验后贡献利润" required />
            <button className="h-10 rounded-ui bg-brand px-4 text-white md:col-span-4" type="submit">保存并生成复盘</button>
          </form>
          {resultText ? <div className="mt-4 rounded-ui border border-emerald-100 bg-emerald-50 p-3 text-sm text-emerald-800">{resultText}</div> : null}
        </Panel>
      ) : null}
    </div>
  );
}

function ReportView({ selectedShop, dashboard }: { selectedShop: Shop | null; dashboard: Dashboard | null }) {
  if (!selectedShop || !dashboard) return <EmptyState text="暂无可导出的分析报告。请先运行经营分析。" />;
  const usesGrossProfit = dashboard.profit_metric_mode === "gross_profit";
  const primaryProfitLabel = usesGrossProfit ? "基础毛利" : "贡献利润";
  const primaryProfit = usesGrossProfit ? dashboard.kpis.gross_profit : dashboard.kpis.contribution_profit;
  return (
    <div className="grid gap-5">
      <Panel>
        <h2 className="mb-4 text-xl font-semibold">报告导出</h2>
        <p className="mb-4 text-sm text-muted">第一版支持HTML报告和策略候选CSV导出。</p>
        <div className="flex flex-wrap gap-3">
          <a className="rounded-ui bg-brand px-4 py-2 text-white" href={api.reportUrl(selectedShop.id, "html")} target="_blank">打开HTML报告</a>
          <a className="rounded-ui border border-line bg-white px-4 py-2" href={api.reportUrl(selectedShop.id, "csv")} target="_blank">导出策略CSV</a>
        </div>
      </Panel>
      <Panel>
        <h2 className="mb-4 text-xl font-semibold">报告内容预览</h2>
        <div className="grid gap-3 md:grid-cols-3">
          <Metric label="净销售收入" value={money(dashboard.kpis.net_sales_revenue)} helper="经营概况" />
          <Metric label={primaryProfitLabel} value={money(primaryProfit)} helper="SKU利润排名" />
          <Metric label="高优先级问题" value={`${dashboard.high_priority_issues.length}项`} helper="诊断与策略候选" />
        </div>
      </Panel>
    </div>
  );
}
