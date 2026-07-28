from __future__ import annotations

import csv
import html
from io import StringIO

from sqlalchemy.orm import Session

from app import models


class ReportService:
    def build_html(self, db: Session, shop: models.Shop) -> str:
        latest = db.query(models.AnalysisRun).filter_by(shop_id=shop.id, tenant_id=shop.tenant_id, status="succeeded").order_by(models.AnalysisRun.created_at.desc()).first()
        summary = latest.summary if latest else {}
        skus = db.query(models.SkuAnalysisResult).filter_by(shop_id=shop.id, tenant_id=shop.tenant_id).order_by(models.SkuAnalysisResult.contribution_profit.desc()).all()
        diagnoses = db.query(models.Diagnosis).filter_by(shop_id=shop.id, tenant_id=shop.tenant_id).all()
        strategies = db.query(models.StrategyCandidate).filter_by(shop_id=shop.id, tenant_id=shop.tenant_id).order_by(models.StrategyCandidate.priority_score.desc()).all()
        kpis = summary.get("kpis", {})
        sku_rows = "".join(f"<tr><td>{self._e(s.sku_code)}</td><td>{self._e(s.sku_name)}</td><td>{s.contribution_profit:.2f}</td><td>{self._e(s.risk_type)}</td></tr>" for s in skus)
        diagnosis_rows = "".join(f"<tr><td>{self._e(d.title)}</td><td>{self._e(d.sku_code)}</td><td>{self._e(d.severity)}</td><td>{self._e('; '.join(d.recommended_actions))}</td></tr>" for d in diagnoses)
        strategy_rows = "".join(f"<tr><td>{self._e(s.strategy_name)}</td><td>{self._e(s.sku_code)}</td><td>{s.priority_score:.1f}</td><td>{self._e(s.recommended_action)}</td></tr>" for s in strategies)
        shop_name = self._e(shop.name)
        return f"""
<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<title>{shop_name} 经营分析报告</title>
<style>body{{font-family:-apple-system,BlinkMacSystemFont,'PingFang SC',sans-serif;margin:32px;color:#16211d}}table{{width:100%;border-collapse:collapse;margin:16px 0 28px}}td,th{{border:1px solid #d7e0dc;padding:8px;text-align:left}}th{{background:#f4f7f5}}</style>
<h1>{shop_name} 经营分析报告</h1>
<p>{'演示数据' if shop.is_demo else '上传数据'}｜分析周期：{summary.get('period', {}).get('start', '')} 至 {summary.get('period', {}).get('end', '')}</p>
<h2>经营概况</h2>
<ul>
<li>净销售收入：{kpis.get('net_sales_revenue', 0)}</li>
<li>贡献利润：{kpis.get('contribution_profit', 0)}</li>
<li>贡献利润率：{kpis.get('contribution_margin', 0)}</li>
<li>亏损SKU数量：{kpis.get('loss_sku_count', 0)}</li>
</ul>
<h2>SKU利润排名</h2><table><tr><th>SKU</th><th>商品</th><th>贡献利润</th><th>风险类型</th></tr>{sku_rows}</table>
<h2>诊断问题</h2><table><tr><th>标题</th><th>SKU</th><th>严重程度</th><th>建议动作</th></tr>{diagnosis_rows}</table>
<h2>策略候选</h2><table><tr><th>策略</th><th>SKU</th><th>优先级</th><th>动作</th></tr>{strategy_rows}</table>
</html>
"""

    def build_strategy_csv(self, db: Session, shop_id: str, tenant_id: str) -> str:
        strategies = db.query(models.StrategyCandidate).filter_by(shop_id=shop_id, tenant_id=tenant_id).order_by(models.StrategyCandidate.priority_score.desc()).all()
        output = StringIO()
        writer = csv.writer(output)
        writer.writerow(["sku_code", "strategy_name", "priority_score", "is_disabled", "disabled_reason", "recommended_action"])
        for item in strategies:
            writer.writerow([item.sku_code, item.strategy_name, item.priority_score, item.is_disabled, item.disabled_reason or "", item.recommended_action])
        return output.getvalue()

    @staticmethod
    def _e(value) -> str:
        return html.escape(str(value), quote=True)
