"""
Renewal Risk Intelligence — Dashboard Generator.

Reads output/renewal_risk_report.csv and produces a self-contained,
interactive HTML dashboard at output/dashboard/index.html, then opens
it in the default browser.

Usage:
    python app.py
"""
from __future__ import annotations

import csv
import json
import sys
import time
import threading
import webbrowser
from collections import Counter, defaultdict
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CSV_PATH = BASE_DIR / "output" / "renewal_risk_report.csv"
DASHBOARD_DIR = BASE_DIR / "output" / "dashboard"


def load_rows(csv_path: Path) -> list[dict]:
    if not csv_path.exists():
        print(f"[!] CSV not found at {csv_path}\n    Run `python main.py` first to generate the report.")
        sys.exit(1)
    with open(csv_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["arr"] = float(r.get("arr") or 0)
        r["risk_score"] = float(r.get("risk_score") or 0)
        r["days_to_renewal"] = int(r.get("days_to_renewal") or 0)
        r["flags_list"] = [x.strip() for x in (r.get("flags") or "").split(";") if x.strip()]
    return rows


def build_stats(rows: list[dict]) -> dict:
    tiers = ["High", "Medium", "Low"]
    tier_counts = Counter(r["risk_tier"] for r in rows)
    arr_by_tier = defaultdict(float)
    for r in rows:
        arr_by_tier[r["risk_tier"]] += r["arr"]

    industry_arr = defaultdict(float)
    industry_high = defaultdict(int)
    for r in rows:
        industry_arr[r["industry"]] += r["arr"]
        if r["risk_tier"] == "High":
            industry_high[r["industry"]] += 1

    csm_load = Counter(r["csm_name"] for r in rows)
    plan_counts = Counter(r["plan_tier"] for r in rows)

    flag_counter: Counter[str] = Counter()
    for r in rows:
        for f in r["flags_list"]:
            # collapse "Competitor mentioned: X, Y" into base flag
            base = f.split(":")[0].strip()
            flag_counter[base] += 1

    # ARR bucket by days-to-renewal
    buckets = [("0-30", 0, 30), ("31-60", 31, 60), ("61-90", 61, 90), ("90+", 91, 10_000)]
    renewal_buckets = {label: 0.0 for label, _, _ in buckets}
    for r in rows:
        for label, lo, hi in buckets:
            if lo <= r["days_to_renewal"] <= hi:
                renewal_buckets[label] += r["arr"]
                break

    return {
        "totals": {
            "accounts": len(rows),
            "total_arr": sum(r["arr"] for r in rows),
            "arr_at_risk": sum(r["arr"] for r in rows if r["risk_tier"] in ("High", "Medium")),
            "high_count": tier_counts.get("High", 0),
            "medium_count": tier_counts.get("Medium", 0),
            "low_count": tier_counts.get("Low", 0),
        },
        "tier_counts": {t: tier_counts.get(t, 0) for t in tiers},
        "arr_by_tier": {t: arr_by_tier.get(t, 0.0) for t in tiers},
        "industry_arr": dict(sorted(industry_arr.items(), key=lambda x: -x[1])),
        "industry_high": dict(industry_high),
        "csm_load": dict(csm_load.most_common()),
        "plan_counts": dict(plan_counts),
        "flag_counts": dict(flag_counter.most_common(10)),
        "renewal_buckets": renewal_buckets,
    }


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Renewal Risk Dashboard</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
<style>
  * { box-sizing: border-box; }
  :root {
    --bg: #f7f8fa;
    --panel: #ffffff;
    --border: #e5e7eb;
    --border-strong: #d1d5db;
    --text: #111827;
    --muted: #6b7280;
    --subtle: #f3f4f6;
    --hover: #f9fafb;
    --accent: #2563eb;
    --high: #dc2626;
    --med: #d97706;
    --low: #059669;
    --high-bg: #fef2f2;
    --med-bg: #fffbeb;
    --low-bg: #ecfdf5;
    --grid: rgba(0,0,0,0.06);
  }
  html.dark {
    --bg: #0d1117;
    --panel: #161b22;
    --border: #21262d;
    --border-strong: #30363d;
    --text: #e6edf3;
    --muted: #8b949e;
    --subtle: #1c2128;
    --hover: #1c2128;
    --accent: #58a6ff;
    --high: #f85149;
    --med: #d29922;
    --low: #3fb950;
    --high-bg: rgba(248,81,73,0.1);
    --med-bg: rgba(210,153,34,0.1);
    --low-bg: rgba(63,185,80,0.1);
    --grid: rgba(255,255,255,0.06);
  }
  html, body {
    margin: 0; padding: 0;
    background: var(--bg); color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
    font-size: 14px;
    -webkit-font-smoothing: antialiased;
  }
  .wrap { max-width: 1360px; margin: 0 auto; padding: 24px; }
  header {
    display: flex; align-items: center; justify-content: space-between;
    padding-bottom: 20px; margin-bottom: 20px;
    border-bottom: 1px solid var(--border);
  }
  h1 { font-size: 18px; font-weight: 600; margin: 0; }
  .subtitle { color: var(--muted); font-size: 13px; margin-top: 2px; }
  .btn {
    background: var(--panel); color: var(--text);
    border: 1px solid var(--border); border-radius: 6px;
    padding: 6px 12px; font-size: 13px; cursor: pointer;
    display: inline-flex; align-items: center; gap: 6px;
    transition: background .1s, border-color .1s;
  }
  .btn:hover { background: var(--hover); border-color: var(--border-strong); }
  .toolbar { display: flex; align-items: center; gap: 8px; }
  .kpi-grid { display: grid; grid-template-columns: repeat(5, 1fr); gap: 12px; margin-bottom: 16px; }
  @media (max-width: 900px) { .kpi-grid { grid-template-columns: repeat(2, 1fr); } }
  .card {
    background: var(--panel); border: 1px solid var(--border);
    border-radius: 8px; padding: 16px;
  }
  .kpi-label { font-size: 12px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.03em; font-weight: 500; }
  .kpi-value { font-size: 24px; font-weight: 600; margin-top: 6px; font-variant-numeric: tabular-nums; }
  .kpi-value.high { color: var(--high); }
  .kpi-value.med { color: var(--med); }
  .charts-3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-bottom: 16px; }
  .charts-2 { display: grid; grid-template-columns: repeat(2, 1fr); gap: 12px; margin-bottom: 16px; }
  @media (max-width: 900px) { .charts-3, .charts-2 { grid-template-columns: 1fr; } }
  .card h3 { margin: 0 0 12px 0; font-size: 14px; font-weight: 600; }
  .card-head { display:flex; align-items:center; justify-content:space-between; margin-bottom:12px; }
  .card-head h3 { margin: 0; }
  .muted { color: var(--muted); font-size: 12px; }
  .chart-box { position: relative; height: 240px; }
  .chart-box.tall { height: 280px; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th {
    text-align: left; font-weight: 500; color: var(--muted);
    padding: 10px 12px; border-bottom: 1px solid var(--border);
    text-transform: uppercase; font-size: 11px; letter-spacing: 0.03em;
    background: var(--panel); position: sticky; top: 0;
  }
  td { padding: 10px 12px; border-bottom: 1px solid var(--border); vertical-align: middle; }
  tbody tr:hover { background: var(--hover); }
  .right { text-align: right; font-variant-numeric: tabular-nums; }
  .badge {
    display: inline-block; padding: 2px 8px; border-radius: 4px;
    font-size: 11px; font-weight: 500;
  }
  .badge.high { color: var(--high); background: var(--high-bg); }
  .badge.med { color: var(--med); background: var(--med-bg); }
  .badge.low { color: var(--low); background: var(--low-bg); }
  .bar-track { height: 4px; background: var(--subtle); border-radius: 2px; overflow: hidden; width: 80px; }
  .bar-fill { height: 100%; border-radius: 2px; }
  input, select {
    background: var(--panel); color: var(--text);
    border: 1px solid var(--border); border-radius: 6px;
    padding: 6px 10px; font-size: 13px; font-family: inherit;
    outline: none;
  }
  input:focus, select:focus { border-color: var(--accent); }
  input { width: 260px; }
  .table-scroll { max-height: 640px; overflow: auto; }
  .table-scroll::-webkit-scrollbar { width: 8px; height: 8px; }
  .table-scroll::-webkit-scrollbar-thumb { background: var(--border-strong); border-radius: 4px; }
  details { margin-top: 8px; }
  summary {
    cursor: pointer; color: var(--muted); font-size: 12px;
    padding: 4px 0; list-style: none; user-select: none;
  }
  summary::-webkit-details-marker { display: none; }
  summary::before { content: "▸ "; display: inline-block; transition: transform .15s; }
  details[open] summary::before { transform: rotate(90deg); }
  .detail-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; padding: 10px 0; }
  @media (max-width: 700px) { .detail-grid { grid-template-columns: 1fr; } }
  .detail-label { font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.03em; margin-bottom: 4px; }
  .flags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
  .flag {
    font-size: 11px; padding: 2px 8px; border-radius: 4px;
    background: var(--subtle); color: var(--muted);
    border: 1px solid var(--border);
  }
  footer { text-align: center; color: var(--muted); font-size: 12px; margin-top: 24px; padding-top: 16px; border-top: 1px solid var(--border); }
  .status-dot { width: 6px; height: 6px; border-radius: 50%; background: var(--low); display: inline-block; }
  .filters { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>Renewal Risk Dashboard</h1>
      <div class="subtitle">Accounts entering the renewal window, ranked by composite risk score.</div>
    </div>
    <div class="toolbar">
      <span class="muted"><span class="status-dot"></span> Generated __GEN_TIME__</span>
      <button class="btn" id="theme-toggle" title="Toggle theme">
        <span id="theme-icon">🌙</span><span id="theme-label">Dark</span>
      </button>
      <button class="btn" onclick="window.print()">Export</button>
    </div>
  </header>

  <div class="kpi-grid">
    <div class="card"><div class="kpi-label">Accounts</div><div class="kpi-value" id="kpi-accounts">–</div></div>
    <div class="card"><div class="kpi-label">Total ARR</div><div class="kpi-value" id="kpi-arr">–</div></div>
    <div class="card"><div class="kpi-label">ARR at Risk</div><div class="kpi-value high" id="kpi-arr-risk">–</div></div>
    <div class="card"><div class="kpi-label">High Risk</div><div class="kpi-value high" id="kpi-high">–</div></div>
    <div class="card"><div class="kpi-label">Medium Risk</div><div class="kpi-value med" id="kpi-med">–</div></div>
  </div>

  <div class="charts-3">
    <div class="card">
      <div class="card-head"><h3>Risk Tier Distribution</h3><span class="muted">accounts</span></div>
      <div class="chart-box"><canvas id="chart-tier"></canvas></div>
    </div>
    <div class="card">
      <div class="card-head"><h3>ARR by Tier</h3><span class="muted">USD</span></div>
      <div class="chart-box"><canvas id="chart-arr-tier"></canvas></div>
    </div>
    <div class="card">
      <div class="card-head"><h3>ARR by Renewal Window</h3><span class="muted">days out</span></div>
      <div class="chart-box"><canvas id="chart-renewal"></canvas></div>
    </div>
  </div>

  <div class="charts-2">
    <div class="card">
      <h3>ARR by Industry</h3>
      <div class="chart-box tall"><canvas id="chart-industry"></canvas></div>
    </div>
    <div class="card">
      <h3>Top Risk Signals</h3>
      <div class="chart-box tall"><canvas id="chart-flags"></canvas></div>
    </div>
  </div>

  <div class="card">
    <div class="card-head">
      <h3>At-Risk Accounts</h3>
      <div class="filters">
        <input id="search" placeholder="Search account, CSM, industry…" />
        <select id="filter-tier">
          <option value="">All tiers</option>
          <option>High</option><option>Medium</option><option>Low</option>
        </select>
      </div>
    </div>
    <div class="table-scroll">
      <table>
        <thead>
          <tr>
            <th>Account</th><th>Tier</th><th>Score</th>
            <th class="right">ARR</th><th class="right">Renews in</th>
            <th>CSM</th><th>Industry</th>
          </tr>
        </thead>
        <tbody id="rows"></tbody>
      </table>
    </div>
  </div>

  <footer>Renewal Risk Intelligence Engine · rendered from renewal_risk_report.csv</footer>
</div>

<script>
const DATA = __DATA_JSON__;
const STATS = __STATS_JSON__;
const money = n => "$" + (n>=1e6 ? (n/1e6).toFixed(2)+"M" : n>=1e3 ? (n/1e3).toFixed(1)+"k" : Math.round(n));
const fullMoney = n => "$" + Math.round(n).toLocaleString();

// Theme
const root = document.documentElement;
const saved = localStorage.getItem('theme') || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
function applyTheme(t){
  root.classList.toggle('dark', t==='dark');
  document.getElementById('theme-icon').textContent = t==='dark' ? '☀️' : '🌙';
  document.getElementById('theme-label').textContent = t==='dark' ? 'Light' : 'Dark';
  localStorage.setItem('theme', t);
  updateChartTheme();
}
document.getElementById('theme-toggle').onclick = () => applyTheme(root.classList.contains('dark') ? 'light' : 'dark');

// KPIs
document.getElementById('kpi-accounts').textContent = STATS.totals.accounts;
document.getElementById('kpi-arr').textContent = money(STATS.totals.total_arr);
document.getElementById('kpi-arr-risk').textContent = money(STATS.totals.arr_at_risk);
document.getElementById('kpi-high').textContent = STATS.totals.high_count;
document.getElementById('kpi-med').textContent = STATS.totals.medium_count;

const TIER_COLORS = { High:'#dc2626', Medium:'#d97706', Low:'#059669' };
const charts = [];

function themeVars(){
  const s = getComputedStyle(root);
  return {
    text: s.getPropertyValue('--text').trim(),
    muted: s.getPropertyValue('--muted').trim(),
    grid: s.getPropertyValue('--grid').trim(),
    panel: s.getPropertyValue('--panel').trim(),
    accent: s.getPropertyValue('--accent').trim(),
  };
}
function updateChartTheme(){
  const t = themeVars();
  Chart.defaults.color = t.muted;
  Chart.defaults.borderColor = t.grid;
  charts.forEach(c => {
    if (c.config.type === 'doughnut') {
      c.data.datasets[0].borderColor = t.panel;
    }
    if (c.options.scales) {
      Object.values(c.options.scales).forEach(sc => {
        if (sc.grid) sc.grid.color = t.grid;
        if (sc.ticks) sc.ticks.color = t.muted;
      });
    }
    c.update();
  });
}

Chart.defaults.font.family = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif";
Chart.defaults.font.size = 12;

function mkChart(id, cfg){ const c = new Chart(document.getElementById(id), cfg); charts.push(c); return c; }

mkChart('chart-tier', {
  type: 'doughnut',
  data: {
    labels: Object.keys(STATS.tier_counts),
    datasets: [{
      data: Object.values(STATS.tier_counts),
      backgroundColor: Object.keys(STATS.tier_counts).map(t=>TIER_COLORS[t]),
      borderWidth: 2
    }]
  },
  options: { plugins:{legend:{position:'bottom'}}, cutout:'62%', maintainAspectRatio:false }
});

const barOpts = () => ({
  maintainAspectRatio:false,
  plugins:{ legend:{display:false}, tooltip:{callbacks:{label:c=>fullMoney(c.parsed.y ?? c.parsed.x)}} },
  scales:{ y:{ticks:{callback:money}, grid:{}}, x:{grid:{display:false}} }
});

mkChart('chart-arr-tier', {
  type:'bar',
  data:{ labels:Object.keys(STATS.arr_by_tier), datasets:[{
    data:Object.values(STATS.arr_by_tier),
    backgroundColor:Object.keys(STATS.arr_by_tier).map(t=>TIER_COLORS[t]),
    borderRadius:4, barThickness:36
  }] },
  options: barOpts()
});

mkChart('chart-renewal', {
  type:'bar',
  data:{ labels:Object.keys(STATS.renewal_buckets), datasets:[{
    data:Object.values(STATS.renewal_buckets),
    backgroundColor:['#dc2626','#d97706','#2563eb','#059669'],
    borderRadius:4, barThickness:36
  }] },
  options: barOpts()
});

mkChart('chart-industry', {
  type:'bar',
  data:{ labels:Object.keys(STATS.industry_arr), datasets:[{
    data:Object.values(STATS.industry_arr),
    backgroundColor:'#2563eb', borderRadius:3
  }] },
  options:{
    indexAxis:'y', maintainAspectRatio:false,
    plugins:{legend:{display:false}, tooltip:{callbacks:{label:c=>fullMoney(c.parsed.x)}}},
    scales:{ x:{ticks:{callback:money}, grid:{}}, y:{grid:{display:false}} }
  }
});

mkChart('chart-flags', {
  type:'bar',
  data:{ labels:Object.keys(STATS.flag_counts), datasets:[{
    data:Object.values(STATS.flag_counts),
    backgroundColor:'#dc2626', borderRadius:3
  }] },
  options:{
    indexAxis:'y', maintainAspectRatio:false,
    plugins:{legend:{display:false}},
    scales:{ x:{grid:{}, ticks:{precision:0}}, y:{grid:{display:false}} }
  }
});

// Table
const tbody = document.getElementById('rows');
const searchEl = document.getElementById('search');
const filterEl = document.getElementById('filter-tier');
const tierRank = { High:0, Medium:1, Low:2 };
const sorted = [...DATA].sort((a,b)=> (tierRank[a.risk_tier]-tierRank[b.risk_tier]) || (b.risk_score-a.risk_score));

function badge(t){ const cls = t==='High'?'high':t==='Medium'?'med':'low'; return `<span class="badge ${cls}">${t}</span>`; }
function render(){
  const q = searchEl.value.toLowerCase().trim();
  const tier = filterEl.value;
  const filtered = sorted.filter(r => (!tier || r.risk_tier===tier) &&
    (!q || (r.account_name+r.csm_name+r.industry).toLowerCase().includes(q)));
  tbody.innerHTML = filtered.map((r,i)=> `
    <tr>
      <td>
        <div style="font-weight:500">${r.account_name}</div>
        <div class="muted" style="font-size:11px">${r.account_id} · ${r.plan_tier}</div>
        <details>
          <summary>Details</summary>
          <div class="detail-grid">
            <div><div class="detail-label">Why</div>${r.explanation || '—'}</div>
            <div><div class="detail-label">Recommended Action</div>${r.recommended_action || '—'}</div>
          </div>
          <div class="flags">${(r.flags_list||[]).map(f=>`<span class="flag">${f}</span>`).join('')}</div>
        </details>
      </td>
      <td>${badge(r.risk_tier)}</td>
      <td>
        <div style="display:flex;align-items:center;gap:8px">
          <span style="font-variant-numeric:tabular-nums;min-width:28px">${r.risk_score.toFixed(1)}</span>
          <div class="bar-track"><div class="bar-fill" style="width:${Math.min(100,r.risk_score)}%;background:${TIER_COLORS[r.risk_tier]}"></div></div>
        </div>
      </td>
      <td class="right">${money(r.arr)}</td>
      <td class="right">${r.days_to_renewal}d</td>
      <td>${r.csm_name}</td>
      <td class="muted">${r.industry}</td>
    </tr>
  `).join('');
}
searchEl.addEventListener('input', render);
filterEl.addEventListener('change', render);
render();
applyTheme(saved);
</script>
</body>
</html>
"""


def render_html(rows: list[dict], stats: dict) -> str:
    payload = [
        {
            "account_id": r["account_id"],
            "account_name": r["account_name"],
            "arr": r["arr"],
            "plan_tier": r["plan_tier"],
            "industry": r["industry"],
            "csm_name": r["csm_name"],
            "days_to_renewal": r["days_to_renewal"],
            "risk_score": r["risk_score"],
            "risk_tier": r["risk_tier"],
            "flags_list": r["flags_list"],
            "explanation": r.get("explanation", ""),
            "recommended_action": r.get("recommended_action", ""),
        }
        for r in rows
    ]
    return (HTML_TEMPLATE
            .replace("__DATA_JSON__", json.dumps(payload))
            .replace("__STATS_JSON__", json.dumps(stats))
            .replace("__GEN_TIME__", time.strftime("%Y-%m-%d %H:%M")))


def serve_and_open(directory: Path, port: int = 8765) -> None:
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(directory), **kw)
        def log_message(self, *a, **kw): pass

    def _run(server): server.serve_forever()

    for p in range(port, port + 20):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", p), Handler)
            break
        except OSError:
            continue
    else:
        print(f"[i] Could not bind an HTTP port. Open manually: {directory / 'index.html'}")
        return

    url = f"http://127.0.0.1:{server.server_address[1]}/index.html"
    threading.Thread(target=_run, args=(server,), daemon=True).start()
    print(f"[✓] Dashboard served at {url}")
    try:
        webbrowser.open(url)
    except Exception:
        pass
    print("    Press Ctrl+C to stop the server.")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        print("\n[i] Shutting down.")


def main() -> None:
    print("[•] Loading report:", CSV_PATH)
    rows = load_rows(CSV_PATH)
    stats = build_stats(rows)
    DASHBOARD_DIR.mkdir(parents=True, exist_ok=True)
    html_path = DASHBOARD_DIR / "index.html"
    html_path.write_text(render_html(rows, stats), encoding="utf-8")
    (DASHBOARD_DIR / "data.json").write_text(
        json.dumps({"rows": rows, "stats": stats}, default=str, indent=2), encoding="utf-8"
    )
    print(f"[✓] Dashboard generated: {html_path}")
    serve_and_open(DASHBOARD_DIR)


if __name__ == "__main__":

    main()
