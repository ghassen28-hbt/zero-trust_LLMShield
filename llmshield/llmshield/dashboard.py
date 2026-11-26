"""Server-rendered, escaped audit dashboard without a frontend framework."""
from html import escape

from llmshield.audit import AuditStore


def render_dashboard(store: AuditStore) -> str:
    stats = store.statistics()
    values = {"Total decisions": stats["total"], "Allowed": stats["decisions"].get("ALLOW", 0),
              "Sanitized": stats["decisions"].get("SANITIZE", 0), "Denied": stats["decisions"].get("DENY", 0),
              "Mean latency (ms)": stats["mean_latency_ms"]}
    cards = "".join(f"<article><span>{escape(label)}</span><strong>{value}</strong></article>" for label, value in values.items())
    guards = "".join(f"<span class='badge'>{escape(guard.upper())} <b>{count}</b></span>" for guard, count in stats["guards"].items())
    fields = ("timestamp", "guard", "status", "reason", "input_sha256", "latency_ms", "source_app", "correlation_id")
    rows = "".join("<tr>" + "".join(f"<td>{escape(str(row[field]))}</td>" for field in fields) + "</tr>" for row in store.list(100))
    observations = store.observations()
    observed = "".join(f"<li>{escape(str(row['scenario']))} / {escape(str(row['variant']))}: {escape(str(row['evidence_ref']))}</li>" for row in observations)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>LLMShield | Security overview</title>
    <style>body{{margin:0;background:#0b1220;color:#e6edf7;font:15px system-ui}}main{{max-width:1440px;margin:auto;padding:40px}}header{{border-bottom:1px solid #2a3b52;padding-bottom:24px}}small{{color:#59dec3;letter-spacing:.15em}}h1{{font-size:38px;margin:10px 0}}p,article span{{color:#a5b4cb}}.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(155px,1fr));gap:16px;margin:28px 0}}article{{background:#152237;border:1px solid #2a3b52;border-radius:14px;padding:22px;display:grid;gap:12px}}strong{{font-size:30px}}.badge{{display:inline-block;border:1px solid #35516c;border-radius:20px;padding:8px 15px;margin:0 10px 10px 0}}.badge b{{color:#59dec3;margin-left:10px}}section{{margin:32px 0}}.table{{overflow:auto;border:1px solid #2a3b52;border-radius:14px}}table{{width:100%;border-collapse:collapse;font-size:13px}}th,td{{text-align:left;padding:14px;border-bottom:1px solid #2a3b52;max-width:220px;overflow-wrap:anywhere}}th{{background:#152237;color:#9cb5d6}}h2{{font-size:19px}}@media(max-width:650px){{main{{padding:18px}}h1{{font-size:30px}}}}</style></head>
    <body><main><header><small>LLMSHIELD / SECURITY OPERATIONS</small><h1>Security overview</h1><p>Recorded decisions across your connected applications.</p></header><div class="cards">{cards}</div><section><h2>Activity by guard</h2>{guards or '<p>No decisions recorded yet.</p>'}</section><section><h2>Recent decisions</h2><p>The latest 100 events. Input content is represented by its SHA-256.</p><div class="table"><table><thead><tr><th>Time</th><th>Guard</th><th>Decision</th><th>Reason</th><th>Input hash</th><th>Latency ms</th><th>Source</th><th>Correlation</th></tr></thead><tbody>{rows}</tbody></table></div></section><section><h2>Red / Blue observations</h2>{'<ul>'+observed+'</ul>' if observed else '<p>No observations recorded.</p>'}</section></main></body></html>"""
