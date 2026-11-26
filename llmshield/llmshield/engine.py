"""Central default-deny dispatch."""

from time import perf_counter
import json

from llmshield.guards.html import guard_html
from llmshield.guards.sql import guard_sql
from llmshield.guards.ssrf import FetchResult, guard_url, safe_fetch
from llmshield.models import Decision, Status, make_decision
from llmshield.policy import DEFAULT_POLICY, Policy


class PolicyEngine:
    def __init__(self, policy: Policy = DEFAULT_POLICY) -> None:
        self.policy = policy

    def evaluate(self, guard: str, value: str) -> Decision:
        guards = {"html": guard_html, "url": guard_url, "sql": guard_sql}
        selected = guards.get(guard)
        if selected is None:
            return make_decision(guard, Status.DENY, "Unsupported guard", "engine.default_deny", value, perf_counter())
        return selected(value, self.policy)

    async def fetch(self, url: str) -> FetchResult:
        return await safe_fetch(url, self.policy)

    def validate_search_filter(self, value: str) -> Decision:
        started = perf_counter()
        try:
            data = json.loads(value)
            valid = (isinstance(data, dict) and set(data) == {"keyword", "scope", "sort_order", "limit"}
                     and isinstance(data["keyword"], str) and 0 < len(data["keyword"].strip()) <= 200
                     and data["scope"] in {"all", "title", "content"}
                     and data["sort_order"] in {"updated_desc", "updated_asc", "title_asc", "title_desc"}
                     and type(data["limit"]) is int and 1 <= data["limit"] <= 100)
        except (ValueError, TypeError, KeyError):
            valid = False
        return make_decision("filter", Status.ALLOW if valid else Status.DENY,
                             "Structured filter accepted" if valid else "Invalid structured filter",
                             "filter.schema", value, started)
