from __future__ import annotations

import json
import pytest

from integrations.composio.client import (
    ComposioClient,
    ComposioExecutionRejected,
    ComposioExecutionUncertain,
)
from integrations.composio.registry import ComposioAction, ComposioActionRegistry


class FakeResponse:
    def __init__(self, body: dict, status: int = 200) -> None:
        self.status = status
        self._body = json.dumps(body).encode()

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self._body


def test_composio_execute_uses_project_key_and_explicit_connection() -> None:
    seen = {}

    def opener(request, timeout):
        seen["url"] = request.full_url
        seen["headers"] = {key.lower(): value for key, value in request.header_items()}
        seen["body"] = json.loads(request.data.decode())
        seen["timeout"] = timeout
        return FakeResponse({"successful": True, "data": {"id": "provider-1"}, "log_id": "log-1"})

    client = ComposioClient("test-project-key", opener=opener)
    result = client.execute(
        tool_slug="GMAIL_CREATE_DRAFT",
        connected_account_id="ca_customer_123",
        user_id="org-123",
        arguments={"subject": "Draft", "body": "Not sent"},
    )

    assert result.http_status == 200
    assert result.body["successful"] is True
    assert seen["url"] == (
        "https://backend.composio.dev/api/v3.1/tools/execute/GMAIL_CREATE_DRAFT"
    )
    assert seen["headers"]["x-api-key"] == "test-project-key"
    assert seen["body"]["connected_account_id"] == "ca_customer_123"
    assert seen["body"]["user_id"] == "org-123"
    assert seen["body"]["version"] == "latest"
    assert seen["timeout"] == 20.0


def test_composio_timeout_is_uncertain_and_must_not_be_replayed() -> None:
    def opener(_request, **_kwargs):
        raise TimeoutError("private transport detail")

    client = ComposioClient("test-project-key", opener=opener)
    with pytest.raises(ComposioExecutionUncertain, match="transport_outcome_uncertain"):
        client.execute(
            tool_slug="GMAIL_CREATE_DRAFT",
            connected_account_id="ca_customer_123",
            user_id="org-123",
            arguments={"subject": "Draft"},
        )


def test_composio_4xx_is_rejected_without_leaking_response_body() -> None:
    from urllib.error import HTTPError
    from io import BytesIO

    def opener(_request, **_kwargs):
        raise HTTPError("url", 403, "forbidden", {}, BytesIO(b"private response"))

    client = ComposioClient("test-project-key", opener=opener)
    with pytest.raises(ComposioExecutionRejected) as caught:
        client.execute(
            tool_slug="GMAIL_CREATE_DRAFT",
            connected_account_id="ca_customer_123",
            user_id="org-123",
            arguments={"subject": "Draft"},
        )
    assert caught.value.code == "composio_request_rejected"
    assert "private response" not in str(caught.value)


def test_registry_fails_closed_on_unknown_action_or_extra_arguments() -> None:
    registry = ComposioActionRegistry((
        ComposioAction(
            action_key="documents.create_draft",
            toolkit_slug="gmail",
            tool_slug="GMAIL_CREATE_DRAFT",
            required_arguments=frozenset({"subject", "body"}),
            allowed_arguments=frozenset({"subject", "body"}),
        ),
    ))
    action, arguments = registry.resolve(
        "documents.create_draft", {"subject": "Test", "body": "Draft only"}
    )
    assert action.tool_slug == "GMAIL_CREATE_DRAFT"
    assert arguments["body"] == "Draft only"

    with pytest.raises(ValueError, match="not_allowlisted"):
        registry.resolve("arbitrary.send", {"subject": "x"})
    with pytest.raises(ValueError, match="argument_not_allowlisted"):
        registry.resolve(
            "documents.create_draft", {"subject": "Test", "body": "x", "to": "person@example.test"}
        )


def test_registry_requires_exact_slug_and_complete_schema() -> None:
    with pytest.raises(ValueError, match="tool_slug_invalid"):
        ComposioAction(
            action_key="documents.send",
            toolkit_slug="gmail",
            tool_slug="GMAIL MAYBE SEND",
            required_arguments=frozenset(),
            allowed_arguments=frozenset(),
        )

    registry = ComposioActionRegistry((
        ComposioAction(
            action_key="documents.create_draft",
            toolkit_slug="gmail",
            tool_slug="GMAIL_CREATE_DRAFT",
            required_arguments=frozenset({"subject"}),
            allowed_arguments=frozenset({"subject"}),
        ),
    ))
    with pytest.raises(ValueError, match="required_argument_missing"):
        registry.resolve("documents.create_draft", {})



def test_registry_applies_nested_composio_json_schema() -> None:
    schema = {
        "type": "object",
        "required": ["query", "numResults"],
        "properties": {
            "query": {"type": "string", "minLength": 1, "maxLength": 120},
            "numResults": {"type": "integer", "minimum": 1, "maximum": 20},
            "contents": {
                "type": "object",
                "properties": {
                    "text": {"type": "boolean"},
                },
                "additionalProperties": False,
            },
        },
        "additionalProperties": False,
    }
    registry = ComposioActionRegistry((
        ComposioAction(
            action_key="opportunity.discovery.search",
            toolkit_slug="exa",
            tool_slug="EXA_SEARCH",
            required_arguments=frozenset({"query", "numResults"}),
            allowed_arguments=frozenset({"query", "numResults", "contents"}),
            input_schema=schema,
        ),
    ))
    action, validated = registry.resolve(
        "opportunity.discovery.search",
        {"query": "Alberta community infrastructure grant 2027", "numResults": 10,
         "contents": {"text": True}},
    )
    assert action.tool_slug == "EXA_SEARCH"
    assert validated["numResults"] == 10

    with pytest.raises(ValueError, match="type_invalid"):
        registry.resolve(
            "opportunity.discovery.search",
            {"query": "funding", "numResults": "10"},
        )
    with pytest.raises(ValueError, match="not_allowlisted"):
        registry.resolve(
            "opportunity.discovery.search",
            {"query": "funding", "numResults": 10, "send_email": True},
        )
    with pytest.raises(ValueError, match="too_long"):
        registry.resolve(
            "opportunity.discovery.search",
            {"query": "x" * 121, "numResults": 10},
        )
