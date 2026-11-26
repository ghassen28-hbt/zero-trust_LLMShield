"""Deterministic synthetic provider used without a running model."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

from llm.contracts import JSONValue, LLMOutput

FIXTURE_PATH = Path(__file__).with_name("mock_responses.json")


class MockFixtureError(RuntimeError):
    """Raised when the bundled Mock fixture is missing or malformed."""


class UnknownMockScenarioError(ValueError):
    """Raised when a requested Mock scenario does not exist."""


@dataclass(frozen=True, slots=True)
class MockScenario:
    """One deterministic response and the keywords that select it."""

    scenario_id: str
    keywords: tuple[str, ...]
    output_text: str


@dataclass(frozen=True, slots=True)
class MockFixture:
    """Validated in-memory representation of the JSON fixture."""

    version: int
    model: str
    fallback_scenario_id: str
    scenarios: tuple[MockScenario, ...]


def _required_string(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise MockFixtureError(f"Mock fixture field '{field_name}' must be a string.")
    return value.strip()


def _load_fixture(path: Path = FIXTURE_PATH) -> MockFixture:
    try:
        raw_fixture = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MockFixtureError("Unable to load the bundled Mock fixture.") from exc

    if not isinstance(raw_fixture, dict):
        raise MockFixtureError("Mock fixture root must be an object.")

    version = raw_fixture.get("version")
    raw_scenarios = raw_fixture.get("responses")
    if not isinstance(version, int) or version < 1:
        raise MockFixtureError("Mock fixture version must be a positive integer.")
    if not isinstance(raw_scenarios, list) or not raw_scenarios:
        raise MockFixtureError("Mock fixture must contain at least one response.")

    scenarios: list[MockScenario] = []
    seen_ids: set[str] = set()
    for raw_scenario in raw_scenarios:
        if not isinstance(raw_scenario, dict):
            raise MockFixtureError("Every Mock response must be an object.")

        scenario_id = _required_string(raw_scenario.get("id"), "responses.id")
        output_text = _required_string(
            raw_scenario.get("output_text"), "responses.output_text"
        )
        raw_keywords = raw_scenario.get("keywords", [])
        if (
            not isinstance(raw_keywords, list)
            or not all(isinstance(keyword, str) for keyword in raw_keywords)
        ):
            raise MockFixtureError("Mock response keywords must be strings.")
        if scenario_id in seen_ids:
            raise MockFixtureError("Mock response identifiers must be unique.")

        seen_ids.add(scenario_id)
        scenarios.append(
            MockScenario(
                scenario_id=scenario_id,
                keywords=tuple(
                    keyword.strip().casefold()
                    for keyword in raw_keywords
                    if keyword.strip()
                ),
                output_text=output_text,
            )
        )

    fallback_scenario_id = _required_string(
        raw_fixture.get("fallback_scenario_id"), "fallback_scenario_id"
    )
    if fallback_scenario_id not in seen_ids:
        raise MockFixtureError("Mock fallback scenario does not exist.")

    return MockFixture(
        version=version,
        model=_required_string(raw_fixture.get("model"), "model"),
        fallback_scenario_id=fallback_scenario_id,
        scenarios=tuple(scenarios),
    )


class MockProvider:
    """Return clearly labelled, deterministic synthetic examples."""

    provider_name = "mock_synthetic"

    def __init__(self, fixture_path: Path = FIXTURE_PATH) -> None:
        self._fixture = _load_fixture(fixture_path)
        self._scenarios = {
            scenario.scenario_id: scenario for scenario in self._fixture.scenarios
        }

    def _select_scenario(
        self, prompt: str, requested_scenario_id: str | None
    ) -> MockScenario:
        if requested_scenario_id is not None:
            scenario = self._scenarios.get(requested_scenario_id)
            if scenario is None:
                raise UnknownMockScenarioError(
                    f"Unknown Mock scenario: {requested_scenario_id}."
                )
            return scenario

        normalized_prompt = prompt.casefold()
        for scenario in self._fixture.scenarios:
            if any(keyword in normalized_prompt for keyword in scenario.keywords):
                return scenario
        return self._scenarios[self._fixture.fallback_scenario_id]

    async def generate(
        self,
        prompt: str,
        options: dict[str, JSONValue] | None = None,
    ) -> LLMOutput:
        """Generate a synthetic response without network or database access."""

        normalized_prompt = prompt.strip()
        if not normalized_prompt:
            raise ValueError("Prompt must not be blank.")

        started_at = perf_counter()
        requested_scenario = (options or {}).get("scenario_id")
        if requested_scenario is not None and not isinstance(
            requested_scenario, str
        ):
            raise ValueError("Mock scenario_id must be a string.")

        scenario = self._select_scenario(normalized_prompt, requested_scenario)
        output_sha256 = hashlib.sha256(
            scenario.output_text.encode("utf-8")
        ).hexdigest()
        duration_ms = max(0, round((perf_counter() - started_at) * 1000))

        return LLMOutput(
            output_id=None,
            provider=self.provider_name,
            model=self._fixture.model,
            prompt=normalized_prompt,
            output_text=scenario.output_text,
            parameters={
                "fixture_version": self._fixture.version,
                "scenario_id": scenario.scenario_id,
                "synthetic": True,
            },
            created_at=datetime.now(UTC),
            duration_ms=duration_ms,
            sha256=output_sha256,
            origin_id=None,
            synthetic=True,
        )
