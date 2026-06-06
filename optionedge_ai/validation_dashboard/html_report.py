from __future__ import annotations

import html
from pathlib import Path
from typing import Any, Dict, List

from .metrics import ValidationMetrics


class DashboardHtmlRenderer:
    """Renders a self-contained HTML validation report without external assets."""

    def render_to_file(self, metrics: ValidationMetrics, output_path: str | Path) -> Path:
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.render(metrics), encoding="utf-8")
        return path

    def render(self, metrics: ValidationMetrics) -> str:
        summary = metrics.summary
        risk = metrics.risk
        return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>OptionEdge_AI Validation Dashboard</title>
  <style>{self._css()}</style>
</head>
<body>
  <header><h1>OptionEdge_AI Paper/Shadow Validation Dashboard</h1><p>Generated at {html.escape(metrics.generated_at)} | Source: {html.escape(metrics.source)}</p></header>
  <main>
    <section class="grid cards">
      {self._card('Trade Records', summary['total_trade_records'])}
      {self._card('Closed Trades', summary['closed_trades'])}
      {self._card('Win Rate', str(summary['win_rate_pct']) + '%')}
      {self._card('Net P&L', summary['net_pnl'])}
      {self._card('Profit Factor', summary['profit_factor'])}
      {self._card('Max Drawdown', risk['max_drawdown'])}
      {self._card('Expectancy/Trade', summary['expectancy_per_trade'])}
      {self._card('Avg RR', summary['avg_rr'])}
    </section>
    <section><h2>Validation Recommendations</h2><ul class="recommendations">{''.join(f'<li>{html.escape(str(x))}</li>' for x in metrics.recommendations)}</ul></section>
    <section class="grid two"><div>{self._table('Strategy Performance', metrics.by_strategy)}</div><div>{self._table('Regime Performance', metrics.by_regime)}</div></section>
    <section class="grid two"><div>{self._table('Time Segment Performance', metrics.by_time_segment)}</div><div>{self._table('Chart Direction Performance', metrics.by_chart_direction)}</div></section>
    <section class="grid two"><div>{self._table('Final Score Buckets', metrics.score_buckets)}</div><div>{self._table('Risk/Reward Buckets', metrics.rr_buckets)}</div></section>
    <section class="grid two"><div>{self._dict_block('Risk Summary', metrics.risk)}</div><div>{self._dict_block('Alerts Summary', metrics.alerts)}</div></section>
    <section><h2>Warnings</h2><ul class="warnings">{''.join(f'<li>{html.escape(str(x))}</li>' for x in metrics.validation_warnings) or '<li>No loader warnings.</li>'}</ul></section>
  </main>
</body>
</html>"""

    def _card(self, title: str, value: Any) -> str:
        return f"<article class='card'><span>{html.escape(title)}</span><strong>{html.escape(str(value))}</strong></article>"

    def _table(self, title: str, rows: List[Dict[str, Any]]) -> str:
        if not rows:
            return f"<h2>{html.escape(title)}</h2><p class='muted'>No data available.</p>"
        columns = list(rows[0].keys())
        head = ''.join(f"<th>{html.escape(str(c))}</th>" for c in columns)
        body = ''.join("<tr>" + ''.join(f"<td>{html.escape(str(r.get(c, '')))}</td>" for c in columns) + "</tr>" for r in rows[:30])
        return f"<h2>{html.escape(title)}</h2><div class='table-wrap'><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"

    def _dict_block(self, title: str, data: Dict[str, Any]) -> str:
        return self._table(title, [{"metric": k, "value": v} for k, v in data.items()])

    def _css(self) -> str:
        return """
:root { --bg:#0b1020; --panel:#121a2f; --panel2:#17213a; --text:#e8edf8; --muted:#aab6d3; --accent:#7dd3fc; }
* { box-sizing:border-box; } body { margin:0; font-family:Inter, Segoe UI, Arial, sans-serif; background:linear-gradient(135deg,#08111f,#111827); color:var(--text); }
header { padding:28px 34px; background:rgba(0,0,0,.25); border-bottom:1px solid rgba(255,255,255,.08); } h1 { margin:0 0 8px; font-size:28px; } p { color:var(--muted); }
main { padding:26px; max-width:1400px; margin:auto; } .grid { display:grid; gap:16px; } .cards { grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); } .two { grid-template-columns: repeat(auto-fit, minmax(420px, 1fr)); margin-top:20px; }
.card, section > div, section { background:rgba(18,26,47,.88); border:1px solid rgba(255,255,255,.08); border-radius:18px; padding:18px; box-shadow:0 18px 50px rgba(0,0,0,.22); }
.card span { display:block; color:var(--muted); font-size:13px; } .card strong { display:block; margin-top:10px; font-size:28px; color:var(--accent); } h2 { margin:0 0 14px; font-size:19px; }
.table-wrap { overflow:auto; max-height:520px; } table { width:100%; border-collapse:collapse; font-size:13px; } th,td { padding:10px 9px; border-bottom:1px solid rgba(255,255,255,.08); text-align:left; white-space:nowrap; } th { position:sticky; top:0; background:var(--panel2); color:#dce9ff; }
ul { margin:0; padding-left:20px; } li { margin:7px 0; color:var(--muted); } .recommendations li { color:#fef3c7; } .warnings li { color:#fecaca; } .muted { color:var(--muted); }
@media(max-width: 720px) { main { padding:12px; } .two { grid-template-columns:1fr; } }
"""
