"""Async client for the Synology DSM Web API.

DSM's API is discovery-driven: SYNO.API.Info tells you the CGI path and the
min/max version for every API, then you log in via SYNO.API.Auth to get a
session id (`sid`) that you pass on every subsequent call. This client:

  * discovers API paths/versions lazily and caches them,
  * logs in with stored credentials (the server's own config — the MCP client
    never sees them) and caches the sid,
  * transparently re-authenticates once if the session expires.

2FA note: a headless service can't type a rotating OTP. Either disable 2FA on
the dedicated service account, or enroll a trusted device once and pass its
token via DSM_DEVICE_ID (see README).
"""
from __future__ import annotations

import json
from typing import Any, Optional

import httpx

# DSM error codes that mean "session is no longer valid" -> re-login and retry.
_SESSION_ERRORS = {105, 106, 107, 119}

# Human-readable hints for common auth failures.
_AUTH_ERRORS = {
    400: "No such account or incorrect password.",
    401: "Account disabled.",
    402: "Permission denied.",
    403: "2FA (OTP) code required — disable 2FA on the service account or set DSM_DEVICE_ID.",
    404: "2FA (OTP) code is incorrect.",
    406: "Enforce 2FA authentication is enabled for this account.",
}


class DSMError(RuntimeError):
    pass


class DSM:
    def __init__(
        self,
        base_url: str,
        account: str,
        password: str,
        otp_code: str = "",
        device_id: str = "",
        verify_ssl: bool = True,
    ) -> None:
        self.base = base_url.rstrip("/")
        self.account = account
        self.password = password
        self.otp_code = otp_code
        self.device_id = device_id
        self.verify_ssl = verify_ssl
        self._sid: Optional[str] = None
        self._apis: dict[str, dict] = {}  # api name -> {path, minVersion, maxVersion}

    # --- low-level HTTP ------------------------------------------------------
    async def _raw_get(self, path: str, params: dict) -> dict:
        url = f"{self.base}/webapi/{path}"
        async with httpx.AsyncClient(timeout=30.0, verify=self.verify_ssl) as c:
            r = await c.get(url, params=params)
            r.raise_for_status()
            return r.json()

    # --- discovery -----------------------------------------------------------
    async def _discover(self, apis: list[str]) -> None:
        need = [a for a in apis if a not in self._apis]
        if not need:
            return
        data = await self._raw_get(
            "query.cgi",
            {
                "api": "SYNO.API.Info",
                "version": 1,
                "method": "query",
                "query": ",".join(need),
            },
        )
        if not data.get("success"):
            raise DSMError(f"API discovery failed: {data.get('error')}")
        self._apis.update(data.get("data", {}))

    def _resolve(self, api: str, version: Optional[int]) -> tuple[str, int]:
        info = self._apis.get(api)
        if not info:
            raise DSMError(f"API '{api}' not available on this DSM.")
        path = info.get("path", "entry.cgi")
        ver = version if version is not None else info.get("maxVersion", 1)
        return path, ver

    # --- auth ----------------------------------------------------------------
    async def login(self) -> str:
        await self._discover(["SYNO.API.Auth"])
        path, ver = self._resolve("SYNO.API.Auth", None)
        params = {
            "api": "SYNO.API.Auth",
            "version": min(ver, 7),
            "method": "login",
            "account": self.account,
            "passwd": self.password,
            "session": "DSM",
            "format": "sid",
        }
        if self.otp_code:
            params["otp_code"] = self.otp_code
        if self.device_id:
            params["device_id"] = self.device_id
        data = await self._raw_get(path, params)
        if not data.get("success"):
            code = (data.get("error") or {}).get("code")
            hint = _AUTH_ERRORS.get(code, f"error code {code}")
            raise DSMError(f"DSM login failed: {hint}")
        self._sid = data["data"]["sid"]
        return self._sid

    async def logout(self) -> None:
        if not self._sid:
            return
        try:
            path, ver = self._resolve("SYNO.API.Auth", None)
            await self._raw_get(
                path,
                {
                    "api": "SYNO.API.Auth",
                    "version": min(ver, 7),
                    "method": "logout",
                    "session": "DSM",
                    "_sid": self._sid,
                },
            )
        finally:
            self._sid = None

    # --- generic call --------------------------------------------------------
    async def call(
        self,
        api: str,
        method: str,
        version: Optional[int] = None,
        params: Optional[dict] = None,
        _retry: bool = True,
    ) -> Any:
        """Call any DSM API method. Handles discovery, auth, and one automatic
        re-login if the session has expired. Returns the `data` payload."""
        await self._discover([api])
        if self._sid is None:
            await self.login()
        path, ver = self._resolve(api, version)
        q = {"api": api, "version": ver, "method": method, "_sid": self._sid}
        for k, v in (params or {}).items():
            # DSM expects JSON-encoded arrays/objects as string params.
            q[k] = json.dumps(v) if isinstance(v, (list, dict, bool)) else v
        data = await self._raw_get(path, q)
        if not data.get("success"):
            code = (data.get("error") or {}).get("code")
            if code in _SESSION_ERRORS and _retry:
                self._sid = None
                await self.login()
                return await self.call(api, method, version, params, _retry=False)
            raise DSMError(f"{api}.{method} failed: error code {code}")
        return data.get("data", {})

    async def ping(self) -> bool:
        try:
            await self._discover(["SYNO.API.Auth"])
            if self._sid is None:
                await self.login()
            return True
        except Exception:
            return False
