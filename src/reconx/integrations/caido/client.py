"""Caido GraphQL API client.

Caido exposes a GraphQL API (default http://127.0.0.1:8080/graphql) protected
by a personal access token.

Limitations (real, not simulated):
  * The Caido GraphQL schema changes between releases. RECONX uses a minimal
    query and does not depend on project-specific types.
  * A live Caido instance was not available while this code was written, so
    only request/response handling is covered by automated tests.
  * RECONX never changes proxy settings or sends traffic through the proxy
    automatically. Use the URL export for manual testing.
"""

from __future__ import annotations

import httpx

from reconx.utils.redact import redact_text


class CaidoError(Exception):
    pass


class CaidoClient:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8080",
        token: str = "",
        timeout: float = 10.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    @property
    def graphql_url(self) -> str:
        if self.base_url.endswith("/graphql"):
            return self.base_url
        return f"{self.base_url}/graphql"

    def query(self, query: str, variables: dict | None = None) -> dict:
        if not self.token:
            raise CaidoError("CAIDO_TOKEN is not set")
        headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(
                    self.graphql_url,
                    json={"query": query, "variables": variables or {}},
                    headers=headers,
                )
        except httpx.HTTPError as exc:
            raise CaidoError(f"request failed: {redact_text(str(exc))}") from exc
        if response.status_code >= 400:
            raise CaidoError(f"Caido returned HTTP {response.status_code}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise CaidoError("Caido returned a non-JSON reply") from exc
        if payload.get("errors"):
            raise CaidoError(f"GraphQL error: {str(payload['errors'])[:200]}")
        return payload.get("data") or {}

    def health(self) -> dict:
        if not self.token:
            return {"ok": False, "detail": "CAIDO_TOKEN is not set"}
        try:
            data = self.query("query { __typename }")
        except CaidoError as exc:
            return {"ok": False, "detail": str(exc)}
        if not data:
            return {"ok": False, "detail": "empty GraphQL reply"}
        return {"ok": True, "detail": "connected"}

    def project_info(self) -> dict:
        try:
            return self.query("query { currentProject { id name } }")
        except CaidoError:
            return {}
