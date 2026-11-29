"""Microsoft 365 / Outlook integration. Draft-only until separately authorized."""

from integrations.microsoft365.drafts import (
    ApprovedEmailTemplate,
    EmailDraftError,
    EmailDraftInProgress,
    EmailDraftReconciliationRequired,
    EmailDraftResult,
    OutlookDraftService,
)
from integrations.microsoft365.entra import EntraClientCredentialTokenProvider
from integrations.microsoft365.graph_mail import (
    GraphDraft,
    GraphMailError,
    GraphMailHTTPError,
    MicrosoftGraphDraftClient,
)
from integrations.microsoft365.postgres import PostgresEmailGovernanceRepository

__all__ = [
    "ApprovedEmailTemplate",
    "EmailDraftError",
    "EmailDraftInProgress",
    "EmailDraftReconciliationRequired",
    "EmailDraftResult",
    "EntraClientCredentialTokenProvider",
    "GraphDraft",
    "GraphMailError",
    "GraphMailHTTPError",
    "MicrosoftGraphDraftClient",
    "OutlookDraftService",
    "PostgresEmailGovernanceRepository",
]
