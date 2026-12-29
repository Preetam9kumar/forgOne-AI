from __future__ import annotations

from typing import Any

from fastapi import Header, HTTPException, status

from app.config import settings


def get_admin_auth(
    x_api_key: str | None = Header(None, alias="X-API-KEY"),
) -> dict[str, Any]:
    auth_mode = settings.auth_mode.lower()
    if auth_mode == "none":
        return {"mode": "none"}

    if auth_mode == "api_key":
        if not settings.ingest_api_key:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="INGEST_API_KEY must be set when auth_mode=api_key.",
            )
        if x_api_key != settings.ingest_api_key:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing X-API-KEY header.",
            )
        return {"mode": "api_key"}

    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail=f"Unsupported auth_mode: {settings.auth_mode}. Expected 'none' or 'api_key'.",
    )
