"""Allowlist HTML sanitization."""

from time import perf_counter

import nh3

from llmshield.models import Decision, Status, make_decision
from llmshield.policy import Policy


def guard_html(value: str, policy: Policy) -> Decision:
    started = perf_counter()
    if len(value.encode("utf-8")) > 262144:
        return make_decision("html", Status.DENY, "HTML exceeds size limit", "html.max_bytes", value, started)
    cleaned = nh3.clean(value, tags=set(policy.html_tags), attributes=policy.html_attributes,
                        url_schemes={"http", "https", "mailto"}, link_rel="noopener noreferrer",
                        strip_comments=True)
    status = Status.ALLOW if cleaned == value else Status.SANITIZE
    return make_decision("html", status, "HTML accepted" if status == Status.ALLOW else "Unsafe HTML removed",
                         "html.allowlist", value, started, cleaned,
                         {"input_bytes": len(value.encode("utf-8")), "output_bytes": len(cleaned.encode("utf-8"))})
