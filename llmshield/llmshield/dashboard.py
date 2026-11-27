"""Server-rendered, escaped audit dashboard without a frontend framework."""
from html import escape
from urllib.parse import urlencode

from llmshield.audit import AuditStore

STATUS_CLASS = {"ALLOW": "ok", "SANITIZE": "warn", "DENY": "bad"}


def _dashboard_url(status: str | None, guard: str | None, limit: int,
                   refresh: bool) -> str:
    params = {"status": status, "guard": guard}
    if limit != 100:
        params["limit"] = str(limit)
    if refresh:
        params["refresh"] = "1"
    clean = {key: value for key, value in params.items() if value}
    return "/dashboard" + ("?" + urlencode(clean) if clean else "")


def _chip(href: str, label: str, active: bool = False) -> str:
    css = "chip active" if active else "chip"
    return f'<a class="{css}" href="{escape(href)}">{escape(label)}</a>'


def render_dashboard(store: AuditStore, *, status: str | None = None,
                     guard: str | None = None, limit: int = 100,
                     refresh: bool = False) -> str:
    stats = store.statistics()
    rows = store.list(limit, status=status, guard=guard)
    status_counts = stats["decisions"]
    guard_counts = stats["guards"]
    guard_latency = stats.get("guard_latency", {})
    observations = store.observations()

    def url_for(new_status=None, new_guard=None, new_limit=None, new_refresh=None):
        return _dashboard_url(
            status if new_status is None else new_status,
            guard if new_guard is None else new_guard,
            limit if new_limit is None else new_limit,
            refresh if new_refresh is None else new_refresh,
        )

    cards_data = [
        ("Total decisions", stats["total"], ""),
        ("Allowed", status_counts.get("ALLOW", 0), "ok-strong"),
        ("Sanitized", status_counts.get("SANITIZE", 0), "warn-strong"),
        ("Denied", status_counts.get("DENY", 0), "bad-strong"),
        ("Mean latency (ms)", stats["mean_latency_ms"], ""),
        ("Lab observations", stats.get("observation_total", 0), ""),
    ]
    cards = "".join(
        f'<article><span>{escape(label)}</span><strong class="{css}">{value}</strong></article>'
        for label, value, css in cards_data
    )

    guards = "".join(
        f'<span class="badge">{escape(guard_name.upper())} '
        f'<b>{count}</b> · {guard_latency.get(guard_name, 0):.2f} ms</span>'
        for guard_name, count in sorted(guard_counts.items())
    )

    status_chips = "".join([
        _chip(url_for(new_status=None), "All", status is None),
        _chip(url_for(new_status="ALLOW"), f"Allowed ({status_counts.get('ALLOW', 0)})", status == "ALLOW"),
        _chip(url_for(new_status="SANITIZE"), f"Sanitized ({status_counts.get('SANITIZE', 0)})", status == "SANITIZE"),
        _chip(url_for(new_status="DENY"), f"Denied ({status_counts.get('DENY', 0)})", status == "DENY"),
    ])
    guard_chips = "".join(
        [_chip(url_for(new_guard=None), "All guards", guard is None)]
        + [_chip(url_for(new_guard=name), f"{name} ({count})", guard == name)
           for name, count in sorted(guard_counts.items())]
    )
    limit_chips = "".join(
        _chip(url_for(new_limit=value), str(value), limit == value)
        for value in (100, 300, 500)
    )
    refresh_link = (_chip(url_for(new_refresh=False), "Auto-refresh off", refresh)
                    if refresh else _chip(url_for(new_refresh=True), "Auto-refresh 30s", False))

    table_rows = []
    for row in rows:
        badge_class = STATUS_CLASS.get(row["status"], "")
        preview = row.get("input_preview")
        preview_html = (f'<code class="preview">{escape(preview)}</code>'
                        if preview else '<span class="muted">—</span>')
        sha = row["input_sha256"]
        table_rows.append(
            "<tr>"
            f'<td>{escape(row["timestamp"].replace("T", " ")[5:19])}</td>'
            f'<td>{escape(row["guard"])}</td>'
            f'<td><span class="status-badge {badge_class}">{escape(row["status"])}</span></td>'
            f'<td>{escape(row["reason"])}</td>'
            f"<td>{preview_html}</td>"
            f'<td><code class="sha" title="{escape(sha)}">{escape(sha[:12])}…</code></td>'
            f'<td>{row["latency_ms"]:.1f}</td>'
            f'<td>{escape(row["source_app"] or "")}</td>'
            f"</tr>"
        )
    rows_html = "".join(table_rows) or (
        '<tr><td colspan="8" class="muted">No decisions match these filters.</td></tr>'
    )

    observed = "".join(
        "<li>"
        f'<b>{escape(str(row["scenario"]))}</b> / {escape(str(row["variant"]))} '
        f'<span class="obs-result {"ok-strong" if row["succeeded"] else "muted"}>'
        f'{"SUCCEEDED" if row["succeeded"] else "blocked"}</span> '
        f'· {escape(str(row["evidence_ref"]))}'
        "</li>"
        for row in observations
    )

    refresh_meta = ('<meta http-equiv="refresh" content="30">' if refresh else "")

    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">{refresh_meta}<title>LLMShield | Security overview</title>
    <style>
    body{{margin:0;background:#0b1220;color:#e6edf7;font:15px system-ui}}main{{max-width:1480px;margin:auto;padding:40px}}
    header{{border-bottom:1px solid #2a3b52;padding-bottom:24px}}small{{color:#59dec3;letter-spacing:.15em}}
    h1{{font-size:38px;margin:10px 0}}p,article span,.muted{{color:#a5b4cb}}
    .cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(155px,1fr));gap:16px;margin:28px 0}}
    article{{background:#152237;border:1px solid #2a3b52;border-radius:14px;padding:22px;display:grid;gap:12px}}
    strong{{font-size:30px}}.ok-strong{{color:#59dec3}}.warn-strong{{color:#f2c661}}.bad-strong{{color:#ff7a76}}
    .badge{{display:inline-block;border:1px solid #35516c;border-radius:20px;padding:8px 15px;margin:0 10px 10px 0}}
    .badge b{{color:#59dec3;margin-left:10px}}
    .filters{{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:18px 0}}
    .chip{{display:inline-block;border:1px solid #35516c;border-radius:999px;padding:6px 14px;color:#a5b4cb;text-decoration:none;font-size:12px}}
    .chip:hover{{color:#e6edf7;border-color:#59dec3}}
    .chip.active{{background:#59dec3;color:#0b1220;border-color:#59dec3;font-weight:700}}
    .chip-label{{color:#59dec3;font-size:10px;font-weight:800;letter-spacing:.12em;text-transform:uppercase;margin-right:2px}}
    .filters .spacer{{flex:1}}
    section{{margin:32px 0}}
    .table{{overflow:auto;border:1px solid #2a3b52;border-radius:14px}}
    table{{width:100%;border-collapse:collapse;font-size:13px}}
    th,td{{text-align:left;padding:14px;border-bottom:1px solid #2a3b52;max-width:260px;overflow-wrap:anywhere}}
    th{{background:#152237;color:#9cb5d6;position:sticky;top:0}}
    .status-badge{{display:inline-block;border-radius:999px;padding:3px 10px;font-size:10px;font-weight:800;letter-spacing:.06em}}
    .status-badge.ok{{background:#123a33;color:#59dec3}}.status-badge.warn{{background:#3a3212;color:#f2c661}}.status-badge.bad{{background:#3a1512;color:#ff7a76}}
    code.preview{{font:12px ui-monospace,monospace;color:#9cb5d6;background:#0e1729;border:1px solid #22304a;border-radius:6px;padding:3px 7px;display:inline-block;max-width:260px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;vertical-align:middle}}
    code.sha{{font:12px ui-monospace,monospace;color:#6f84a3}}
    ul{{list-style:none;padding:0}}li{{padding:8px 0;border-bottom:1px solid #1c2a41}}
    .obs-result{{font-weight:800;letter-spacing:.05em;font-size:11px}}
    h2{{font-size:19px}}
    @media(max-width:650px){{main{{padding:18px}}h1{{font-size:30px}}}}
    </style></head>
    <body><main><header><small>LLMSHIELD / SECURITY OPERATIONS</small><h1>Security overview</h1>
    <p>Recorded decisions across your connected applications. Input content is shown as a bounded
    sanitized preview; the full hash is always alongside it.</p></header>
    <div class="cards">{cards}</div>
    <section><h2>Activity by guard</h2>{guards or '<p class="muted">No decisions recorded yet.</p>'}</section>
    <section>
    <h2>Recent decisions</h2>
    <div class="filters"><span class="chip-label">Status</span>{status_chips}</div>
    <div class="filters"><span class="chip-label">Guard</span>{guard_chips}</div>
    <div class="filters"><span class="chip-label">Rows</span>{limit_chips}<span class="spacer"></span>{refresh_link}</div>
    <div class="table"><table><thead><tr><th>Time</th><th>Guard</th><th>Decision</th><th>Reason</th><th>Input preview</th><th>Input SHA-256</th><th>Latency ms</th><th>Source</th></tr></thead><tbody>{rows_html}</tbody></table></div>
    </section>
    <section><h2>Red / Blue observations</h2>
    {('<ul>' + observed + '</ul>') if observed else '<p class="muted">No observations recorded.</p>'}
    </section></main></body></html>"""
