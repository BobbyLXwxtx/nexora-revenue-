"""Tests for the scheduler invocation boundary."""

from __future__ import annotations

import json

from control_plane.continuous_cycle_cli import main


def test_cycle_cli_fails_closed_without_decision_database(monkeypatch, capsys) -> None:
    monkeypatch.delenv("NEXORA_DECISION_DATABASE_URL", raising=False)
    monkeypatch.delenv("NEXORA_DECISION_AUTH_MODE", raising=False)
    assert main() == 2
    assert json.loads(capsys.readouterr().out) == {
        "status": "blocked",
        "reason": "decision_database_auth_mode_not_configured",
    }


def test_cycle_cli_rejects_invalid_observation_limit_without_connecting(
    monkeypatch, capsys
) -> None:
    monkeypatch.setenv("NEXORA_DECISION_AUTH_MODE", "password")
    monkeypatch.setenv("NEXORA_DECISION_DATABASE_URL", "not-used")
    monkeypatch.setenv("NEXORA_CYCLE_MAX_OBSERVATIONS", "1000")
    assert main() == 2
    assert json.loads(capsys.readouterr().out) == {
        "status": "blocked",
        "reason": "cycle_limit_invalid",
    }
