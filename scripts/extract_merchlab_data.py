from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

import docx
import openpyxl


SOURCE = Path("/Users/beibeibei/Desktop/商家策略AI MerchLab")
OUT = Path("/Users/beibeibei/Documents/商策ai/data/app-data.js")


def clean(value):
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, float):
        return round(value, 4)
    return value


def table_to_records(sheet, header_row=1, max_col=None):
    max_col = max_col or sheet.max_column
    headers = [clean(sheet.cell(header_row, col).value) for col in range(1, max_col + 1)]
    records = []
    for row in range(header_row + 1, sheet.max_row + 1):
        values = [clean(sheet.cell(row, col).value) for col in range(1, max_col + 1)]
        if not any(values):
            continue
        records.append({headers[i]: values[i] for i in range(len(headers)) if headers[i]})
    return records


def docx_paragraphs(path):
    document = docx.Document(path)
    return [p.text.strip() for p in document.paragraphs if p.text.strip()]


def docx_table(path, index):
    document = docx.Document(path)
    table = document.tables[index]
    headers = [cell.text.strip() for cell in table.rows[0].cells]
    records = []
    for row in table.rows[1:]:
        values = [cell.text.strip().replace("\n", " / ") for cell in row.cells]
        if any(values):
            records.append({headers[i]: values[i] for i in range(len(headers))})
    return records


def read_csv_template(name):
    path = SOURCE / name
    with path.open(newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.reader(handle))
    return {
        "file": name,
        "headers": rows[0] if rows else [],
        "example": rows[1] if len(rows) > 1 else [],
    }


def notebook_summary(path):
    notebook = json.loads(path.read_text(encoding="utf-8"))
    markdown = []
    code = []
    for cell in notebook.get("cells", []):
        source = "".join(cell.get("source", [])).strip()
        if not source:
            continue
        if cell.get("cell_type") == "markdown":
            markdown.append(source)
        elif cell.get("cell_type") == "code":
            code.append(source.splitlines()[0])
    return {
        "title": markdown[0].splitlines()[0].replace("#", "").strip() if markdown else "Notebook",
        "takeaways": [
            "数据完整度为 L3",
            "PAPER-T002 为高销量亏损 SKU",
            "PAPER-T005 存在库存积压",
            "PAPER-T006 存在缺货风险",
            "引擎能够识别模拟数据预埋的 8 类核心经营问题",
        ],
        "steps": [m.splitlines()[0].replace("#", "").strip() for m in markdown[:9]],
        "codeEntrypoints": code[:6],
    }


def parse_technical_spec(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    principles = []
    rules = []
    in_rules = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith(("1. **", "2. **", "3. **", "4. **", "5. **", "6. **")):
            principles.append(stripped.split("**")[1])
        if stripped.startswith("| R"):
            cells = [cell.strip() for cell in stripped.strip("|").split("|")]
            if len(cells) >= 3:
                rules.append({"rule": cells[0], "trigger": cells[1], "output": cells[2]})
        if stripped.startswith("## 6."):
            in_rules = True
        elif in_rules and stripped.startswith("## 7."):
            in_rules = False
    return {
        "principles": principles,
        "rules": rules,
        "acceptance": [
            "模拟数据可以一键运行",
            "净销售收入与模拟数据标准结果一致",
            "PAPER-T002 被识别为高销量亏损",
            "PAPER-T005 被识别为库存积压",
            "PAPER-T006 被识别为缺货风险",
            "所有诊断包含证据、置信度和实验模板",
            "输出 JSON 可被前端直接读取",
        ],
    }


def main():
    sim = openpyxl.load_workbook(SOURCE / "商策AI_模拟店铺数据集_V0.1.xlsx", data_only=True)
    dictionary = openpyxl.load_workbook(SOURCE / "商策AI_数据字典与模板_V0.1.xlsx", data_only=True)

    sku_summary = table_to_records(sim["SKU汇总分析"], max_col=19)
    sku_summary = [row for row in sku_summary if row.get("sku_code")]
    daily_trends = table_to_records(sim["每日店铺趋势"], max_col=7)
    issues = table_to_records(sim["问题标准答案"], max_col=11)
    issues = [row for row in issues if row.get("issue_id")]
    diagnoses = table_to_records(sim["预期AI诊断"], max_col=10)
    diagnoses = [row for row in diagnoses if row.get("diagnosis_id")]
    sku_master = table_to_records(sim["SKU主数据"], max_col=19)
    sku_master = [row for row in sku_master if row.get("sku_code")]
    refunds = table_to_records(sim["退款评价"], max_col=16)

    category_counts = Counter(row.get("manual_category", "其他") for row in refunds if row.get("manual_category"))
    refund_categories = [{"category": key, "count": value} for key, value in category_counts.most_common()]

    total = {
        "netRevenue": sum(float(row.get("净销售收入") or 0) for row in sku_summary),
        "profit": sum(float(row.get("贡献利润") or 0) for row in sku_summary),
        "adSpend": sum(float(row.get("推广费用") or 0) for row in sku_summary),
        "refund": sum(float(row.get("退款金额") or 0) for row in sku_summary),
        "orders": sum(float(row.get("30日订单数") or 0) for row in sku_summary),
        "units": sum(float(row.get("30日销售件数") or 0) for row in sku_summary),
    }
    total["profitMargin"] = total["profit"] / total["netRevenue"] if total["netRevenue"] else 0

    prd_path = SOURCE / "商策AI_产品整体架构与页面信息架构_PRD_V0.1.docx"
    hypothesis_path = SOURCE / "商策AI MerchLab 用户问题与产品假设 V0.1.docx"
    prd_paragraphs = docx_paragraphs(prd_path)
    hypothesis_paragraphs = docx_paragraphs(hypothesis_path)

    data_dictionary = table_to_records(dictionary["数据字典"], header_row=3, max_col=10)
    metrics = table_to_records(dictionary["指标口径"], header_row=3, max_col=6)
    enums = table_to_records(dictionary["枚举值"], header_row=3, max_col=4)

    app_data = {
        "meta": {
            "product": "商策AI MerchLab",
            "version": "V0.1",
            "period": "2026-06-01 至 2026-06-30",
            "sourceFolder": str(SOURCE),
        },
        "prd": {
            "goals": [
                "让商家在5分钟内完成首次数据输入并获得至少一条有效经营诊断。",
                "让商家在经营总览中快速识别利润、推广、退款或库存的首要问题。",
                "让商家能够比较多个候选策略，而不是被动接受单一AI建议。",
                "将被采纳的策略转化为可衡量、可停止、可复盘的运营实验。",
                "形成兼容CSV、平台报表和ERP接口的统一页面与数据结构。",
            ],
            "mvpMust": [
                "演示店铺",
                "引导式快速录入",
                "CSV上传",
                "字段映射",
                "数据完整度提示",
                "SKU贡献利润计算",
                "高销量低利润识别",
                "推广费用异常识别",
                "退款异常识别",
                "库存积压识别",
                "AI诊断及数据证据",
                "诊断报告导出",
            ],
            "notInMvp": [
                "直接修改平台价格、广告、订单或库存",
                "平台级随机分流和实时严格A/B流量控制",
                "全网竞品爬取、文案生成、主图生成或自动投放",
                "复杂企业组织权限、支付计费和多层审批",
                "正式ERP商业授权；MVP先预留连接器接口",
            ],
            "navigation": ["经营总览", "SKU利润与风险", "AI诊断", "策略机会池", "实验中心", "数据中心"],
            "paragraphs": prd_paragraphs[:130],
        },
        "users": {
            "target": [
                "经营拼多多、抖音或淘宝店铺的中小商家、分销商及店铺运营人员",
                "店铺拥有5-100个SKU，团队规模1-5人，没有专职数据分析人员",
                "主要依赖Excel和人工经验进行经营判断",
                "商品价格受到平台竞争、品牌限价或经销协议约束",
            ],
            "problemStatement": "当前中小电商商家拥有大量经营数据，但数据分散、成本结构复杂、利润口径不统一。商策AI通过多入口数据采集、统一经营模型、AI异常诊断和增长实验管理，降低中小商家的数据整理和经营决策成本。",
            "painPoints": docx_table(hypothesis_path, 0),
            "inputModes": docx_table(hypothesis_path, 1),
            "progressiveData": docx_table(hypothesis_path, 2),
            "hypotheses": docx_table(hypothesis_path, 4),
            "principles": hypothesis_paragraphs[-10:],
        },
        "dashboard": {
            "kpis": total,
            "skuSummary": sku_summary,
            "dailyTrends": daily_trends,
            "skuMaster": sku_master,
            "refundCategories": refund_categories,
        },
        "diagnostics": {
            "issues": issues,
            "diagnoses": diagnoses,
        },
        "dataStandard": {
            "dictionary": data_dictionary,
            "metrics": metrics,
            "enums": enums,
            "templates": [
                read_csv_template("01_SKU经营汇总模板.csv"),
                read_csv_template("02_SKU成本模板.csv"),
                read_csv_template("03_退款评价模板.csv"),
            ],
        },
        "technical": parse_technical_spec(SOURCE / "TECHNICAL_SPEC.md"),
        "notebook": notebook_summary(SOURCE / "engine_walkthrough (1).ipynb"),
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        "window.MERCHLAB_DATA = " + json.dumps(app_data, ensure_ascii=False, indent=2) + ";\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
