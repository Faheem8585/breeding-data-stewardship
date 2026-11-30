"""Render a self-contained HTML data-quality and performance dashboard (no JS libraries)."""
from __future__ import annotations

import html
from pathlib import Path

import pandas as pd

CSS = """
:root{color-scheme:light;--bg:#f7f7f5;--surface:#ffffff;--text:#191919;--text-2:#666666;--rule:#e4e4e0;
--track:#efefef;--s1:#257de0;--neg:#ec4647;--crit:#dc3c3d;--warn:#fbb315;--good:#0aac23;--accent:#1757ac}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){color-scheme:dark;--bg:#111111;--surface:#191919;
--text:#efefef;--text-2:#9c9c9c;--rule:#2e2e2e;--track:#383838;--s1:#338ced;--neg:#eb6263;--accent:#84b9f3}}
:root[data-theme="dark"]{color-scheme:dark;--bg:#111111;--surface:#191919;--text:#efefef;--text-2:#9c9c9c;
--rule:#2e2e2e;--track:#383838;--s1:#338ced;--neg:#eb6263;--accent:#84b9f3}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);
font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:1080px;margin:0 auto;padding:32px 16px 64px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:18px;margin:0 0 4px}.sub{color:var(--text-2);margin:0 0 16px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:24px 0}
.kpi,.card{background:var(--surface);border:1px solid var(--rule);border-radius:10px;padding:16px}
.kpi .v{font-size:28px;font-weight:650;font-variant-numeric:tabular-nums}.kpi .l{color:var(--text-2);font-size:13px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,480px),1fr));gap:16px;margin-bottom:16px}
.card{margin-bottom:16px}.grid .card{margin-bottom:0}
.row{display:grid;grid-template-columns:minmax(90px,38%) 1fr 64px;align-items:center;gap:10px;padding:3px 0;
border-radius:4px}.row:hover{background:var(--track)}
.row .lab{font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.row .val{font-size:13px;text-align:right;font-variant-numeric:tabular-nums;color:var(--text)}
.track{position:relative;height:14px}.bar{position:absolute;top:0;height:14px}
.bar.pos{left:0;border-radius:0 4px 4px 0}.zero{position:absolute;top:-3px;bottom:-3px;width:1px;background:var(--text-2)}
.legend{display:flex;flex-wrap:wrap;gap:14px;font-size:13px;color:var(--text-2);margin:8px 0 12px}
.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:-1px}
table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--rule);
vertical-align:top}th{color:var(--text-2);font-weight:600}td.n{text-align:right;font-variant-numeric:tabular-nums}
.tbl{overflow-x:auto}td:first-child,.tag{white-space:nowrap}.tag{display:inline-block;font-size:12px;padding:1px 7px;border-radius:999px;border:1px solid var(--rule)}
.tag.critical::before{content:"\\25B2 ";color:var(--crit)}.tag.warning::before{content:"\\25CF ";color:var(--warn)}
details summary{cursor:pointer;color:var(--accent);font-size:13px;margin-top:8px}
#tip{position:fixed;pointer-events:none;background:var(--text);color:var(--surface);font-size:12px;padding:6px 8px;
border-radius:6px;max-width:280px;opacity:0;transition:opacity .1s;z-index:10}
footer{color:var(--text-2);font-size:12px;margin-top:24px}
"""

JS = """
const tip=document.getElementById('tip');
document.querySelectorAll('[data-tip]').forEach(el=>{
 el.addEventListener('mousemove',e=>{tip.textContent=el.dataset.tip;tip.style.opacity=1;
  const x=Math.min(e.clientX+12,innerWidth-tip.offsetWidth-8);tip.style.left=x+'px';tip.style.top=(e.clientY+14)+'px';});
 el.addEventListener('mouseleave',()=>tip.style.opacity=0);});
"""

SEV_COLOR = {"critical": "var(--crit)", "warning": "var(--warn)"}


def esc(x) -> str:
    return html.escape("" if pd.isna(x) else str(x))


def bar_rows(items, max_value=None, fmt="{:,.0f}") -> str:
    """items: (label, value, color, tooltip). Bars start at zero."""
    max_value = max_value or max((v for _, v, _, _ in items), default=1) or 1
    out = []
    for label, value, color, tip in items:
        w = 100 * value / max_value
        out.append(f'<div class="row" data-tip="{esc(tip)}"><span class="lab">{esc(label)}</span>'
                   f'<span class="track"><span class="bar pos" style="width:{w:.1f}%;background:{color}"></span></span>'
                   f'<span class="val">{fmt.format(value)}</span></div>')
    return "\n".join(out)


def diverging_rows(items, span=20.0) -> str:
    """items: (label, pct_of_checks, tooltip). Bars grow left/right of 100 %."""
    out = []
    for label, pct, tip in items:
        d = max(-span, min(span, pct - 100))
        w = 50 * abs(d) / span
        left = 50 if d >= 0 else 50 - w
        color = "var(--s1)" if d >= 0 else "var(--neg)"
        radius = "0 4px 4px 0" if d >= 0 else "4px 0 0 4px"
        out.append(f'<div class="row" data-tip="{esc(tip)}"><span class="lab">{esc(label)}</span>'
                   f'<span class="track"><span class="zero" style="left:50%"></span>'
                   f'<span class="bar" style="left:{left:.1f}%;width:{w:.1f}%;background:{color};border-radius:{radius}">'
                   f'</span></span><span class="val">{pct:.1f}%</span></div>')
    return "\n".join(out)


def table(df: pd.DataFrame, numeric: set[str] = frozenset(), tags: set[str] = frozenset()) -> str:
    head = "".join(f"<th>{esc(c)}</th>" for c in df.columns)
    body = []
    for _, r in df.iterrows():
        cells = []
        for c in df.columns:
            v = r[c]
            if c in tags:
                cells.append(f'<td><span class="tag {esc(v)}">{esc(v)}</span></td>')
            elif c in numeric:
                cells.append(f'<td class="n">{esc(v)}</td>')
            else:
                cells.append(f"<td>{esc(v)}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    return f'<div class="tbl"><table><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def build_report(results: dict, path: Path) -> None:
    s, issues, card = results["silver_observations"], results["dq_issues"], results["dq_scorecard"]
    perf, by_src, summ = results["gold_entry_performance"], results["gold_dq_by_source"], results["summary"]
    gm = summ["germplasm_match"]
    auto = sum(v for k, v in gm.items() if k in ("exact", "synonym", "normalised"))
    review = issues[issues.rule_id.isin(["DQ-R01", "DQ-R02", "DQ-R04"])].drop_duplicates(["rule_id", "detail"])

    kpis = [
        (f"{summ['bronze_rows']:,}", "raw records from 3 source systems"),
        (f"{summ['silver_observations']:,}", "standardised observations"),
        (f"{summ['usable_pct']}%", "usable for analysis"),
        (f"{summ['quarantined']}", "observations quarantined"),
        (f"{100 * auto / sum(gm.values()):.1f}%", "germplasm names resolved without review"),
        (f"{len(review)}", "items in steward review queue"),
    ]
    kpi_html = "".join(f'<div class="kpi"><div class="v">{v}</div><div class="l">{esc(l)}</div></div>' for v, l in kpis)

    c = card[card.records_failed > 0].sort_values("records_failed", ascending=False)
    rule_rows = bar_rows([(f"{r.rule_id} · {r.dimension}", r.records_failed, SEV_COLOR[r.severity],
                           f"{r.rule_id} ({r.severity}): {r.description}. Owner: {r.owner}. "
                           f"Pass rate {r.pass_rate}%") for r in c.itertuples()])

    src_rows = bar_rows([(f"{r.source_system} · {r.location_code}", r.usable_pct, "var(--s1)",
                          f"{r.observations} observations, {r.quarantined} quarantined, "
                          f"{r.duplicates_removed} duplicates removed")
                         for r in by_src.itertuples()], max_value=100, fmt="{:.1f}%")

    qs = by_src.groupby("source_system")[["observations", "quarantined"]].sum().sort_values("quarantined", ascending=False)
    src_q_rows = bar_rows([(k, r.quarantined, "var(--s1)", f"{r.quarantined} of {r.observations} observations "
                            f"({100 * r.quarantined / r.observations:.1f}%)") for k, r in qs.iterrows()])

    order = ["exact", "synonym", "normalised", "fuzzy", "unresolved"]
    gm_rows = bar_rows([(k, gm.get(k, 0), "var(--s1)", {
        "exact": "Name identical to the accepted name in the master",
        "synonym": "Matched a documented synonym",
        "normalised": "Matched after normalising case, spaces, underscores and prefixes",
        "fuzzy": "One-character typo, auto-matched but sent to the curator for confirmation",
        "unresolved": "No safe match: quarantined until registered or corrected"}[k]) for k in order])

    sb = perf[(perf.crop == "sugar_beet")].sort_values("wsy_pct_of_checks", ascending=False)
    sb_rows = diverging_rows([(r.accepted_name + (" (check)" if r.entry_type == "check" else ""), r.wsy_pct_of_checks,
                               f"White sugar yield {r.white_sugar_yield_t_ha} t/ha · root yield "
                               f"{r.root_yield_pct_of_checks}% of checks · sugar {r.sugar_content_pct}% · "
                               f"Cercospora {r.cercospora_score} · {r.n_locations} locations, {r.n_plots:.0f} plots")
                              for r in sb.itertuples()])
    zm = perf[perf.crop == "maize"].sort_values("grain_yield_pct_of_checks", ascending=False)
    zm_rows = diverging_rows([(r.accepted_name + (" (check)" if r.entry_type == "check" else ""),
                               r.grain_yield_pct_of_checks,
                               f"Grain yield {r.grain_yield_t_ha} t/ha · moisture {r.grain_moisture_pct}% · "
                               f"{r.n_locations} locations, {r.n_plots:.0f} plots") for r in zm.itertuples()])

    review_tbl = table(review[["rule_id", "severity", "source_system", "record_key", "detail", "owner"]]
                       .rename(columns={"record_key": "first record"}), tags={"severity"})
    quarantine = (issues[issues.severity == "critical"].drop_duplicates("obs_id")
                  [["rule_id", "severity", "source_system", "record_key", "detail", "action"]])
    q_tbl = table(quarantine, tags={"severity"})
    card_tbl = table(card[["rule_id", "dimension", "severity", "description", "owner", "records_failed", "pass_rate"]],
                     numeric={"records_failed", "pass_rate"}, tags={"severity"})
    sb_tbl = table(sb[["accepted_name", "entry_type", "n_locations", "white_sugar_yield_t_ha", "wsy_pct_of_checks",
                       "root_yield_pct_of_checks", "sugar_content_pct", "cercospora_score"]],
                   numeric={"n_locations", "white_sugar_yield_t_ha", "wsy_pct_of_checks",
                            "root_yield_pct_of_checks", "sugar_content_pct", "cercospora_score"})
    zm_tbl = table(zm[["accepted_name", "entry_type", "n_locations", "grain_yield_t_ha",
                       "grain_yield_pct_of_checks", "grain_moisture_pct"]],
                   numeric={"n_locations", "grain_yield_t_ha", "grain_yield_pct_of_checks", "grain_moisture_pct"})

    doc = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Breeding Data Quality</title>
<style>{CSS}</style></head><body><main>
<h1>Breeding trial data: quality &amp; performance</h1>
<p class="sub">Season 2025 · sugar beet and maize · synthetic data · built by the breeding-data-stewardship pipeline</p>
<div class="kpis">{kpi_html}</div>

<div class="grid">
<section class="card"><h2>Findings by data-quality rule</h2>
<p class="sub">Observations failing each rule. Critical findings are quarantined; warnings pass with a review task.</p>
<div class="legend"><span><span class="sw" style="background:var(--crit)"></span>▲ Critical: quarantined</span>
<span><span class="sw" style="background:var(--warn)"></span>● Warning: review</span></div>
{rule_rows}
<details><summary>Rule catalogue (all 12 rules)</summary>{card_tbl}</details></section>

<section class="card"><h2>Usable observations by source and site</h2>
<p class="sub">Share that reaches the gold layer: not quarantined and not a duplicate.</p>
{src_rows}</section>
</div>

<div class="grid">
<section class="card"><h2>How germplasm names were resolved</h2>
<p class="sub">Observations by match method against the germplasm master.</p>
{gm_rows}</section>
<section class="card"><h2>Biggest problems by source</h2>
<p class="sub">Observations quarantined per source system.</p>
{src_q_rows}</section>
</div>

<section class="card"><h2>What the steward has to do</h2>
<p class="sub">One line per distinct name or location problem, with the accountable role.</p>
{review_tbl}</section>

<section class="card"><h2>Sugar beet: white sugar yield relative to checks</h2>
<p class="sub">Mean of % of check mean per location, across 4 locations. Centre line = 100 % (check level), axis ±20 %.</p>
<div class="legend"><span><span class="sw" style="background:var(--s1)"></span>Above checks</span>
<span><span class="sw" style="background:var(--neg)"></span>Below checks</span></div>
{sb_rows}<details><summary>Table view</summary>{sb_tbl}</details></section>

<section class="card"><h2>Maize: grain yield relative to checks</h2>
<p class="sub">Mean of % of check mean per location, across 3 locations. Read together with grain moisture (table): later
maturity often buys yield.</p>
<div class="legend"><span><span class="sw" style="background:var(--s1)"></span>Above checks</span>
<span><span class="sw" style="background:var(--neg)"></span>Below checks</span></div>
{zm_rows}<details><summary>Table view</summary>{zm_tbl}</details></section>

<section class="card"><h2>Quarantine log</h2><p class="sub">Observations held back from analysis, with the agreed
resolution path.</p><details><summary>Show {len(quarantine)} observations</summary>{q_tbl}</details></section>
<footer>All data is synthetic and generated for demonstration. Germplasm codes, sites and values are fictitious.</footer>
</main><div id="tip" role="tooltip"></div><script>{JS}</script></body></html>"""
    path.write_text(doc, encoding="utf-8")
