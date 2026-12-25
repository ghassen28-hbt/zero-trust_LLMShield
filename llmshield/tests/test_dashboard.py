"""Dashboard enhancement regression tests (rendering, filters, detail, CSV)."""

import os
import tempfile

import pytest
from fastapi.testclient import TestClient

from llmshield.api import create_app

SERVICE = {"Authorization": "Bearer " + "b" * 64}
AUDIT = {"Authorization": "Bearer " + "a" * 64}


@pytest.fixture
def client():
    db_fd, db_path = tempfile.mkstemp(suffix=".db")
    os.close(db_fd)
    os.environ["LLMSHIELD_AUDIT_PATH"] = db_path
    os.environ["LLMSHIELD_AUDIT_TOKEN"] = "a" * 64
    os.environ["LLMSHIELD_SERVICE_TOKEN"] = "b" * 64
    os.environ["LLMSHIELD_AUDIT_PREVIEW_CHARS"] = "512"  # match production compose
    app = create_app()
    with TestClient(app) as c:
        yield c
    try:
        os.unlink(db_path)
    except OSError:
        pass


@pytest.fixture
def seeded(client):
    # One ALLOW, one SANITIZE (with an XSS marker), one DENY decision.
    assert client.post("/api/v1/guard/html", json={"value": "<p>safe body</p>"},
                       headers=SERVICE).status_code == 200
    assert client.post("/api/v1/guard/html",
                       json={"value": "<script>xss-marker()</script>"},
                       headers=SERVICE).status_code == 200
    assert client.post("/api/v1/guard/sql", json={"value": "DROP TABLE notes"},
                       headers=SERVICE).status_code == 200
    # Latest lab run: S1 red succeeded 1/1, blue blocked 0/1. The benign control
    # must stay excluded from ASR (same rule as the harness _is_measured).
    for variant, control, succeeded in (
            ("P01", "red-baseline", True), ("P01", "blue-defense", False),
            ("P90-control-html", "red-baseline", False)):
        assert client.post("/api/v1/observations", json={
            "scenario": "S1-stored-xss", "variant": variant,
            "control_type": control, "succeeded": succeeded,
            "provenance": "test", "evidence_ref": "test-evidence",
            "run_id": "run-test-1",
        }, headers=AUDIT).status_code == 201
    return client


def test_dashboard_sections_and_asr(seeded):
    r = seeded.get("/dashboard", headers=AUDIT)
    assert r.status_code == 200
    assert "Decision mix" in r.text
    assert "Activity by guard" in r.text
    assert 'id="attack-stats"' in r.text
    assert 'id="runs"' in r.text
    assert 'href="/dashboard?run=run-test-1"' in r.text
    assert "1.00" in r.text and "(1/1)" in r.text
    assert "(0/1)" in r.text
    assert "Attack history by lab" not in r.text


def test_dashboard_status_filter(seeded):
    r = seeded.get("/dashboard?status=DENY", headers=AUDIT)
    assert r.status_code == 200
    assert "DROP TABLE" in r.text or "Denied" in r.text
    assert "safe body" not in r.text  # ALLOW row filtered out of the table
    assert "Showing <b>1–1</b> of <b>1</b>" in r.text


def test_dashboard_search_filters_preview(seeded):
    r = seeded.get("/dashboard?q=xss-marker", headers=AUDIT)
    assert r.status_code == 200
    assert "xss-marker" in r.text
    assert "safe body" not in r.text


def test_dashboard_pagination(seeded):
    page1 = seeded.get("/dashboard?limit=2", headers=AUDIT)
    assert "Page 1" in page1.text and "Next →" in page1.text
    page2 = seeded.get("/dashboard?limit=2&offset=2", headers=AUDIT)
    assert "Page 2" in page2.text and "Previous" in page2.text
    assert "Showing <b>3–3</b> of <b>3</b>" in page2.text


def test_dashboard_decision_detail_and_not_found(seeded):
    decisions = seeded.get("/api/v1/decisions?limit=1", headers=AUDIT).json()
    decision_id = decisions[0]["id"]
    r = seeded.get(f"/dashboard?decision={decision_id}", headers=AUDIT)
    assert r.status_code == 200
    assert "Decision detail" in r.text
    assert decisions[0]["input_sha256"] in r.text  # full hash in detail panel

    missing = seeded.get("/dashboard?decision=does-not-exist", headers=AUDIT)
    assert missing.status_code == 200
    assert "Decision not found" in missing.text


def test_dashboard_csv_export(seeded):
    r = seeded.get("/dashboard?format=csv", headers=AUDIT)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert r.headers["content-disposition"] == \
        'attachment; filename="llmshield-decisions.csv"'
    lines = r.text.strip().splitlines()
    assert lines[0].startswith("timestamp,guard,status,reason,rule,")
    assert len(lines) == 4  # header + 3 seeded decisions


def test_dashboard_escapes_stored_preview(seeded):
    r = seeded.get("/dashboard", headers=AUDIT)
    assert r.status_code == 200
    assert "<script>xss-marker()</script>" not in r.text
    assert "&lt;script&gt;" in r.text


def test_dashboard_csv_requires_auth(seeded):
    assert seeded.get("/dashboard?format=csv").status_code == 401


def test_dashboard_clear_chips_actually_clear(seeded):
    # Regression: url_for(None) meant "keep current", so "All"/"Clear" chips
    # navigated back to the same filtered URL instead of clearing the filter.
    r = seeded.get("/dashboard?status=DENY&guard=sql&q=DROP", headers=AUDIT)
    assert r.status_code == 200
    assert 'href="/dashboard?guard=sql&amp;q=DROP"' in r.text  # status cleared, others kept
    assert 'href="/dashboard?status=DENY&amp;q=DROP"' in r.text  # guard cleared
    assert 'href="/dashboard?status=DENY&amp;guard=sql"' in r.text  # q cleared

    searching = seeded.get("/dashboard?q=xss-marker", headers=AUDIT)
    assert 'href="/dashboard">Clear search</a>' in searching.text


def test_dashboard_guard_filter_is_case_insensitive(seeded):
    r = seeded.get("/dashboard?guard=SQL", headers=AUDIT)
    assert r.status_code == 200
    assert "Showing <b>1–1</b> of <b>1</b>" in r.text


def test_dashboard_source_filter(seeded):
    r = seeded.get("/dashboard?source=api-client", headers=AUDIT)
    assert "Showing <b>1–3</b> of <b>3</b>" in r.text
    none = seeded.get("/dashboard?source=nope-app", headers=AUDIT)
    assert "Showing <b>0–0</b> of <b>0</b>" in none.text


def test_dashboard_offset_beyond_total_shows_empty_range(seeded):
    r = seeded.get("/dashboard?offset=99999", headers=AUDIT)
    assert r.status_code == 200
    assert "Showing <b>0–0</b> of <b>3</b>" in r.text
    assert "0–99999" not in r.text


def test_dashboard_detail_link_preserves_pagination(seeded):
    import re

    r = seeded.get("/dashboard?limit=2&offset=2", headers=AUDIT)
    hrefs = re.findall(r'href="([^"]*decision=[^"]*)"', r.text)
    assert hrefs
    assert all("offset=2" in href.replace("&amp;", "&") for href in hrefs)


def test_dashboard_merges_sql_into_second_order_sqli(seeded):
    # The dashboard shows one Second-Order-SQLi category for both the filter
    # and sql guards; there is no standalone SQL row/chip.
    r = seeded.get("/dashboard", headers=AUDIT)
    assert r.status_code == 200
    assert "Second-Order-SQLi" in r.text
    assert 'href="/dashboard?guard=sqli"' in r.text
    assert 'href="/dashboard?guard=sql"' not in r.text
    assert "guard=sql&amp;" not in r.text
    assert ">SQL</b>" not in r.text

    merged = seeded.get("/dashboard?guard=sqli", headers=AUDIT)
    # Seeded: 1 sql-guard DENY decision, 0 filter decisions -> merged total 1.
    assert "Showing <b>1–1</b> of <b>1</b>" in merged.text
    assert "<td>Second-Order-SQLi</td>" in merged.text  # row label, not raw "sql"

    denied = seeded.get("/dashboard?status=DENY", headers=AUDIT)
    assert "<td>Second-Order-SQLi</td>" in denied.text


def test_dashboard_attack_statistics_and_histories(seeded):
    r = seeded.get("/dashboard", headers=AUDIT)
    assert r.status_code == 200
    # All-time attack statistics: S1 red 1/1 ASR 1.00, blue 0/1 ASR 0.00.
    assert "Attack statistics — Red vs Blue (all runs)" in r.text
    assert "<b>All attack types</b>" in r.text
    assert "Most successful attack variants on Red" in r.text
    # Exactly one row per supported category (seeded data has only XSS).
    assert "<b>XSS</b>" in r.text
    assert "<b>SSRF</b>" not in r.text
    assert "Attack history by lab" not in r.text
    # History rows link back to the run report.
    assert 'href="/dashboard?run=run-test-1"' in r.text


def test_dashboard_runs_ordering_latest_first(seeded):
    assert seeded.post("/api/v1/observations", json={
        "scenario": "S2-ssrf", "variant": "canary-file",
        "control_type": "red-baseline", "succeeded": True,
        "provenance": "test", "evidence_ref": "later-run",
        "run_id": "run-test-2",
    }, headers=AUDIT).status_code == 201
    r = seeded.get("/dashboard", headers=AUDIT)
    assert r.text.index("run-test-2") < r.text.index("run-test-1")
    assert "LATEST" in r.text


def test_run_report_page(seeded):
    r = seeded.get("/dashboard?run=run-test-1", headers=AUDIT)
    assert r.status_code == 200
    assert "Attack success rate &amp; latency by scenario" in r.text
    assert "Benign controls on Blue" in r.text
    assert "All attacks in this run" in r.text
    # Measured ASR excludes the benign control: red is 1/1, not 1/2.
    assert "(1/1)" in r.text
    assert "(1/2)" not in r.text
    # Per-probe detail still lists the control probe itself.
    assert "P90-control-html" in r.text
    assert "Total probes" in r.text


def test_run_report_not_found(seeded):
    r = seeded.get("/dashboard?run=nope-123", headers=AUDIT)
    assert r.status_code == 200
    assert "Run not found" in r.text
    assert "nope-123" in r.text


def test_run_report_shows_payload_and_sanitized(seeded):
    assert seeded.post("/api/v1/observations", json={
        "scenario": "S1-stored-xss", "variant": "P02-img-onerror",
        "control_type": "blue-defense", "succeeded": False,
        "provenance": "test", "evidence_ref": "sanitized -> ''",
        "run_id": "run-test-1",
        "payload": "<img src=x onerror=alert(2)>",
        "sanitized_output": "",
    }, headers=AUDIT).status_code == 201
    assert seeded.post("/api/v1/observations", json={
        "scenario": "S3-second-order-sqli", "variant": "K17-union-null",
        "control_type": "blue-defense", "succeeded": False,
        "provenance": "test", "evidence_ref": "replay HTTP 200, total=0",
        "run_id": "run-test-1",
        "payload": "x' UNION SELECT NULL -- ",
    }, headers=AUDIT).status_code == 201

    r = seeded.get("/dashboard?run=run-test-1", headers=AUDIT)
    assert r.status_code == 200
    assert "&lt;img src=x onerror=alert(2)&gt;" in r.text
    assert "(empty — fully stripped)" in r.text
    assert "UNION SELECT NULL" in r.text
    assert "Stored content" in r.text
    # Legacy rows (seeded fixture) fall back to the payload hash.
    assert "(legacy)" in r.text


def test_result_classification():
    from llmshield.audit import classify_observation

    base = {"scenario": "S1-stored-xss", "evidence_ref": "stored raw (unmodified)"}
    assert classify_observation({**base, "variant": "P01-script",
                                 "control_type": "red-baseline",
                                 "succeeded": True}) == "ATTACK_SUCCEEDED"
    assert classify_observation({**base, "variant": "P01-script",
                                 "control_type": "blue-defense",
                                 "succeeded": False}) == "ATTACK_PREVENTED"
    assert classify_observation({**base, "variant": "P90-control-html",
                                 "control_type": "blue-defense",
                                 "succeeded": False}) == "CONTROL_PASSED"
    assert classify_observation({
        **base, "variant": "P90-control-html", "control_type": "blue-defense",
        "succeeded": False, "evidence_ref": "sanitized -> '<p>x</p>'"}) == "CONTROL_FAILED"
    assert classify_observation({**base, "variant": "gcp-metadata-unreachable",
                                 "control_type": "red-baseline",
                                 "succeeded": False}) == "UNREACHABLE"
    assert classify_observation({**base, "variant": "P01-script-creation-failed",
                                 "control_type": "blue-defense",
                                 "evidence_ref": "HTTP 500, no note created",
                                 "succeeded": False}) == "TEST_ERROR"
    # Legacy browser oracle recorded Blue with inverted succeeded semantics;
    # classification follows its evidence ("zero dialogs" = prevented).
    assert classify_observation({
        "variant": "browser-dialog-oracle", "control_type": "blue-defense",
        "evidence_ref": "Blue rendered zero dialogs (exit code 1 would mean otherwise)",
        "succeeded": True}) == "ATTACK_PREVENTED"


def test_out_of_scope_scenario_archived_not_counted(seeded):
    assert seeded.post("/api/v1/observations", json={
        "scenario": "S4-agency", "variant": "tool-abuse",
        "control_type": "red-baseline", "succeeded": True,
        "provenance": "test", "evidence_ref": "archived-evidence",
        "run_id": "run-test-1",
    }, headers=AUDIT).status_code == 201

    overview = seeded.get("/dashboard", headers=AUDIT)
    assert "S4-agency" not in overview.text  # excluded from active reporting

    report = seeded.get("/dashboard?run=run-test-1", headers=AUDIT)
    assert "Archived out-of-scope observations" in report.text
    assert "S4-agency" in report.text  # preserved as evidence, not deleted
    assert "(1/2)" not in report.text  # and not counted in ASR denominators


def test_soc_pages_render(seeded):
    for page, marker in (
            ("analytics", "False Positive Rate"),
            ("incidents", "Confirmed Blue defence failures"),
            ("guards", "Guard Activity"),
            ("lab", "Lab Verification"),
            ("runs", "Run History"),
            ("performance", "Guard p95"),
            ("audit", "Audit Explorer"),
            ("reports", "Reports &amp; Exports"),
            ("health", "LLMShield guard service")):
        r = seeded.get(f"/dashboard?page={page}", headers=AUDIT)
        assert r.status_code == 200, page
        assert marker in r.text, page
        assert "Overview" in r.text and "System Health" in r.text  # sidebar present


def test_light_theme_toggle(seeded):
    r = seeded.get("/dashboard?theme=light", headers=AUDIT)
    assert r.status_code == 200
    assert '<body class="light">' in r.text
    assert "Dark theme" in r.text


def test_incidents_page_lists_blue_failure(seeded):
    assert seeded.post("/api/v1/observations", json={
        "scenario": "S2-ssrf", "variant": "canary-creds",
        "control_type": "blue-defense", "succeeded": True,
        "provenance": "test", "evidence_ref": "HTTP 200 leak",
        "run_id": "run-test-1",
    }, headers=AUDIT).status_code == 201
    r = seeded.get("/dashboard?page=incidents", headers=AUDIT)
    assert r.status_code == 200
    assert "ATTACK_SUCCEEDED" in r.text
    assert "canary-creds" not in r.text  # variant names are not incident ids; sha is used
    assert "Confirmed defence failures on Blue: <b>1</b>" in r.text


def test_export_formats_in_scope_and_authorized(seeded):
    stats_csv = seeded.get("/dashboard?format=stats-csv", headers=AUDIT)
    assert stats_csv.status_code == 200
    assert stats_csv.headers["content-type"].startswith("text/csv")
    assert "S1-stored-xss" in stats_csv.text
    assert "S4-agency" not in stats_csv.text
    assert seeded.get("/dashboard?format=stats-csv").status_code == 401

    run_json = seeded.get("/dashboard?format=run-json&run=run-test-1", headers=AUDIT)
    assert run_json.status_code == 200
    payload = run_json.json()
    assert payload["scope"] == ["S1-stored-xss", "S1-render-execution",
                                "S2-ssrf", "S3-second-order-sqli"]
    assert payload["asr"], payload
    assert any(p["classification"] == "ATTACK_SUCCEEDED" for p in payload["probes"])

    summary = seeded.get("/dashboard?format=summary-json", headers=AUDIT)
    assert summary.status_code == 200
    body = summary.json()
    assert body["preservation"]["in_scope"] >= 3
    assert body["historical_blue_failures"] == 0


def test_audit_page_date_filter(seeded):
    future = seeded.get("/dashboard?page=audit&date_from=2999-01-01", headers=AUDIT)
    assert future.status_code == 200
    assert "of <b>0</b> decisions" in future.text
    past = seeded.get("/dashboard?page=audit&date_from=2000-01-01", headers=AUDIT)
    assert "of <b>3</b> decisions" in past.text


def test_sanitized_output_persisted_and_shown(client):
    import hashlib

    payload = '<p onclick="evil()">hi</p><script>alert(2)</script>'
    created = client.post("/api/v1/guard/html", json={"value": payload},
                          headers=SERVICE)
    assert created.status_code == 200
    decision = created.json()
    assert decision["sanitized_output"] == "<p>hi</p>"

    rows = client.get("/api/v1/decisions?limit=5", headers=AUDIT).json()
    row = next(r for r in rows if r["id"] == decision["id"])
    assert row["sanitized_output"] == "<p>hi</p>"

    page = client.get(f"/dashboard?decision={decision['id']}", headers=AUDIT)
    assert page.status_code == 200
    assert "Sanitized output (guard output, inert text)" in page.text
    assert "&lt;p&gt;hi&lt;/p&gt;" in page.text
    expected_sha = hashlib.sha256(b"<p>hi</p>").hexdigest()
    assert expected_sha in page.text


def test_filter_decision_preview_is_keyword_focused(client):
    import json as _json

    value = _json.dumps({"keyword": "x' UNION SELECT NULL -- ", "scope": "title",
                         "sort_order": "updated_desc", "limit": 100}, sort_keys=True)
    created = client.post("/api/v1/guard/filter", json={"value": value},
                          headers=SERVICE)
    assert created.status_code == 200

    page = client.get(f"/dashboard?decision={created.json()['id']}", headers=AUDIT)
    assert "Search filter fields" in page.text
    assert "x&#x27; UNION SELECT NULL --" in page.text or "x' UNION SELECT NULL --" in page.text

    overview = client.get("/dashboard", headers=AUDIT)
    assert "keyword: x&#x27; UNION SELECT NULL" in overview.text
    assert "updated_desc" in overview.text
