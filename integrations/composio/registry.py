"""Server-owned allowlist for exact, reviewed Composio tool schemas.

Populate this registry only after fetching the exact Composio tool schema and reviewing
its scopes, data exposure and side effects. Client input may choose an action_key; it
may never choose a raw tool slug, connected account or Composio user ID.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping

from integrations.composio.client import TOOL_SLUG_RE


def _validate_schema(schema: Mapping[str, Any], value: Any, path: str = "$") -> None:
    """Validate the JSON Schema subset used by Composio tool input schemas."""
    if not isinstance(schema, Mapping):
        raise ValueError("composio_input_schema_invalid")

    if "anyOf" in schema:
        variants = schema["anyOf"]
        if not isinstance(variants, list) or not variants:
            raise ValueError("composio_input_schema_invalid")
        for variant in variants:
            try:
                _validate_schema(variant, value, path)
                return
            except ValueError:
                continue
        raise ValueError(f"composio_argument_schema_mismatch:{path}")

    expected = schema.get("type")
    type_ok = {
        "object": lambda v: isinstance(v, Mapping),
        "array": lambda v: isinstance(v, list),
        "string": lambda v: isinstance(v, str),
        "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
        "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
        "boolean": lambda v: isinstance(v, bool),
        "null": lambda v: v is None,
    }
    if expected in type_ok and not type_ok[expected](value):
        raise ValueError(f"composio_argument_type_invalid:{path}")

    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"composio_argument_enum_invalid:{path}")
    if "const" in schema and value != schema["const"]:
        raise ValueError(f"composio_argument_const_invalid:{path}")

    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            raise ValueError(f"composio_argument_too_short:{path}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            raise ValueError(f"composio_argument_too_long:{path}")
        pattern = schema.get("pattern")
        if pattern is not None and re.search(pattern, value) is None:
            raise ValueError(f"composio_argument_pattern_invalid:{path}")

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            raise ValueError(f"composio_argument_below_minimum:{path}")
        if "maximum" in schema and value > schema["maximum"]:
            raise ValueError(f"composio_argument_above_maximum:{path}")

    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            raise ValueError(f"composio_argument_array_too_short:{path}")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            raise ValueError(f"composio_argument_array_too_long:{path}")
        item_schema = schema.get("items")
        if isinstance(item_schema, Mapping):
            for index, item in enumerate(value):
                _validate_schema(item_schema, item, f"{path}[{index}]")

    if isinstance(value, Mapping):
        properties = schema.get("properties", {})
        required = schema.get("required", [])
        if not isinstance(properties, Mapping) or not isinstance(required, list):
            raise ValueError("composio_input_schema_invalid")
        missing = set(required) - set(value)
        if missing:
            raise ValueError(f"composio_required_argument_missing:{path}")
        unexpected = set(value) - set(properties)
        additional = schema.get("additionalProperties", False)
        if unexpected and additional is False:
            raise ValueError(f"composio_argument_not_allowlisted:{path}")
        if isinstance(additional, Mapping):
            for key in unexpected:
                _validate_schema(additional, value[key], f"{path}.{key}")
        for key, item in value.items():
            child_schema = properties.get(key)
            if isinstance(child_schema, Mapping):
                _validate_schema(child_schema, item, f"{path}.{key}")


@dataclass(frozen=True, slots=True)
class ComposioAction:
    action_key: str
    toolkit_slug: str
    tool_slug: str
    required_arguments: frozenset[str]
    allowed_arguments: frozenset[str]
    version: str = "latest"
    input_schema: Mapping[str, Any] | None = None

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
        if self.input_schema is not None:
            if self.input_schema.get("type") != "object":
                raise ValueError("composio_root_input_schema_must_be_object")
            properties = self.input_schema.get("properties", {})
            required = frozenset(self.input_schema.get("required", []))
            if not isinstance(properties, Mapping):
                raise ValueError("composio_input_schema_invalid")
            if set(properties) != set(self.allowed_arguments) or required != self.required_arguments:
                raise ValueError("composio_input_schema_does_not_match_allowlist")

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
        result = dict(arguments)
        if self.input_schema is not None:
            _validate_schema(self.input_schema, result)
        return result


class ComposioActionRegistry:
    """Immutable-by-convention mapping compiled from a reviewed server-side allowlist."""

    def __init__(self, actions: tuple[ComposioAction, ...] = ()) -> None:
        by_key = {action.action_key: action for action in actions}
        if len(by_key) != len(actions):
            raise ValueError("duplicate_composio_action_key")
        self._actions = by_key

    def resolve(
        self, action_key: str, arguments: Mapping[str, Any]
    ) -> tuple[ComposioAction, dict[str, Any]]:
        action = self._actions.get(action_key)
        if action is None:
            raise ValueError("composio_action_not_allowlisted")
        return action, action.validate_arguments(arguments)
