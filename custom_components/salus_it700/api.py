"""Async client for the Salus Open API (read-only, EU Data Act)."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

import aiohttp

TOKEN_KEYS = ("access_token", "token", "id_token", "bearer_token", "jwt")
PAGE_LIMIT = 1000
TIMEOUT = aiohttp.ClientTimeout(total=30)


class SalusError(Exception):
    """Base error."""


class SalusAuthError(SalusError):
    """Wrong credentials or the account is locked."""


class SalusRateLimitError(SalusError):
    """HTTP 429: too many requests (the API allows about 100 per hour)."""


class SalusConnectionError(SalusError):
    """Network problem or an unexpected answer."""


def _find_token(obj: Any) -> str | None:
    if isinstance(obj, dict):
        for key in TOKEN_KEYS:
            val = obj.get(key)
            if isinstance(val, str) and len(val) > 20:
                return val
        for val in obj.values():
            found = _find_token(val)
            if found:
                return found
    elif isinstance(obj, list):
        for val in obj:
            found = _find_token(val)
            if found:
                return found
    return None


def _fmt(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class SalusApi:
    """Logs in once, reuses the token, logs in again on a 401."""

    def __init__(self, session: aiohttp.ClientSession, base_url: str, email: str, password: str) -> None:
        self._session = session
        self._base = base_url.rstrip("/")
        self._email = email
        self._password = password
        self._token: str | None = None
        self.requests = 0  # counted for diagnostics

    async def login(self) -> None:
        data = await self._request("POST", "/login", json={"email": self._email, "password": self._password}, auth=False)
        token = _find_token(data)
        if not token:
            raise SalusAuthError("login answer contained no token")
        self._token = token

    async def history(self, device_code: str, start: datetime, end: datetime) -> dict:
        """All pages of history for one device, merged per property."""
        if self._token is None:
            await self.login()
        merged: dict | None = None
        for page in range(20):
            params = {"start_date": _fmt(start), "end_date": _fmt(end), "page": page,
                      "limit": PAGE_LIMIT, "order": "asc"}
            try:
                data = await self._request("GET", f"/premium-lite/history/{device_code}", params=params)
            except SalusAuthError:
                # token expired: log in again once, then retry this page
                await self.login()
                data = await self._request("GET", f"/premium-lite/history/{device_code}", params=params)
            props = data.get("properties") or {}
            count = sum(len(b.get("records") or []) for b in props.values() if isinstance(b, dict))
            if merged is None:
                merged = data
            else:
                for key, block in props.items():
                    if isinstance(block, dict):
                        merged.setdefault("properties", {}).setdefault(key, {"records": []})["records"] += block.get("records") or []
            if count < PAGE_LIMIT:
                break
        return merged or {"properties": {}}

    async def _request(self, method: str, path: str, *, auth: bool = True, **kwargs) -> dict:
        headers = {"Accept": "application/json"}
        if auth and self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        self.requests += 1
        try:
            async with self._session.request(method, f"{self._base}{path}", headers=headers,
                                             timeout=TIMEOUT, **kwargs) as resp:
                if resp.status in (401, 403):
                    raise SalusAuthError(f"HTTP {resp.status}")
                if resp.status == 429:
                    raise SalusRateLimitError("HTTP 429")
                if resp.status >= 400:
                    raise SalusConnectionError(f"HTTP {resp.status}")
                data = await resp.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
            raise SalusConnectionError(str(err) or type(err).__name__) from err
        if not isinstance(data, dict):
            raise SalusConnectionError("unexpected answer")
        return data
