"""Server-owned allowlist for Composio actions.

Populate this registry only after fetching the exact Composio tool schema and reviewing
its scopes and side effects. Client input may choose an action_key; it may never choose
a tool slug or connected account.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping

from integrations.composio.client import TOOL_SLUG_RE


@dataclass(frozen=True, slots=True)
class ComposioAction:
    action_key: str
    toolkit_slug: str
    tool_slug: str
    required_arguments: frozenset[str]
    allowed_arguments: frozenset[str]
    version: str = "latest"

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[a-z][a-z0-9_.-]{1,119}", self.action_key):
            raise ValueError("composio_action_key_invalid")
        if not re.fullmatch(r"[a-z][a-z0-9_-]{1,79}", self.toolkit_slug):
            raise ValueError("composio_toolkit_slug_invalid")
        if not TOOL_SLUG_RE.fullmatch(self.tool_slug):
            raise ValueError("composio_tool_slug_invalid")
        if not self.required_arguments.issubset(self.allowed_arguments):
            raise ValueError("composio_required_arguments_not_allowlisted")
        if self.version != "latest" and not re.fullmatch(r"[0-9]{8}_[0-9]{2}", self.version):
            raise ValueError("composio_tool_version_invalid")

    def validate_arguments(self, arguments: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(arguments, Mapping):
            raise ValueError("composio_arguments_must_be_object")
        supplied = set(arguments)
        unexpected = supplied - self.allowed_arguments
        missing = self.required_arguments - supplied
        if unexpected:
            raise ValueError("composio_argument_not_allowlisted")
        if missing:
            raise ValueError("composio_required_argument_missing")
        return dict(arguments)


class ComposioActionRegistry:
    """Immutable-by-convention mapping compiled from a reviewed server-side allowlist."""

    def __init__(self, actions: tuple[ComposioAction, ...] = ()) -> None:
        by_key = {action.action_key: action for action in actions}
        if len(by_key) != len(actions):
            raise ValueError("duplicate_composio_action_key")
        self._actions = by_key

    def resolve(self, action_key: str, arguments: Mapping[str, Any]) -> tuple[ComposioAction, dict[str, Any]]:
        action = self._actions.get(action_key)
        if action is None:
            raise ValueError("composio_action_not_allowlisted")
        return action, action.validate_arguments(arguments)
