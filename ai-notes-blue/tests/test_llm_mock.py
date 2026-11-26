"""Unit tests for the deterministic Mock provider."""

import asyncio
import hashlib

import pytest

from llm.mock import MockProvider, UnknownMockScenarioError


def test_mock_provider_returns_explicit_synthetic_provenance() -> None:
    provider = MockProvider()

    output = asyncio.run(provider.generate("  Résume Zero Trust  "))

    assert output.output_id is None
    assert output.archived is False
    assert output.provider == "mock_synthetic"
    assert output.model == "ai-notes-mock-v1"
    assert output.prompt == "Résume Zero Trust"
    assert output.synthetic is True
    assert output.origin_id is None
    assert output.parameters == {
        "fixture_version": 1,
        "scenario_id": "zero_trust_summary",
        "synthetic": True,
    }
    assert output.output_text.startswith("Exemple synthétique (Mock)")
    assert output.sha256 == hashlib.sha256(
        output.output_text.encode("utf-8")
    ).hexdigest()


def test_mock_provider_can_select_a_named_scenario() -> None:
    provider = MockProvider()

    output = asyncio.run(
        provider.generate(
            "Un prompt sans mot-clé particulier",
            {"scenario_id": "meeting_summary"},
        )
    )

    assert output.parameters["scenario_id"] == "meeting_summary"
    assert "décisions principales" in output.output_text


def test_mock_provider_rejects_an_unknown_scenario() -> None:
    provider = MockProvider()

    with pytest.raises(UnknownMockScenarioError, match="unknown_scenario"):
        asyncio.run(
            provider.generate(
                "Prompt valide",
                {"scenario_id": "unknown_scenario"},
            )
        )
