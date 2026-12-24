"""Shared API key authentication middleware for ai-service (FastAPI)."""
from __future__ import annotations

import hmac
import os
from fastapi import Header, HTTPException, status


def _verify_key(provided: str | None, expected: str, header_label: str) -> None:
    if not expected:
        if os.environ.get("NODE_ENV") == "production" and os.environ.get("ALLOW_UNAUTH_LOCAL") != "true":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"{header_label} key is not configured",
            )
        return

    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing x-api-key",
        )


async def require_backend_api_key(x_api_key: str | None = Header(default=None, alias="x-api-key")) -> None:
    expected = os.environ.get("BACKEND_API_KEY", "")
    _verify_key(x_api_key, expected, "BACKEND_API_KEY")


async def require_langgraph_api_key(x_api_key: str | None = Header(default=None, alias="x-api-key")) -> None:
    expected = os.environ.get("LANGGRAPH_WEBHOOK_KEY") or os.environ.get("BACKEND_API_KEY", "")
    _verify_key(x_api_key, expected, "LANGGRAPH_WEBHOOK_KEY")
