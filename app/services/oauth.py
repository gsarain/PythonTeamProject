"""STUB: Gmail / Outlook OAuth sign-in.

Not implemented. Planned shape:
  1. GET /auth/oauth/{provider}/start  -> redirect to the provider's consent URL
     (state + PKCE verifier stored server-side).
  2. GET /auth/oauth/{provider}/callback -> exchange code for tokens, fetch the
     verified email, find-or-create the User (password_hash stays NULL), issue our JWT.
Provider tokens must be stored encrypted at rest and never written to AuditLog,
prompts, or application logs. Client IDs/secrets come from env, not code.
"""

from enum import StrEnum
from typing import Protocol


class OAuthProvider(StrEnum):
    GOOGLE = "google"
    MICROSOFT = "microsoft"


class OAuthClient(Protocol):
    def authorization_url(self, state: str, code_challenge: str) -> str: ...

    def exchange_code(self, code: str, code_verifier: str) -> str:
        """Return the provider-verified email address."""
        ...
