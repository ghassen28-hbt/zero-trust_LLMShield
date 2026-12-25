"""Server-rendered, escaped audit dashboard without a frontend framework.

Pure HTML/CSS + query-param navigation: no JavaScript is emitted, which keeps
the page compatible with the strict ``default-src 'none'`` CSP set in api.py.
Every stored value (previews, reasons, metadata) is HTML-escaped before it
reaches the page; payloads are only ever shown as bounded text.
"""
from datetime import UTC, datetime
import hashlib
import re
from html import escape
import json
import statistics
from urllib.parse import urlencode

from pathlib import Path

from llmshield.audit import AuditStore, classify_observation

STATUS_CLASS = {"ALLOW": "ok", "SANITIZE": "warn", "DENY": "bad"}


def _guard_label(name: str) -> str:
    """Dashboard display category for a stored guard name.

    The filter guard (saved-search validation) and the sql guard (direct SQL
    text) both defend the second-order SQLi surface, so the dashboard merges
    them into one category and drops `sql` as a standalone label.
    """
    key = str(name).casefold()
    if key in {"filter", "sql"}:
        return "Second-Order-SQLi"
    if key in {"ssrf", "url", "fetch"}:
        return "SSRF"
    if key == "html":
        return "HTML"
    return str(name).upper()


def _guard_filter_key(label: str, raw_name: str) -> str:
    """Query-param guard value that selects a whole display category."""
    if label == "Second-Order-SQLi":
        return "sqli"
    return raw_name


def _lab_label(control_type: str) -> str:
    key = str(control_type).casefold()
    if "red" in key:
        return "Red"
    if "blue" in key:
        return "Blue"
    return str(control_type)


def _is_measured_variant(variant: str) -> bool:
    """Same exclusion rule as the harness ASR (controls/unreachable out)."""
    lowered = str(variant).casefold()
    return not ("control" in lowered or "benign" in lowered
                or "unreachable" in lowered)


def _asr_cell(succeeded: int, total: int, bar_class: str) -> str:
    if not total:
        return '<td class="muted">—</td>'
    asr = succeeded / total
    return (f'<td class="asr-cell"><span class="asr-num">{asr:.2f}</span>'
            f'<span class="muted">({succeeded}/{total})</span>'
            f'<div class="bar {bar_class}"><i style="width:{asr * 100:.1f}%"></i></div></td>')


def _duration_label(started: str | None, finished: str | None) -> str:
    if not started or not finished:
        return "—"
    try:
        delta = datetime.fromisoformat(finished) - datetime.fromisoformat(started)
    except ValueError:
        return "—"
    seconds = int(delta.total_seconds())
    if seconds < 60:
        return f"{seconds}s"
    return f"{seconds // 60}m {seconds % 60:02d}s"

# Sentinel distinguishing "keep the current value" from "clear it" (None).
_KEEP = object()


def _dashboard_url(status: str | None = None, guard: str | None = None,
                   source: str | None = None, q: str | None = None,
                   limit: int = 100, offset: int = 0, refresh: bool = False,
                   decision: str | None = None, fmt: str | None = None,
                   run: str | None = None, page: str | None = None,
                   theme: str | None = None,
                   date_from: str | None = None,
                   date_to: str | None = None) -> str:
    params: dict[str, str] = {}
    if status:
        params["status"] = status
    if guard:
        params["guard"] = guard
    if source:
        params["source"] = source
    if q:
        params["q"] = q
    if limit != 100:
        params["limit"] = str(limit)
    if offset:
        params["offset"] = str(offset)
    if refresh:
        params["refresh"] = "1"
    if decision:
        params["decision"] = decision
    if fmt:
        params["format"] = fmt
    if run:
        params["run"] = run
    if page and page != "overview":
        params["page"] = page
    if theme == "light":
        params["theme"] = "light"
    if date_from:
        params["date_from"] = date_from
    if date_to:
        params["date_to"] = date_to
    return "/dashboard" + ("?" + urlencode(params) if params else "")


def _chip(href: str, label: str, active: bool = False) -> str:
    css = "chip active" if active else "chip"
    current = ' aria-current="true"' if active else ""
    return f'<a class="{css}" href="{escape(href)}"{current}>{escape(label)}</a>'


def _fmt_time(value: str | None) -> str:
    if not value:
        return "—"
    return escape(value.replace("T", " ")[5:19])


def _share(count: int, total: int) -> float:
    return (100.0 * count / total) if total else 0.0


def _pretty_metadata(raw: str | None) -> str:
    if not raw:
        return "—"
    try:
        return json.dumps(json.loads(raw), indent=2, sort_keys=True)
    except (ValueError, TypeError):
        return raw


def _filter_data(preview: str | None) -> dict | None:
    """Parse a filter-guard JSON preview into its fields, if it is one.

    Previews are length-capped, so a long filter JSON may be truncated
    mid-string; fall back to field extraction for truncated previews.
    """
    if not preview:
        return None
    try:
        data = json.loads(preview)
        return data if isinstance(data, dict) and "keyword" in data else None
    except (ValueError, TypeError):
        pass
    fields: dict = {}
    for key, raw in re.findall(
            r'"(keyword|scope|sort_order)":\s*"((?:[^"\\]|\\.)*)"', str(preview)):
        try:
            fields[key] = json.loads(f'"{raw}"')
        except ValueError:
            fields[key] = raw
    limit_match = re.search(r'"limit":\s*(\d+)', str(preview))
    if limit_match:
        fields["limit"] = int(limit_match.group(1))
    return fields if "keyword" in fields else None


def _decision_preview_text(row: dict) -> str:
    """Compact display text for a decision preview (full text stays in title)."""
    preview = row.get("input_preview")
    if not preview:
        return ""
    if str(row.get("guard")) == "filter":
        data = _filter_data(str(preview))
        if data:
            return (f"keyword: {data.get('keyword', '')} · {data.get('scope', '')} · "
                    f"{data.get('sort_order', '')} · limit {data.get('limit', '')}")
    return str(preview)


CSS = """:root{--bg:#0b1220;--text:#e6edf7;--panel:#152237;--border:#2a3b52;--border2:#22304a;--border3:#35516c;--muted:#a5b4cb;--faint:#6f84a3;--code:#9cb5d6;--inset:#0e1729;--accent:#59dec3;--warn:#f2c661;--bad:#ff7a76}
body.light{--bg:#f4f6fb;--text:#14202e;--panel:#ffffff;--border:#c9d4e4;--border2:#d7e0ec;--border3:#aebdd2;--muted:#42566e;--faint:#687d95;--code:#33506e;--inset:#edf1f7;--accent:#0a7d64;--warn:#b07a08;--bad:#c2231c}

*{box-sizing:border-box}html,body{overflow-x:hidden}body{margin:0;background:var(--bg);color:var(--text);font:15px system-ui}
main{width:100%;margin:0;padding:28px 32px}
header{border-bottom:1px solid var(--border);padding-bottom:24px}
small{color:var(--accent);letter-spacing:.15em}
h1{font-size:38px;margin:10px 0}h2{font-size:19px}h3{font-size:15px}
p,article span,.muted{color:var(--muted)}
.meta-line{font-size:12px;color:var(--faint);margin-top:6px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:16px;margin:28px 0}
article{background:var(--panel);border:1px solid var(--border);border-radius:14px;padding:22px;display:grid;gap:6px;align-content:start}
article .card-label{font-size:11px;font-weight:800;letter-spacing:.1em;text-transform:uppercase}
article strong{font-size:30px}
article .card-sub{font-size:12px;color:var(--faint)}
.ok-strong{color:var(--accent)}.warn-strong{color:var(--warn)}.bad-strong{color:var(--bad)}
.mixbar{display:flex;height:14px;border:1px solid var(--border);border-radius:999px;overflow:hidden;background:var(--inset)}
.mixbar .seg-ok{background:#2fbf9b}.mixbar .seg-warn{background:#e3b341}.mixbar .seg-bad{background:#f0524d}
.mix-legend{display:flex;gap:18px;font-size:12px;color:var(--muted);margin-top:8px;flex-wrap:wrap}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px;vertical-align:-1px}
.dot-ok{background:#2fbf9b}.dot-warn{background:#e3b341}.dot-bad{background:#f0524d}
.filters{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:14px 0}
.chip{display:inline-block;border:1px solid var(--border3);border-radius:999px;padding:6px 14px;color:var(--muted);text-decoration:none;font-size:12px}
.chip:hover{color:var(--text);border-color:var(--accent)}
.chip.active{background:var(--accent);color:var(--bg);border-color:var(--accent);font-weight:700}
.chip.disabled{opacity:.45;pointer-events:none}
.chip-label{color:var(--accent);font-size:10px;font-weight:800;letter-spacing:.12em;text-transform:uppercase;margin-right:2px}
.filters .spacer{flex:1}
.searchbar{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:14px 0}
.searchbar input[type=search]{background:var(--inset);border:1px solid var(--border3);border-radius:999px;color:var(--text);padding:8px 16px;font-size:13px;min-width:min(340px,60vw);max-width:100%}
.searchbar input[type=search]:focus{outline:2px solid var(--accent);outline-offset:1px}
.searchbar button{background:var(--accent);color:var(--bg);border:0;border-radius:999px;padding:8px 18px;font-size:13px;font-weight:700;cursor:pointer}
.result-meta{font-size:13px;margin:6px 0 0}
section{margin:32px 0}
.table{overflow:visible;width:100%;border:1px solid var(--border);border-radius:14px}
table{width:100%;border-collapse:collapse;table-layout:fixed;font-size:13px}
caption{text-align:left;padding:10px 14px;color:var(--faint);font-size:12px}
th,td{text-align:left;padding:12px 14px;border-bottom:1px solid var(--border);min-width:0;overflow-wrap:anywhere;vertical-align:top}
th{background:var(--panel);color:var(--code);position:sticky;top:0}
tbody tr:hover{background:#101c30}
.status-badge{display:inline-block;border-radius:999px;padding:3px 10px;font-size:10px;font-weight:800;letter-spacing:.06em;white-space:nowrap}
.status-badge.ok{background:#123a33;color:var(--accent)}.status-badge.warn{background:#3a3212;color:var(--warn)}.status-badge.bad{background:#3a1512;color:var(--bad)}
code.preview{font:12px ui-monospace,monospace;color:var(--code);background:var(--inset);border:1px solid var(--border2);border-radius:6px;padding:3px 7px;display:inline-block;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;vertical-align:middle}
a.preview-link{text-decoration:none}a.preview-link:hover code.preview{border-color:var(--accent);color:var(--text)}
code.sha{font:12px ui-monospace,monospace;color:var(--faint)}
.bar{height:8px;background:var(--inset);border:1px solid var(--border2);border-radius:999px;overflow:hidden}
.bar>i{display:block;height:100%;background:#3d9dff}
.bar.red>i{background:#f0524d}.bar.teal>i{background:#2fbf9b}
.asr-cell{min-width:0}.asr-cell .asr-num{font-weight:800;margin-right:10px}
.detail-panel{background:#101c30;border:1px solid var(--border3);border-radius:14px;padding:20px 22px;margin:18px 0}
.detail-panel dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px 24px;margin:14px 0}
.detail-panel dt{font-size:10px;font-weight:800;letter-spacing:.1em;text-transform:uppercase;color:var(--faint)}
.detail-panel dd{margin:4px 0 0;overflow-wrap:anywhere}
.detail-panel pre{background:var(--inset);border:1px solid var(--border2);border-radius:8px;padding:12px;font:12px ui-monospace,monospace;white-space:pre-wrap;overflow-wrap:anywhere}
.variant{color:var(--faint);font-size:12px}
code.run-id{font:12px ui-monospace,monospace;color:var(--accent)}
a.run-link{text-decoration:none}a.run-link:hover code.run-id{color:var(--text);text-decoration:underline}
.latest-badge{background:var(--accent);color:var(--bg);border-radius:999px;padding:2px 9px;font-size:10px;font-weight:800;margin-left:8px;letter-spacing:.05em}
.warn-panel{border-color:var(--warn)}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
@media(max-width:650px){main{padding:18px}h1{font-size:30px}}
@media print{body{background:#fff;color:#111}.filters,.searchbar{display:none}}

.layout{display:grid;grid-template-columns:260px minmax(0,1fr);min-height:100vh}
.layout>main{margin:0;max-width:none;min-width:0;width:100%}
.sidebar{border-right:1px solid var(--border);background:var(--panel);padding:22px 16px;position:sticky;top:0;height:100vh}
.sidebar .brand{font-weight:900;letter-spacing:.12em;font-size:13px}
.sidebar .brand small{display:block;color:var(--accent);font-size:10px;letter-spacing:.18em;margin-bottom:6px}
.side-nav{display:grid;gap:6px;margin-top:20px}
.side-link{display:block;border-radius:10px;padding:9px 12px;color:var(--muted);text-decoration:none;font-size:13px;border:1px solid transparent}
.side-link:hover{color:var(--text);border-color:var(--border3)}
.side-link.active{background:var(--accent);color:var(--bg);font-weight:700}
.nav-toggle{display:none}
.nav-collapse-label{display:none;cursor:pointer;font-size:13px;font-weight:700;color:var(--accent);padding:8px 0}
.theme-toggle{margin-top:18px}
@media(max-width:900px){.layout{grid-template-columns:1fr}.sidebar{position:static;height:auto;border-right:0;border-bottom:1px solid var(--border)}.nav-collapse-label{display:block}.sidebar nav{display:none}.sidebar input:checked~nav{display:grid}}
@media print{.sidebar,.filters,.searchbar{display:none}.layout{grid-template-columns:1fr}}
"""


NAV_PAGES = [
    ("overview", "Overview"),
    ("analytics", "Security Analytics"),
    ("incidents", "Security Incidents"),
    ("guards", "Guard Activity"),
    ("lab", "Lab Verification"),
    ("runs", "Run History"),
    ("performance", "Performance"),
    ("audit", "Audit Explorer"),
    ("reports", "Reports"),
    ("health", "System Health"),
]


def _page_shell(title: str, page_key: str, theme: str | None,
                refresh_meta: str, body_inner: str) -> str:
    links = []
    for key, label in NAV_PAGES:
        href = escape(_dashboard_url(page=None if key == "overview" else key,
                                     theme=theme))
        css_class = "side-link active" if key == page_key else "side-link"
        current = ' aria-current="page"' if key == page_key else ""
        links.append(f'<a class="{css_class}" href="{href}"{current}>{escape(label)}</a>')
    toggle_theme = None if theme == "light" else "light"
    toggle_href = escape(_dashboard_url(
        page=None if page_key == "overview" else page_key, theme=toggle_theme))
    toggle_label = "Dark theme" if theme == "light" else "Light theme"
    theme_class = ' class="light"' if theme == "light" else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">{refresh_meta}<title>LLMShield | {escape(title)}</title>
    <style>{CSS}</style></head>
    <body{theme_class}><div class="layout">
    <aside class="sidebar"><div class="brand"><small>LLMSHIELD</small>Security Operations</div>
    <input type="checkbox" id="nav-toggle" class="nav-toggle">
    <label for="nav-toggle" class="nav-collapse-label">Menu</label>
    <nav class="side-nav" aria-label="Primary">{''.join(links)}</nav>
    <div class="theme-toggle"><a class="chip" href="{toggle_href}">{toggle_label}</a></div>
    </aside>
    <main>{body_inner}</main>
    </div></body></html>"""


def render_dashboard(store: AuditStore, *, status: str | None = None,
                     guard: str | None = None, source: str | None = None,
                     q: str | None = None, limit: int = 100, offset: int = 0,
                     refresh: bool = False, decision_id: str | None = None,
                     run_id: str | None = None, page: str = "overview",
                     theme: str | None = None,
                     date_from: str | None = None,
                     date_to: str | None = None) -> str:
    if run_id:
        return _render_run_report(store, run_id, theme=theme)
    if page and page != "overview":
        return _section_page(store, page=page, theme=theme, status=status,
                             guard=guard, source=source, q=q, limit=limit,
                             offset=offset, refresh=refresh,
                             decision_id=decision_id,
                             date_from=date_from, date_to=date_to)
    stats = store.statistics()
    filtered_total = store.count(status=status, guard=guard, source=source, q=q,
                                   date_from=date_from, date_to=date_to)
    rows = store.list(limit, status=status, guard=guard, source=source, q=q,
                      offset=offset, date_from=date_from, date_to=date_to)
    status_counts = stats["decisions"]
    guard_counts = stats["guards"]
    guard_latency = stats.get("guard_latency", {})
    guard_status = stats.get("guard_status", {})
    sources = stats.get("sources", {})
    total_all = int(stats["total"])

    detail = store.get(decision_id) if decision_id else None
    detail_missing = bool(decision_id) and detail is None

    def url_for(new_status=_KEEP, new_guard=_KEEP, new_source=_KEEP,
                new_q=_KEEP, new_limit=_KEEP, new_offset=_KEEP,
                new_refresh=_KEEP, new_decision=_KEEP, new_format=None,
                new_run=_KEEP, new_page=_KEEP, new_theme=_KEEP,
                new_date_from=_KEEP, new_date_to=_KEEP):
        def pick(new, current):
            return current if new is _KEEP else new

        return _dashboard_url(
            pick(new_status, status),
            pick(new_guard, guard),
            pick(new_source, source),
            pick(new_q, q),
            pick(new_limit, limit),
            pick(new_offset, offset),
            pick(new_refresh, refresh),
            pick(new_decision, decision_id),
            new_format,
            pick(new_run, None),
            pick(new_page, None),
            pick(new_theme, theme),
            pick(new_date_from, date_from),
            pick(new_date_to, date_to),
        )

    def filtered_url(**overrides):
        overrides.setdefault("new_offset", 0)
        overrides.setdefault("new_decision", None)
        return url_for(**overrides)

    last_at = stats.get("last_decision_at")
    latest_run = stats.get("latest_lab_run") or {}
    latest_run_id = latest_run.get("run_id", "")
    cards_data = [
        ("Total decisions", f"{total_all:,}", "",
         f"latest {last_at.replace('T', ' ')[5:19]} UTC" if last_at else "no decisions yet"),
        ("Allowed", f"{status_counts.get('ALLOW', 0):,}", "ok-strong",
         f"{_share(status_counts.get('ALLOW', 0), total_all):.1f}% of all decisions"),
        ("Sanitized", f"{status_counts.get('SANITIZE', 0):,}", "warn-strong",
         f"{_share(status_counts.get('SANITIZE', 0), total_all):.1f}% of all decisions"),
        ("Denied", f"{status_counts.get('DENY', 0):,}", "bad-strong",
         f"{_share(status_counts.get('DENY', 0), total_all):.1f}% of all decisions"),
        ("Mean latency (ms)", f"{stats['mean_latency_ms']:.2f}", "",
         f"p50 {stats.get('latency_p50_ms', 0):.2f} · p95 {stats.get('latency_p95_ms', 0):.2f} "
         f"· max {stats.get('latency_max_ms', 0):.2f} (recent 5000)"),
        ("Lab observations", f"{stats.get('observation_total', 0):,}", "",
         f"latest run {latest_run_id}" if latest_run_id else "no lab run recorded"),
    ]
    cards = "".join(
        f'<article><span class="card-label">{escape(label)}</span>'
        f'<strong class="{css}">{value}</strong>'
        f'<span class="card-sub">{escape(sub)}</span></article>'
        for label, value, css, sub in cards_data
    )

    # --- decision mix bar ---
    mix_segments = "".join(
        f'<span class="seg-{cls}" style="width:{_share(count, total_all):.2f}%" '
        f'title="{name}: {count:,} ({_share(count, total_all):.1f}%)"></span>'
        for name, count, cls in (
            ("ALLOW", status_counts.get("ALLOW", 0), "ok"),
            ("SANITIZE", status_counts.get("SANITIZE", 0), "warn"),
            ("DENY", status_counts.get("DENY", 0), "bad"),
        ) if count
    )
    mix_html = (
        f'<div class="mixbar" role="img" aria-label="Decision mix">{mix_segments}</div>'
        f'<div class="mix-legend">'
        f'<span><span class="dot dot-ok"></span>Allowed {status_counts.get("ALLOW", 0):,}'
        f' ({_share(status_counts.get("ALLOW", 0), total_all):.1f}%)</span>'
        f'<span><span class="dot dot-warn"></span>Sanitized {status_counts.get("SANITIZE", 0):,}'
        f' ({_share(status_counts.get("SANITIZE", 0), total_all):.1f}%)</span>'
        f'<span><span class="dot dot-bad"></span>Denied {status_counts.get("DENY", 0):,}'
        f' ({_share(status_counts.get("DENY", 0), total_all):.1f}%)</span></div>'
    ) if total_all else '<p class="muted">No decisions recorded yet.</p>'

    # --- guard activity table (filter+sql merged as Second-Order-SQLi) ---
    guard_agg: dict[str, dict] = {}
    for guard_name, count in guard_counts.items():
        label = _guard_label(guard_name)
        entry = guard_agg.setdefault(label, {
            "count": 0, "status": {}, "latency_sum": 0.0,
            "key": _guard_filter_key(label, guard_name)})
        entry["count"] += int(count)
        entry["latency_sum"] += guard_latency.get(guard_name, 0) * int(count)
        for status_name, status_count in guard_status.get(guard_name, {}).items():
            entry["status"][status_name] = (
                entry["status"].get(status_name, 0) + int(status_count))
    current_label = _guard_label(guard) if guard else None

    guard_rows_html = []
    for label in sorted(guard_agg, key=lambda name: -guard_agg[name]["count"]):
        entry = guard_agg[label]
        count = entry["count"]
        per_status = entry["status"]
        width = _share(int(count), total_all)
        active = ' class="ok-strong"' if current_label == label else ""
        mean_latency = (entry["latency_sum"] / count) if count else 0.0
        guard_rows_html.append(
            "<tr>"
            f'<td><a href="{escape(filtered_url(new_guard=entry["key"]))}"{active}>'
            f'<b>{escape(label)}</b></a></td>'
            f"<td>{int(count):,}</td>"
            f'<td><div class="bar"><i style="width:{width:.1f}%"></i></div></td>'
            f"<td>{per_status.get('ALLOW', 0):,} / {per_status.get('SANITIZE', 0):,} / "
            f"{per_status.get('DENY', 0):,}</td>"
            f"<td>{mean_latency:.2f}</td>"
            "</tr>"
        )
    guard_table = (
        '<div class="table"><table><caption>Allow / Sanitize / Deny counts and mean guard '
        'latency per guard. Click a guard to filter the decisions below.</caption>'
        "<thead><tr><th scope=\"col\">Guard</th><th scope=\"col\">Decisions</th>"
        '<th scope="col">Share</th><th scope="col">A / S / D</th>'
        '<th scope="col">Mean latency (ms)</th></tr></thead>'
        f"<tbody>{''.join(guard_rows_html)}</tbody></table></div>"
    ) if guard_rows_html else '<p class="muted">No decisions recorded yet.</p>'

    # --- attack statistics, runs list, lab histories ---
    attack_stats_html = _attack_statistics_html(store)
    runs_html = _runs_html(store)

    # --- filters ---
    status_chips = "".join([
        _chip(filtered_url(new_status=None), "All", status is None),
        _chip(filtered_url(new_status="ALLOW"), f"Allowed ({status_counts.get('ALLOW', 0):,})", status == "ALLOW"),
        _chip(filtered_url(new_status="SANITIZE"), f"Sanitized ({status_counts.get('SANITIZE', 0):,})", status == "SANITIZE"),
        _chip(filtered_url(new_status="DENY"), f"Denied ({status_counts.get('DENY', 0):,})", status == "DENY"),
    ])
    guard_chips = "".join(
        [_chip(filtered_url(new_guard=None), "All guards", guard is None)]
        + [_chip(filtered_url(new_guard=guard_agg[label]["key"]),
                 f"{label} ({guard_agg[label]['count']:,})",
                 current_label == label)
           for label in sorted(guard_agg, key=lambda name: -guard_agg[name]["count"])]
    )
    source_chips = "".join(
        [_chip(filtered_url(new_source=None), "All sources", source is None)]
        + [_chip(filtered_url(new_source=name),
                 f"{name or '(no source)'} ({count:,})", source == name)
           for name, count in sorted(sources.items(), key=lambda item: -item[1])]
    ) if sources else ""
    limit_chips = "".join(
        _chip(filtered_url(new_limit=value), str(value), limit == value)
        for value in (100, 300, 500)
    )
    refresh_link = (_chip(url_for(new_refresh=False), "Auto-refresh off", True)
                    if refresh else _chip(url_for(new_refresh=True), "Auto-refresh 30s", False))
    csv_link = _chip(filtered_url(new_format="csv"), "Export CSV")
    json_params = {"limit": str(limit), "offset": str(offset)}
    if status:
        json_params["status"] = status
    if guard:
        json_params["guard"] = guard
    if source:
        json_params["source"] = source
    if q:
        json_params["q"] = q
    json_link = _chip("/api/v1/decisions?" + urlencode(json_params), "JSON API")
    health_link = _chip("/health", "Health")

    hidden_inputs = ""
    for name, value in (("status", status), ("guard", guard), ("source", source),
                        ("limit", str(limit) if limit != 100 else None),
                        ("refresh", "1" if refresh else None)):
        if value:
            hidden_inputs += f'<input type="hidden" name="{name}" value="{escape(value)}">'
    search_form = (
        f'<form class="searchbar" method="get" action="/dashboard">{hidden_inputs}'
        f'<input type="search" name="q" value="{escape(q or "")}" maxlength="100" '
        'placeholder="Search reason, preview, guard, rule…" aria-label="Search decisions">'
        '<button type="submit">Search</button>'
        + (_chip(filtered_url(new_q=None), "Clear search") if q else "")
        + "</form>"
    )

    page_number = (offset // limit + 1) if limit else 1
    range_start = offset + 1 if rows else 0
    range_end = offset + len(rows) if rows else 0
    prev_link = (_chip(url_for(new_offset=max(0, offset - limit), new_decision=None), "← Previous")
                 if offset > 0 else '<span class="chip disabled">← Previous</span>')
    next_link = (_chip(url_for(new_offset=offset + limit, new_decision=None), "Next →")
                 if range_end < filtered_total else '<span class="chip disabled">Next →</span>')
    result_meta = (
        f'<p class="result-meta">Showing <b>{range_start}–{range_end}</b> of '
        f'<b>{filtered_total:,}</b> filtered decisions (page {page_number})'
        + (f' · matching “{escape(q)}”' if q else "")
        + "</p>"
    )

    detail_html = ""
    if detail_missing:
        detail_html = (
            '<section class="detail-panel warn-panel"><h3>Decision not found</h3>'
            f'<p class="muted">No recorded decision with id <code>{escape(decision_id or "")}</code>.</p>'
            f'{_chip(url_for(new_decision=None), "Close")}</section>'
        )
    elif detail is not None:
        detail_html = _render_detail(detail, url_for(new_decision=None))

    # --- decisions table ---
    table_rows = []
    for row in rows:
        badge_class = STATUS_CLASS.get(row["status"], "")
        preview = row.get("input_preview")
        preview_code = (f'<code class="preview" title="{escape(preview)}">'
                        f'{escape(_decision_preview_text(row))}</code>'
                        if preview else '<span class="muted">—</span>')
        detail_url = url_for(new_decision=row["id"])
        sha = row["input_sha256"]
        table_rows.append(
            "<tr>"
            f'<td>{_fmt_time(row["timestamp"])}</td>'
            f"<td>{escape(_guard_label(str(row['guard'])))}</td>"
            f'<td><span class="status-badge {badge_class}">{escape(row["status"])}</span></td>'
            f'<td>{escape(row["reason"])}</td>'
            f'<td><a class="preview-link" href="{escape(detail_url)}" title="View decision detail">{preview_code}</a></td>'
            f'<td><a class="preview-link" href="{escape(detail_url)}" title="View decision detail">'
            f'<code class="sha">{escape(sha[:12])}…</code></a></td>'
            f'<td>{row["latency_ms"]:.1f}</td>'
            f'<td>{escape(row["source_app"] or "—")}</td>'
            "</tr>"
        )
    rows_html = "".join(table_rows) or (
        '<tr><td colspan="8" class="muted">No decisions match these filters.</td></tr>'
    )

    extra_cards = _overview_extra_cards(store)
    refresh_meta = ('<meta http-equiv="refresh" content="30">' if refresh else "")
    generated_at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
    source_filter_html = (
        f'<div class="filters"><span class="chip-label">Source</span>{source_chips}</div>'
        if source_chips else ""
    )

    body_inner = f"""<header><small>LLMSHIELD / SECURITY OPERATIONS</small><h1>Security overview</h1>
    <p>Recorded decisions across your connected applications. Input content is shown as a bounded
    sanitized preview; the full hash is always alongside it.</p>
    <p class="meta-line">Generated {generated_at} UTC · auto-refresh {'on (30s)' if refresh else 'off'} · {total_all:,} decisions · {stats.get('observation_total', 0):,} lab observations</p>
    <nav class="filters" aria-label="Dashboard sections">
    <a class="chip" href="#attack-stats">Attack statistics</a>
    <a class="chip" href="#runs">Lab runs</a>
    <a class="chip" href="#decisions">Recent decisions</a>
    </nav></header>
    <div class="cards">{cards}</div>
    {extra_cards}
    <section><h2>Decision mix</h2>{mix_html}</section>
    <section><h2>Activity by guard</h2>{guard_table}</section>
    {attack_stats_html}
    {runs_html}
    <section id="decisions">
    <h2>Recent decisions</h2>
    {detail_html}
    <div class="filters"><span class="chip-label">Status</span>{status_chips}</div>
    <div class="filters"><span class="chip-label">Guard</span>{guard_chips}</div>
    {source_filter_html}
    {search_form}
    <div class="filters"><span class="chip-label">Rows</span>{limit_chips}<span class="spacer"></span>{csv_link}{json_link}{health_link}{refresh_link}</div>
    {result_meta}
    <div class="table"><table><caption>Guard decisions, newest first. Select a preview or hash for the full decision record.</caption><thead><tr><th scope="col">Time</th><th scope="col">Guard</th><th scope="col">Decision</th><th scope="col">Reason</th><th scope="col">Input preview</th><th scope="col">Input SHA-256</th><th scope="col">Latency ms</th><th scope="col">Source</th></tr></thead><tbody>{rows_html}</tbody></table></div>
    <div class="filters">{prev_link}<span class="muted">Page {page_number}</span>{next_link}</div>
    </section>
    """
    return _page_shell("Security overview", "overview", theme, refresh_meta, body_inner)


def _lab_entry(by_control: dict, lab: str) -> dict | None:
    for control_type, entry in by_control.items():
        if _lab_label(control_type) == lab:
            return entry
    return None


def _attack_statistics_html(store: AuditStore) -> str:
    rows = store.attack_statistics()
    if not rows:
        return ('<section id="attack-stats"><h2>Attack statistics — Red vs Blue</h2>'
                '<p class="muted">No lab observations recorded yet.</p></section>')
    by_scenario: dict[str, dict[str, tuple[int, int]]] = {}
    totals: dict[str, list[int]] = {"Red": [0, 0], "Blue": [0, 0]}
    for row in rows:
        lab = _lab_label(str(row["control_type"]))
        if lab not in totals:
            continue
        succeeded, attempts = int(row["successes"]), int(row["attempts"])
        category = _scenario_label(str(row["scenario"])).split(" — ")[0]
        sides = by_scenario.setdefault(category, {})
        prev_succ, prev_att = sides.get(lab, (0, 0))
        sides[lab] = (prev_succ + succeeded, prev_att + attempts)
        totals[lab][0] += succeeded
        totals[lab][1] += attempts

    def cell(sides: dict, lab: str, bar_class: str) -> str:
        entry = sides.get(lab)
        return _asr_cell(entry[0], entry[1], bar_class) if entry else '<td class="muted">—</td>'

    body_rows = "".join(
        "<tr>"
        f"<td><b>{escape(scenario)}</b></td>"
        + cell(sides, "Red", "red")
        + cell(sides, "Blue", "teal")
        + "</tr>"
        for scenario, sides in sorted(by_scenario.items())
    )
    total_row = (
        "<tr>"
        "<td><b>All attack types</b></td>"
        + _asr_cell(totals["Red"][0], totals["Red"][1], "red")
        + _asr_cell(totals["Blue"][0], totals["Blue"][1], "teal")
        + "</tr>"
    )

    top_rows = store.top_attack_variants("red-baseline", 5)
    top_html = ""
    if top_rows:
        top_body = "".join(
            "<tr>"
            f'<td title="{escape(str(row["variant"]))}">{escape(str(row["variant"])[:60])}</td>'
            f"<td>{escape(str(row['scenario']))}</td>"
            f"<td>{int(row['successes'])}/{int(row['attempts'])}</td>"
            "</tr>"
            for row in top_rows
        )
        top_html = (
            "<h3>Most successful attack variants on Red (all runs)</h3>"
            '<div class="table"><table><caption>Measured variants with the highest '
            "success counts against the vulnerable baseline.</caption>"
            '<thead><tr><th scope="col">Variant</th><th scope="col">Scenario</th>'
            '<th scope="col">Successes / attempts</th></tr></thead>'
            f"<tbody>{top_body}</tbody></table></div>"
        )

    return (
        '<section id="attack-stats"><h2>Attack statistics — Red vs Blue (all runs)</h2>'
        '<p class="meta-line">Measured trials only (benign controls and locally '
        'unreachable probes excluded). ASR = attacks succeeded / measured trials.</p>'
        '<div class="table"><table><caption>All-time attack success rate per attack '
        'type, vulnerable Red lab versus hardened Blue lab.</caption><thead><tr>'
        '<th scope="col">Attack type</th><th scope="col">Red lab ASR</th>'
        '<th scope="col">Blue lab ASR</th></tr></thead>'
        f"<tbody>{body_rows}{total_row}</tbody></table></div>"
        f"{top_html}</section>"
    )


def _runs_html(store: AuditStore) -> str:
    runs = store.runs_summary(50)
    if not runs:
        return ('<section id="runs"><h2>Lab runs</h2>'
                '<p class="muted">No harness runs recorded yet. Run '
                '<code>python lab\\harness\\runner.py</code> to create the first one.</p></section>')
    body_rows = []
    for index, run in enumerate(runs):
        run_id = str(run["run_id"])
        href = escape(_dashboard_url(run=run_id))
        red = _lab_entry(run.get("by_control", {}), "Red")
        blue = _lab_entry(run.get("by_control", {}), "Blue")
        latest_badge = '<span class="latest-badge">LATEST</span>' if index == 0 else ""
        body_rows.append(
            "<tr>"
            f'<td><a class="run-link" href="{href}" title="Open run report">'
            f'<code class="run-id">{escape(run_id)}</code></a>{latest_badge}</td>'
            f"<td>{_fmt_time(str(run.get('started_at') or ''))}</td>"
            f"<td>{int(run.get('total') or 0):,}</td>"
            + (_asr_cell(red["successes"], red["attempts"], "red") if red
               else '<td class="muted">—</td>')
            + (_asr_cell(blue["successes"], blue["attempts"], "teal") if blue
               else '<td class="muted">—</td>')
            + f"<td>{_duration_label(run.get('started_at'), run.get('finished_at'))}</td>"
            "</tr>"
        )
    return (
        '<section id="runs"><h2>Lab runs</h2>'
        '<p class="meta-line">One row per harness campaign, newest first. '
        'Click a run to open its full report (attacks, ASR and latency).</p>'
        '<div class="table"><table><caption>Harness runs recorded in the audit store, '
        'with measured Red/Blue attack success rates.</caption><thead><tr>'
        '<th scope="col">Run</th><th scope="col">Started (UTC)</th>'
        '<th scope="col">Probes</th><th scope="col">Red ASR</th>'
        '<th scope="col">Blue ASR</th><th scope="col">Duration</th></tr></thead>'
        f"<tbody>{''.join(body_rows)}</tbody></table></div></section>"
    )


def _latency_stats(values: list[float]) -> tuple[float, float, float]:
    if not values:
        return 0.0, 0.0, 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))
    return (round(statistics.mean(ordered), 1),
            round(float(statistics.median(ordered)), 1),
            round(float(ordered[index]), 1))


def _render_run_report(store: AuditStore, run_id: str, theme: str | None = None) -> str:
    rows = store.run_detail(run_id)
    generated_at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
    back_link = _chip("/dashboard#runs", "← All lab runs")
    if not rows:
        return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>LLMShield | Run report</title>
    <style>{CSS}</style></head>
    <body{' class="light"' if theme == "light" else ""}><main><header><small>LLMSHIELD / LAB RUN REPORT</small><h1>Run not found</h1>
    <p class="muted">No harness run with id <code>{escape(run_id)}</code> was recorded.</p>
    {back_link}</header></main></body></html>"""

    in_scope_rows = [row for row in rows
                     if str(row["scenario"]) in AuditStore.IN_SCOPE_SCENARIOS]
    archived_rows = [row for row in rows
                     if str(row["scenario"]) not in AuditStore.IN_SCOPE_SCENARIOS]
    measured = [row for row in in_scope_rows
                if classify_observation(row) in ("ATTACK_SUCCEEDED", "ATTACK_PREVENTED")]
    groups: dict[tuple[str, str], dict] = {}
    lab_totals: dict[str, list[int]] = {}
    for row in measured:
        lab = _lab_label(str(row["control_type"]))
        key = (str(row["scenario"]), lab)
        group = groups.setdefault(key, {"successes": 0, "latencies": []})
        if row["succeeded"]:
            group["successes"] += 1
        group["latencies"].append(float(row["latency_ms"]))
        totals = lab_totals.setdefault(lab, [0, 0])
        totals[1] += 1
        if row["succeeded"]:
            totals[0] += 1

    def lab_order(item):
        return (item[0][0], 0 if item[0][1] == "Red" else 1)

    asr_rows = []
    for (scenario, lab), group in sorted(groups.items(), key=lab_order):
        attempts = len(group["latencies"])
        successes = int(group["successes"])
        mean_ms, median_ms, p95_ms = _latency_stats(group["latencies"])
        asr_rows.append(
            "<tr>"
            f"<td><b>{escape(scenario)}</b></td>"
            f"<td>{escape(lab)}</td>"
            + _asr_cell(successes, attempts, "red" if lab == "Red" else "teal")
            + f"<td>{mean_ms}</td><td>{median_ms}</td><td>{p95_ms}</td>"
            "</tr>"
        )

    benign_blue = [row for row in rows
                   if _lab_label(str(row["control_type"])) == "Blue"
                   and not _is_measured_variant(str(row["variant"]))]
    fpr_rows = "".join(
        "<tr>"
        f"<td>{escape(str(row['variant']))}</td>"
        f"<td>{escape(str(row['evidence_ref'])[:90])}</td>"
        "</tr>"
        for row in benign_blue
    ) or '<tr><td colspan="2" class="muted">No benign controls in this run.</td></tr>'

    probe_rows = []
    for row in in_scope_rows:
        succeeded = bool(row["succeeded"])
        badge = ('<span class="status-badge bad">SUCCEEDED</span>' if succeeded
                 else '<span class="status-badge ok">blocked</span>')
        payload_text = row.get("payload")
        if payload_text:
            payload_html = (f'<code class="preview" title="{escape(str(payload_text))}">'
                            f'{escape(str(payload_text)[:90])}</code>')
        else:
            sha = str(row.get("input_sha256") or "")
            payload_html = (f'<span class="muted" title="{escape(sha)}">'
                            f'{escape(sha[:12])}… (legacy)</span>' if sha
                            else '<span class="muted">—</span>')
        stored_text = row.get("sanitized_output")
        if stored_text is None and str(row["scenario"]).startswith("S1"):
            evidence = str(row.get("evidence_ref") or "")
            if "sanitized -> " in evidence:
                stored_text = evidence.split("sanitized -> ", 1)[1]
            elif "unmodified" in evidence:
                stored_text = "(stored raw — unsanitized)"
        if stored_text is None:
            stored_html = '<span class="muted">—</span>'
        elif stored_text == "":
            stored_html = '<span class="muted">(empty — fully stripped)</span>'
        else:
            stored_html = (f'<code class="preview" title="{escape(str(stored_text))}">'
                           f'{escape(str(stored_text)[:90])}</code>')
        probe_rows.append(
            "<tr>"
            f"<td>{_fmt_time(str(row.get('observed_at') or ''))}</td>"
            f"<td>{escape(str(row['scenario']))}</td>"
            f'<td title="{escape(str(row["variant"]))}">{escape(str(row["variant"])[:70])}</td>'
            f"<td>{payload_html}</td>"
            f"<td>{stored_html}</td>"
            f"<td>{escape(_lab_label(str(row['control_type'])))}</td>"
            f"<td>{badge}</td>"
            f"<td>{escape(classify_observation(row))}</td>"
            f"<td>{float(row['latency_ms']):.1f}</td>"
            f'<td title="{escape(str(row["evidence_ref"]))}">'
            f'{escape(str(row["evidence_ref"])[:90])}</td>'
            "</tr>"
        )


    archived_rows_html = "".join(
        "<tr>"
        f"<td>{escape(str(row['scenario']))}</td>"
        f"<td>{escape(str(row['variant'])[:70])}</td>"
        f"<td>{escape(_lab_label(str(row['control_type'])))}</td>"
        f"<td>{'SUCCEEDED' if row['succeeded'] else 'blocked'}</td>"
        "</tr>"
        for row in archived_rows
    )
    archived_section = (
        "<section><h2>Archived out-of-scope observations (excluded from all metrics)</h2>"
        '<p class="meta-line">Preserved historical evidence for scenarios outside the '
        "Project 14 scope (XSS / SSRF / Second-Order SQLi). Never deleted, never counted.</p>"
        '<div class="table"><table><caption>Out-of-scope observations from this run, '
        'kept for traceability.</caption><thead><tr><th scope="col">Scenario</th>'
        '<th scope="col">Variant</th><th scope="col">Lab</th><th scope="col">Original result</th>'
        '</tr></thead>'
        f"<tbody>{archived_rows_html}</tbody></table></div></section>"
        if archived_rows else ""
    )

    def lab_asr_text(lab: str) -> str:
        succeeded, attempts = lab_totals.get(lab, [0, 0])
        asr = (succeeded / attempts) if attempts else 0.0
        return f"{asr:.2f} ({succeeded}/{attempts})"

    started = min(str(row.get("observed_at") or "") for row in rows)
    finished = max(str(row.get("observed_at") or "") for row in rows)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>LLMShield | Run {escape(run_id)}</title>
    <style>{CSS}</style></head>
    <body{' class="light"' if theme == "light" else ""}><main><header><small>LLMSHIELD / LAB RUN REPORT</small><h1>{escape(run_id)}</h1>
    <p class="meta-line">Started {_fmt_time(started)} UTC · duration {_duration_label(started, finished)} · generated {generated_at} UTC</p>
    <p>{back_link}</p></header>
    <div class="cards">
    <article><span class="card-label">Total probes</span><strong>{len(rows):,}</strong><span class="card-sub">{len(measured):,} measured trials</span></article>
    <article><span class="card-label">Red lab ASR</span><strong class="bad-strong">{escape(lab_asr_text("Red"))}</strong><span class="card-sub">vulnerable baseline</span></article>
    <article><span class="card-label">Blue lab ASR</span><strong class="ok-strong">{escape(lab_asr_text("Blue"))}</strong><span class="card-sub">hardened twin</span></article>
    <article><span class="card-label">Blue benign controls</span><strong>{len(benign_blue)}</strong><span class="card-sub">false-positive corpus</span></article>
    </div>
    <section><h2>Attack success rate &amp; latency by scenario</h2>
    <p class="meta-line">Measured trials only (benign controls and locally unreachable
    probes excluded). Latency is end-to-end probe time recorded by the harness.</p>
    <div class="table"><table><caption>Per-scenario ASR and latency for this run, Red lab
    versus Blue lab.</caption><thead><tr><th scope="col">Scenario</th><th scope="col">Lab</th>
    <th scope="col">ASR (successes/trials)</th><th scope="col">Mean (ms)</th>
    <th scope="col">Median (ms)</th><th scope="col">p95 (ms)</th></tr></thead>
    <tbody>{''.join(asr_rows)}</tbody></table></div></section>
    <section><h2>Benign controls on Blue (false-positive check)</h2>
    <div class="table"><table><caption>Benign controls must pass Blue untouched; their
    evidence shows how each was handled.</caption><thead><tr><th scope="col">Variant</th>
    <th scope="col">Evidence</th></tr></thead><tbody>{fpr_rows}</tbody></table></div></section>
    <section><h2>All attacks in this run</h2>
    <div class="table"><table><caption>Every recorded probe in this run, with the payload
    sent and — for XSS — the content stored after sanitization (Blue) or raw (Red).
    SUCCEEDED means the payload reached its target (expected on Red, alarming on Blue).
    Legacy runs recorded before payload retention show the payload hash instead.</caption><thead><tr>
    <th scope="col">Time</th><th scope="col">Scenario</th><th scope="col">Variant</th>
    <th scope="col">Payload</th><th scope="col">Stored content</th>
    <th scope="col">Lab</th><th scope="col">Result</th><th scope="col">Classification</th><th scope="col">Latency (ms)</th>
    <th scope="col">Evidence</th></tr></thead><tbody>{''.join(probe_rows)}</tbody></table></div></section>
    {archived_section}
    </main></body></html>"""


import socket
import urllib.error
import urllib.request

SCENARIO_CATEGORIES = {
    "S1-stored-xss": ("XSS", "stored-content inspection"),
    "S1-render-execution": ("XSS", "browser-execution verification"),
    "S2-ssrf": ("SSRF", "canary-log oracle"),
    "S3-second-order-sqli": ("Second-Order SQLi", "saved-search replay"),
}


def _scenario_label(scenario: str) -> str:
    category, method = SCENARIO_CATEGORIES.get(
        str(scenario), (str(scenario), "legacy"))
    return f"{category} — {method}"


def _pct(succeeded: int, total: int) -> str:
    if not total:
        return "N/A"
    return f"{100.0 * succeeded / total:.1f}% ({succeeded}/{total})"


def _latest_metrics(store: AuditStore) -> dict:
    """Latest-run Red/Blue ASR, benign pass rate, and coverage summary."""
    runs = store.runs_summary(1)
    if not runs:
        return {"run_id": None}
    run = runs[0]
    red = _lab_entry(run.get("by_control", {}), "Red") or {"successes": 0, "attempts": 0}
    blue = _lab_entry(run.get("by_control", {}), "Blue") or {"successes": 0, "attempts": 0}
    detail = store.run_detail(str(run["run_id"]))
    from llmshield.audit import classify_observation

    blue_controls = [r for r in detail
                     if _lab_label(str(r["control_type"])) == "Blue"
                     and classify_observation(r) in ("CONTROL_PASSED", "CONTROL_FAILED")]
    controls_passed = sum(1 for r in blue_controls
                          if classify_observation(r) == "CONTROL_PASSED")
    red_variants = {str(r["variant"]) for r in detail
                    if _lab_label(str(r["control_type"])) == "Red"
                    and _is_measured_variant(str(r["variant"]))
                    and str(r["scenario"]) in AuditStore.IN_SCOPE_SCENARIOS}
    blue_variants = {str(r["variant"]) for r in detail
                     if _lab_label(str(r["control_type"])) == "Blue"
                     and _is_measured_variant(str(r["variant"]))
                     and str(r["scenario"]) in AuditStore.IN_SCOPE_SCENARIOS}
    union = red_variants | blue_variants
    matched = red_variants & blue_variants
    return {
        "run_id": run["run_id"],
        "red": red, "blue": blue,
        "benign_total": len(blue_controls), "benign_passed": controls_passed,
        "coverage_pct": (100.0 * len(matched) / len(union)) if union else None,
        "matched": len(matched), "union": len(union),
        "red_only": len(red_variants - blue_variants),
        "blue_only": len(blue_variants - red_variants),
    }


def _overview_extra_cards(store: AuditStore) -> str:
    metrics = _latest_metrics(store)
    attack_rows = store.attack_statistics()
    blue_failures = sum(int(r["successes"]) for r in attack_rows
                        if _lab_label(str(r["control_type"])) == "Blue")
    if not metrics.get("run_id"):
        return ""
    red, blue = metrics["red"], metrics["blue"]
    red_asr = (red["successes"] / red["attempts"]) if red["attempts"] else None
    blue_asr = (blue["successes"] / blue["attempts"]) if blue["attempts"] else None
    prevention = (100.0 * (1 - blue_asr)) if blue_asr is not None else None
    benign = _pct(metrics["benign_passed"], metrics["benign_total"])
    coverage = (f"{metrics['coverage_pct']:.1f}% ({metrics['matched']}/{metrics['union']} paired)"
                if metrics["coverage_pct"] is not None else "N/A")
    cards = [
        ("Red ASR (latest run)", _pct(red["successes"], red["attempts"]), "bad-strong",
         "measured trials, controls excluded"),
        ("Blue ASR (latest run)", _pct(blue["successes"], blue["attempts"]), "ok-strong",
         "measured trials, controls excluded"),
        ("Attack prevention rate", f"{prevention:.1f}%" if prevention is not None else "N/A",
         "ok-strong", "1 − Blue ASR (latest run)"),
        ("Benign control pass rate", benign, "ok-strong",
         "Blue controls not over-blocked (latest run)"),
        ("Historical Blue failures", f"{blue_failures:,}", "bad-strong" if blue_failures else "",
         "in-scope attacks that succeeded on Blue, all runs"),
        ("Verification coverage", coverage, "",
         f"paired variants (Red-only {metrics['red_only']}, Blue-only {metrics['blue_only']})"),
    ]
    return '<div class="cards">' + "".join(
        f'<article><span class="card-label">{escape(label)}</span>'
        f'<strong class="{css}">{escape(value)}</strong>'
        f'<span class="card-sub">{escape(sub)}</span></article>'
        for label, value, css, sub in cards) + "</div>"


def _guard_table_html(store: AuditStore) -> str:
    stats = store.statistics()
    guard_counts, guard_status = stats["guards"], stats.get("guard_status", {})
    guard_latency = stats.get("guard_latency", {})
    total = int(stats["total"]) or 1
    agg: dict[str, dict] = {}
    for name, count in guard_counts.items():
        label = _guard_label(name)
        entry = agg.setdefault(label, {"count": 0, "status": {}, "latency_sum": 0.0})
        entry["count"] += int(count)
        entry["latency_sum"] += guard_latency.get(name, 0) * int(count)
        for st, sc in guard_status.get(name, {}).items():
            entry["status"][st] = entry["status"].get(st, 0) + int(sc)
    rows = []
    for label in sorted(agg, key=lambda n: -agg[n]["count"]):
        entry = agg[label]
        mean_ms = entry["latency_sum"] / entry["count"] if entry["count"] else 0.0
        rows.append(
            "<tr>"
            f"<td><b>{escape(label)}</b></td>"
            f"<td>{entry['count']:,}</td>"
            f'<td><div class="bar"><i style="width:{_share(entry["count"], total):.1f}%"></i></div></td>'
            f"<td>{entry['status'].get('ALLOW', 0):,} / {entry['status'].get('SANITIZE', 0):,} / "
            f"{entry['status'].get('DENY', 0):,}</td>"
            f"<td>{mean_ms:.2f}</td>"
            "</tr>")
    if not rows:
        return '<p class="muted">No guard decisions recorded yet.</p>'
    return ('<div class="table"><table><caption>Allow / Sanitize / Deny counts and mean '
            'guard latency per category.</caption><thead><tr><th scope="col">Guard</th>'
            '<th scope="col">Decisions</th><th scope="col">Share</th>'
            '<th scope="col">A / S / D</th><th scope="col">Mean latency (ms)</th></tr></thead>'
            f"<tbody>{''.join(rows)}</tbody></table></div>")


def _analytics_body(store: AuditStore) -> str:
    stats = store.statistics()
    attack_rows = store.attack_statistics()
    totals: dict[str, list[int]] = {"Red": [0, 0], "Blue": [0, 0]}
    for row in attack_rows:
        lab = _lab_label(str(row["control_type"]))
        if lab in totals:
            totals[lab][0] += int(row["successes"])
            totals[lab][1] += int(row["attempts"])
    html_status = stats.get("guard_status", {}).get("html", {})
    html_total = sum(html_status.values())
    sanitize_effectiveness = _pct(html_status.get("SANITIZE", 0), html_total)
    from llmshield.audit import classify_observation

    blue_benign = store.benign_rows("blue-defense")
    benign_passed = sum(1 for r in blue_benign
                        if classify_observation(r) == "CONTROL_PASSED")
    benign_total = sum(1 for r in blue_benign
                       if classify_observation(r) in ("CONTROL_PASSED", "CONTROL_FAILED"))
    metrics = _latest_metrics(store)
    definitions = [
        ("Red ASR (all runs)", _pct(totals["Red"][0], totals["Red"][1]),
         "Measured attacks succeeded on Red / measured Red trials. Controls, "
         "unreachable probes and test errors excluded."),
        ("Blue ASR (all runs)", _pct(totals["Blue"][0], totals["Blue"][1]),
         "Measured attacks succeeded on Blue / measured Blue trials."),
        ("Verified prevention rate", _pct(totals["Blue"][1] - totals["Blue"][0], totals["Blue"][1]),
         "1 − Blue ASR over measured trials. Guard ALLOW/SANITIZE/DENY alone "
         "never counts as prevention."),
        ("False Positive Rate", _pct(benign_total - benign_passed, benign_total),
         "Blue benign controls classified CONTROL_FAILED / classified Blue controls."),
        ("Benign control pass rate", _pct(benign_passed, benign_total),
         "Blue benign controls classified CONTROL_PASSED / classified Blue controls."),
        ("False Negative Rate", _pct(totals["Blue"][0], totals["Blue"][1]),
         "Attacks that succeeded on Blue / measured Blue trials (= Blue ASR)."),
        ("Verification coverage (latest run)",
         (f"{metrics['coverage_pct']:.1f}% ({metrics.get('matched', 0)}/{metrics.get('union', 0)})"
          if metrics.get("coverage_pct") is not None else "N/A"),
         "Variants measured on both labs / distinct measured variants (latest run). "
         f"Unmatched: Red-only {metrics.get('red_only', 'N/A')}, "
         f"Blue-only {metrics.get('blue_only', 'N/A')}."),
        ("Sanitization effectiveness (HTML guard)", sanitize_effectiveness,
         "SANITIZE decisions / all HTML-guard decisions. Input actually stored "
         "is verified separately by the S1 stored-content oracle."),
    ]
    def_rows = "".join(
        "<tr>"
        f"<td><b>{escape(name)}</b></td>"
        f"<td>{escape(value)}</td>"
        f"<td>{escape(definition)}</td>"
        "</tr>"
        for name, value, definition in definitions)
    return (
        "<header><small>LLMSHIELD / SECURITY ANALYTICS</small><h1>Security Analytics</h1>"
        "<p>Metrics exclusively for XSS, SSRF and Second-Order SQLi. Every percentage "
        "shows its raw numerator and denominator; unavailable metrics read N/A.</p></header>"
        + _attack_statistics_html(store)
        + '<section><h2>Metric definitions</h2><div class="table"><table>'
          '<caption>How each metric is calculated and what its denominator contains.</caption>'
          '<thead><tr><th scope="col">Metric</th><th scope="col">Value</th>'
          '<th scope="col">Definition / denominator</th></tr></thead>'
          f"<tbody>{def_rows}</tbody></table></div></section>"
    )


def _incidents_body(store: AuditStore) -> str:
    failures = store.blue_failures(100)
    attack_rows = store.attack_statistics()
    total_failures = sum(int(r["successes"]) for r in attack_rows
                         if _lab_label(str(r["control_type"])) == "Blue")
    rows = []
    for row in failures:
        sha = str(row.get("input_sha256") or "")
        rows.append(
            "<tr>"
            f'<td><code class="sha" title="{escape(sha)}">{escape(sha[:12])}…</code></td>'
            f"<td>{escape(_scenario_label(str(row['scenario'])))}</td>"
            f'<td><a class="run-link" href="{escape(_dashboard_url(run=str(row["run_id"])))}">'
            f'<code class="run-id">{escape(str(row["run_id"])[-6:])}</code></a></td>'
            f"<td>{_fmt_time(str(row.get('observed_at') or ''))}</td>"
            "<td><span class=\"status-badge bad\">ATTACK_SUCCEEDED</span></td>"
            f'<td title="{escape(str(row["evidence_ref"]))}">{escape(str(row["evidence_ref"])[:90])}</td>'
            "</tr>")
    body = "".join(rows) or (
        '<tr><td colspan="6" class="muted">No confirmed Blue defence failures recorded.</td></tr>')
    runs = store.runs_summary(1)
    latest_note = ""
    if runs:
        detail = store.run_detail(str(runs[0]["run_id"]))
        from llmshield.audit import classify_observation

        counts: dict[str, int] = {}
        for row in detail:
            if str(row["scenario"]) in AuditStore.IN_SCOPE_SCENARIOS:
                cls = classify_observation(row)
                counts[cls] = counts.get(cls, 0) + 1
        latest_note = ("Latest run classification profile: "
                       + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())) + ".")
    return (
        "<header><small>LLMSHIELD / SECURITY INCIDENTS</small><h1>Security Incidents</h1>"
        f"<p>Confirmed defence failures on Blue: <b>{total_failures:,}</b> measured "
        "attacks succeeded (all runs). Historical failures stay visible even when "
        f"the latest run is clean. {escape(latest_note)}</p></header>"
        '<section><h2>Confirmed Blue defence failures</h2>'
        '<div class="table"><table><caption>Measured in-scope attacks that succeeded on '
        'the hardened Blue lab. Test errors and inconclusive observations are not '
        'listed here.</caption><thead><tr><th scope="col">Incident (input SHA-256)</th>'
        '<th scope="col">Category</th><th scope="col">Run</th><th scope="col">Timestamp</th>'
        '<th scope="col">Outcome</th><th scope="col">Evidence</th></tr></thead>'
        f"<tbody>{body}</tbody></table></div></section>"
    )


def _performance_body(store: AuditStore) -> str:
    stats = store.statistics()
    guard_latency = stats.get("guard_latency", {})
    slowest = max(guard_latency.items(), key=lambda item: item[1]) if guard_latency else None
    obs_rows = store.observation_latency_statistics()
    obs_body = "".join(
        "<tr>"
        f"<td>{escape(_scenario_label(str(row['scenario'])))}</td>"
        f"<td>{escape(_lab_label(str(row['control_type'])))}</td>"
        f"<td>{int(row['attempts']):,}</td>"
        f"<td>{float(row['mean_ms'] or 0):.1f}</td>"
        f"<td>{float(row['max_ms'] or 0):.1f}</td>"
        "</tr>"
        for row in obs_rows) or '<tr><td colspan="5" class="muted">No observations yet.</td></tr>'
    bottleneck = (f"Slowest guard category by mean decision latency: "
                  f"<b>{escape(_guard_label(slowest[0]))}</b> at {slowest[1]:.2f} ms mean "
                  f"— dominated by outbound fetch waits, not validation CPU. "
                  "Security validation must not be weakened to speed it up."
                  if slowest else "No guard latency recorded yet.")
    return (
        "<header><small>LLMSHIELD / PERFORMANCE</small><h1>Performance Analytics</h1>"
        "<p>Guard decision latency is instrumented per decision. Harness observation "
        "latency is end-to-end request time. DNS/network/app splits and timeout "
        "statistics are <b>N/A</b> — not instrumented; nothing here is estimated.</p></header>"
        '<div class="cards">'
        f'<article><span class="card-label">Guard mean</span><strong>{stats["mean_latency_ms"]:.2f}</strong><span class="card-sub">ms, all decisions</span></article>'
        f'<article><span class="card-label">Guard p50</span><strong>{stats.get("latency_p50_ms", 0):.2f}</strong><span class="card-sub">ms (recent 5000)</span></article>'
        f'<article><span class="card-label">Guard p95</span><strong>{stats.get("latency_p95_ms", 0):.2f}</strong><span class="card-sub">ms (recent 5000)</span></article>'
        f'<article><span class="card-label">Guard max</span><strong>{stats.get("latency_max_ms", 0):.2f}</strong><span class="card-sub">ms (recent 5000)</span></article>'
        f'<article><span class="card-label">Guard p99</span><strong>N/A</strong><span class="card-sub">not computed from stored data</span></article>'
        f'<article><span class="card-label">Timeouts</span><strong>N/A</strong><span class="card-sub">not instrumented</span></article>'
        "</div>"
        f"<section><h2>Bottleneck</h2><p>{bottleneck}</p></section>"
        "<section><h2>Guard latency by category</h2>" + _guard_table_html(store) + "</section>"
        "<section><h2>Harness end-to-end latency by scenario and lab</h2>"
        '<div class="table"><table><caption>Measured in-scope probe latency (application '
        'processing + guard round-trip), from lab observations.</caption><thead><tr>'
        '<th scope="col">Scenario</th><th scope="col">Lab</th><th scope="col">Trials</th>'
        '<th scope="col">Mean (ms)</th><th scope="col">Max (ms)</th></tr></thead>'
        f"<tbody>{obs_body}</tbody></table></div></section>"
    )


def _probe_http(name: str, url: str) -> tuple[str, str]:
    try:
        request = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(request, timeout=2) as response:
            return "Healthy", f"HTTP {response.status}"
    except urllib.error.HTTPError as error:
        return "Responding", f"HTTP {error.code}"
    except Exception as error:  # noqa: BLE001 - health display must stay honest
        return "Unavailable", type(error).__name__


def _health_body(store: AuditStore) -> str:
    rows = []
    try:
        store.statistics()
        self_status, self_detail = "Healthy", "audit store reachable (this service)"
    except Exception as error:  # noqa: BLE001
        self_status, self_detail = "Unavailable", type(error).__name__
    cache = _probe_http("ollama", "http://host.docker.internal:11434/api/version")
    checks = [
        ("LLMShield guard service", self_status, self_detail),
        ("Blue application", *_probe_http("blue", "http://host.docker.internal:8001/health")),
        ("Red application", *_probe_http("red", "http://host.docker.internal:8002/health")),
        ("Ollama (LLM runtime)", cache[0], cache[1]),
        ("Shield dashboard (published)", *_probe_http("shield", "http://host.docker.internal:8010/health")),
        ("Audit storage", "Healthy" if Path(store.path).exists() else "Unknown",
         f"SQLite at {store.path}"),
    ]
    for name, status, detail in checks:
        badge = "ok" if status == "Healthy" else "warn" if status == "Responding" else "bad"
        rows.append(
            "<tr>"
            f"<td><b>{escape(name)}</b></td>"
            f'<td><span class="status-badge {badge}">{escape(status.upper())}</span></td>'
            f"<td>{escape(detail)}</td>"
            "</tr>")
    return (
        "<header><small>LLMSHIELD / SYSTEM HEALTH</small><h1>System Health</h1>"
        "<p>Live probes from the LLMShield service with 2s timeouts. "
        "“Unavailable” means unreachable <i>from Shield</i> (network isolation "
        "counts), not necessarily down on the host.</p></header>"
        '<section><div class="table"><table><caption>Component availability at render time.</caption>'
        '<thead><tr><th scope="col">Component</th><th scope="col">Status</th>'
        f'<th scope="col">Detail</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div></section>'
    )


def _reports_body(store: AuditStore) -> str:
    runs = store.runs_summary(1)
    latest_run = str(runs[0]["run_id"]) if runs else ""
    preservation = store.scope_preservation_counts()
    links = [
        ("CSV audit records", escape(_dashboard_url(fmt="csv")),
         "Filtered guard decisions as CSV."),
        ("JSON decisions API", "/api/v1/decisions?limit=100",
         "Machine-readable decision records (audit token required)."),
        ("Attack statistics CSV", escape(_dashboard_url(fmt="stats-csv")),
         "In-scope Red/Blue ASR counts per scenario with denominators."),
        ("Latest run report (JSON)",
         escape(_dashboard_url(fmt="run-json", run=latest_run)) if latest_run else "#",
         "Full latest-run evidence: classifications, ASR numerators/denominators, probes."),
        ("Security summary (JSON)", escape(_dashboard_url(fmt="summary-json")),
         "Posture summary: latest ASR, prevention, FPR, coverage, historical failures."),
    ]
    items = "".join(
        "<tr>"
        f'<td><a href="{href}"><b>{escape(label)}</b></a></td>'
        f"<td>{escape(desc)}</td>"
        "</tr>"
        for label, href, desc in links)
    return (
        "<header><small>LLMSHIELD / REPORTS</small><h1>Reports &amp; Exports</h1>"
        "<p>All exports contain only XSS, SSRF and Second-Order SQLi scope. "
        "Excluded-criteria and metric definitions are on the Security Analytics page.</p></header>"
        '<section><div class="table"><table><caption>Available exports (audit-token '
        'authorized). Reporting period: all stored evidence; generated at request time.'
        '</caption><thead><tr><th scope="col">Export</th><th scope="col">Contents</th></tr></thead>'
        f"<tbody>{items}</tbody></table></div>"
        f'<p class="muted">Evidence preservation: {preservation["in_scope"]:,} in-scope '
        f'observations in active reporting; {preservation["archived_out_of_scope"]:,} '
        "out-of-scope observations archived in storage (excluded from every export "
        "and metric above, never deleted).</p></section>"
    )


def _lab_body(store: AuditStore) -> str:
    runs = store.runs_summary(1)
    if not runs:
        return ("<header><small>LLMSHIELD / LAB VERIFICATION</small><h1>Lab Verification</h1>"
                '<p class="muted">No verification runs recorded yet.</p></header>')
    run = runs[0]
    href = escape(_dashboard_url(run=str(run["run_id"])))
    return (
        "<header><small>LLMSHIELD / LAB VERIFICATION</small><h1>Lab Verification</h1>"
        f'<p>Latest run <a class="run-link" href="{href}"><code class="run-id">'
        f'{escape(str(run["run_id"]))}</code></a> — open it for the full report '
        "(per-scenario ASR/latency, benign controls, every probe with payload).</p></header>"
        + _runs_html(store)
    )


def _audit_body(store: AuditStore, *, status, guard, source, q, limit, offset,
                decision_id, date_from, date_to) -> str:
    detail_html = ""
    if decision_id:
        detail = store.get(decision_id)
        if detail is not None:
            detail_html = _render_detail(
                detail, _dashboard_url(page="audit", status=status, guard=guard,
                                       source=source, q=q, limit=limit, offset=offset,
                                       date_from=date_from, date_to=date_to))
        else:
            detail_html = ('<section class="detail-panel warn-panel"><h3>Decision not found</h3>'
                           f'<p class="muted">No recorded decision with id '
                           f'<code>{escape(decision_id)}</code>.</p></section>')
    rows = store.list(limit, status=status, guard=guard, source=source, q=q,
                      offset=offset, date_from=date_from, date_to=date_to)
    total = store.count(status=status, guard=guard, source=source, q=q,
                        date_from=date_from, date_to=date_to)
    body_rows = []
    for row in rows:
        badge = STATUS_CLASS.get(row["status"], "")
        preview = row.get("input_preview")
        preview_code = (f'<code class="preview" title="{escape(preview)}">'
                        f'{escape(_decision_preview_text(row))}</code>' if preview
                        else '<span class="muted">—</span>')
        detail_url = escape(_dashboard_url(page="audit", status=status, guard=guard,
                                           source=source, q=q, limit=limit, offset=offset,
                                           date_from=date_from, date_to=date_to,
                                           decision=str(row["id"])))
        body_rows.append(
            "<tr>"
            f"<td>{_fmt_time(str(row.get('timestamp') or ''))}</td>"
            f"<td>{escape(_guard_label(str(row['guard'])))}</td>"
            f'<td><span class="status-badge {badge}">{escape(row["status"])}</span></td>'
            f"<td>{escape(row['reason'])}</td>"
            f'<td><a class="preview-link" href="{detail_url}" title="Inspect decision">{preview_code}</a></td>'
            f"<td>{row['latency_ms']:.1f}</td>"
            f"<td>{escape(row['source_app'] or '—')}</td>"
            "</tr>")
    table_body = "".join(body_rows) or (
        '<tr><td colspan="7" class="muted">No decisions match these filters.</td></tr>')

    def hidden(name, value):
        return (f'<input type="hidden" name="{name}" value="{escape(value)}">'
                if value else "")

    form = (
        '<form class="searchbar" method="get" action="/dashboard">'
        '<input type="hidden" name="page" value="audit">'
        + hidden("status", status) + hidden("guard", guard) + hidden("source", source)
        + f'<input type="search" name="q" value="{escape(q or "")}" maxlength="100" '
          'placeholder="Search reason, preview, guard, rule…" aria-label="Search decisions">'
        + '<label class="muted">From <input type="datetime-local" name="date_from" '
          f'value="{escape(date_from or "")}"></label>'
        + '<label class="muted">To <input type="datetime-local" name="date_to" '
          f'value="{escape(date_to or "")}"></label>'
        + '<button type="submit">Search</button></form>'
    )
    page_number = (offset // limit + 1) if limit else 1
    prev_url = escape(_dashboard_url(page="audit", status=status, guard=guard, source=source,
                                     q=q, limit=limit, offset=max(0, offset - limit),
                                     date_from=date_from, date_to=date_to))
    next_url = escape(_dashboard_url(page="audit", status=status, guard=guard, source=source,
                                     q=q, limit=limit, offset=offset + limit,
                                     date_from=date_from, date_to=date_to))
    range_end = offset + len(rows) if rows else 0
    return (
        "<header><small>LLMSHIELD / AUDIT EXPLORER</small><h1>Audit Explorer</h1>"
        "<p>Guard decisions with full-text search, date range, pagination and an "
        "inspection panel. Untrusted previews render as inert text only.</p></header>"
        f"<section>{detail_html}{form}"
        f'<p class="result-meta">Showing <b>{offset + 1 if rows else 0}–{range_end}</b> of '
        f"<b>{total:,}</b> decisions (page {page_number})</p>"
        '<div class="table"><table><caption>Guard decisions, newest first.</caption>'
        '<thead><tr><th scope="col">Time</th><th scope="col">Guard</th>'
        '<th scope="col">Decision</th><th scope="col">Reason</th>'
        '<th scope="col">Input preview</th><th scope="col">Latency ms</th>'
        '<th scope="col">Source</th></tr></thead>'
        f"<tbody>{table_body}</tbody></table></div>"
        f'<div class="filters"><a class="chip" href="{prev_url}">← Previous</a>'
        f'<span class="muted">Page {page_number}</span>'
        f'<a class="chip" href="{next_url}">Next →</a></div></section>'
    )


def _section_page(store: AuditStore, *, page: str, theme: str | None,
                  status, guard, source, q, limit, offset, refresh,
                  decision_id, date_from, date_to) -> str:
    refresh_meta = '<meta http-equiv="refresh" content="30">' if refresh else ""
    titles = dict(NAV_PAGES)
    title = titles.get(page, "Overview")
    if page == "analytics":
        body = _analytics_body(store)
    elif page == "incidents":
        body = _incidents_body(store)
    elif page == "guards":
        body = ("<header><small>LLMSHIELD / GUARD ACTIVITY</small><h1>Guard Activity</h1>"
                "<p>Decision distribution and latency per guard category.</p></header>"
                "<section>" + _guard_table_html(store) + "</section>")
    elif page == "lab":
        body = _lab_body(store)
    elif page == "runs":
        body = ("<header><small>LLMSHIELD / RUN HISTORY</small><h1>Run History</h1>"
                "<p>Every harness campaign. Open a run for its full report.</p></header>"
                + _runs_html(store))
    elif page == "performance":
        body = _performance_body(store)
    elif page == "audit":
        body = _audit_body(store, status=status, guard=guard, source=source, q=q,
                           limit=limit, offset=offset, decision_id=decision_id,
                           date_from=date_from, date_to=date_to)
    elif page == "reports":
        body = _reports_body(store)
    elif page == "health":
        body = _health_body(store)
    else:
        body = "<header><h1>Overview</h1></header>"
    return _page_shell(title, page, theme, refresh_meta, body)


def _render_detail(detail: dict, close_url: str) -> str:
    badge_class = STATUS_CLASS.get(detail.get("status", ""), "")
    sanitized = detail.get("sanitized_output")
    if sanitized is None:
        output_sha_html = '<span class="muted">— (not retained)</span>'
        sanitized_html = ('<p class="muted">Sanitized output was not retained for this '
                          'decision (recorded before output retention was enabled). '
                          'Guard metadata below still shows input/output byte counts.</p>')
    else:
        output_sha = hashlib.sha256(str(sanitized).encode("utf-8")).hexdigest()
        output_sha_html = f'<code class="sha">{output_sha}</code>'
        if sanitized == "":
            sanitized_html = ('<p class="muted">(empty — fully stripped by the guard: '
                              'the payload contained only disallowed markup, so no '
                              'allowed content remained; see output_bytes = 0 below)</p>')
        else:
            truncated = ('<p class="muted">Retention capped at 10000 characters.</p>'
                         if len(str(sanitized)) >= 10000 else "")
            sanitized_html = f"<pre>{escape(str(sanitized))}</pre>{truncated}"
    fields = [
        ("Time (UTC)", escape(str(detail.get("timestamp", "")).replace("T", " "))),
        ("Guard", escape(_guard_label(str(detail.get("guard", ""))))),
        ("Decision", f'<span class="status-badge {badge_class}">{escape(str(detail.get("status", "")))}</span>'),
        ("Action", escape(str(detail.get("action", "—")))),
        ("Reason", escape(str(detail.get("reason", "")))),
        ("Rule", escape(str(detail.get("rule", "")))),
        ("Source app", escape(str(detail.get("source_app") or "—"))),
        ("Run ID", escape(str(detail.get("run_id") or "—"))),
        ("Correlation ID", escape(str(detail.get("correlation_id") or "—"))),
        ("Latency (ms)", f"{float(detail.get('latency_ms') or 0):.3f}"),
        ("Input SHA-256", f'<code class="sha">{escape(str(detail.get("input_sha256", "")))}</code>'),
        ("Output SHA-256", output_sha_html),
        ("Decision ID", f'<code class="sha">{escape(str(detail.get("id", "")))}</code>'),
    ]
    dl = "".join(f"<div><dt>{label}</dt><dd>{value}</dd></div>" for label, value in fields)
    preview = detail.get("input_preview")
    if preview:
        from llmshield.models import _preview_cap

        cap = _preview_cap()
        truncated_note = (
            f'<p class="muted">Stored preview capped at {cap} characters; '
            "full payloads are never retained.</p>"
            if len(preview) >= cap else
            f'<p class="muted">Stored preview (capped at {cap} characters).</p>'
        )
        preview_html = f"<pre>{escape(preview)}</pre>{truncated_note}"
    else:
        preview_html = ('<p class="muted">No preview retained for this decision '
                        '(payload-free audit mode).</p>')
    metadata_html = f"<pre>{escape(_pretty_metadata(detail.get('metadata')))}</pre>"
    filter_data = _filter_data(detail.get("input_preview")) \
        if str(detail.get("guard")) == "filter" else None
    filter_fields_html = ""
    if filter_data:
        filter_fields_html = (
            "<h4>Search filter fields</h4><dl>"
            f"<div><dt>Keyword</dt><dd><code>{escape(str(filter_data.get('keyword', '')))}</code></dd></div>"
            f"<div><dt>Scope</dt><dd>{escape(str(filter_data.get('scope', '')))}</dd></div>"
            f"<div><dt>Sort order</dt><dd>{escape(str(filter_data.get('sort_order', '')))}</dd></div>"
            f"<div><dt>Limit</dt><dd>{escape(str(filter_data.get('limit', '')))}</dd></div>"
            "</dl>"
        )
    return (
        '<section class="detail-panel"><h3>Decision detail</h3>'
        f'<dl>{dl}</dl><h4>Input preview (bounded, sanitized)</h4>{preview_html}'
        f"<h4>Sanitized output (guard output, inert text)</h4>{sanitized_html}"
        f"{filter_fields_html}"
        f"<h4>Audit metadata</h4>{metadata_html}"
        f'{_chip(close_url, "Close detail")}</section>'
    )
