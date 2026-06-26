"""Async client for the Legrand cloud API.

Python port of homebridge-legrand-radiant's ``legrandAuth.ts`` and
``legrandCloudApi.ts``. Handles Azure AD B2C OAuth2 (PKCE) authentication and the
Legrand "developer" cloud API used by the Smart Lights / Ambient iOS app.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import random
import re
import secrets
import time
import urllib.parse
import uuid
from typing import Any

import aiohttp

from .const import (
    API_BASE_URL,
    API_USER_AGENT,
    AUTH_BASE_URL,
    AUTH_POLICY,
    AUTH_USER_AGENT,
    AUTHORIZE_URL,
    CLIENT_ID,
    CONFIRMED_URL,
    REDIRECT_URI,
    SCOPES,
    SELF_ASSERTED_URL,
    SUBSCRIPTION_KEY,
    TOKEN_URL,
)

_LOGGER = logging.getLogger(__name__)

_CSRF_INPUT_RE = re.compile(r'name="csrf_token"[^>]*value="([^"]+)"')
_TX_RE = re.compile(r"StateProperties=([^\"&]+)")
_CODE_RE = re.compile(r"code=([^&\"'\s]+)")

# Request retry policy for transient failures (network, 429, 5xx).
MAX_RETRIES = 2  # i.e. up to 3 total attempts
BACKOFF_BASE = 0.5
BACKOFF_CAP = 8.0


class LegrandError(Exception):
    """Base error for the Legrand client."""


class CannotConnect(LegrandError):
    """Raised when the API cannot be reached."""


class InvalidAuth(LegrandError):
    """Raised when authentication fails (bad credentials / flow)."""


class DeviceUnavailable(LegrandError):
    """Raised when a device is disconnected/disabled (API 404)."""


def _b64url(data: bytes) -> str:
    """URL-safe base64 without padding (RFC 7636 / Node base64url)."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


class LegrandAuth:
    """Handles Azure AD B2C authentication and access-token lifecycle."""

    def __init__(
        self,
        email: str,
        password: str,
        refresh_token: str | None = None,
    ) -> None:
        self._email = email
        self._password = password
        self._access_token: str | None = None
        self._refresh_token: str | None = refresh_token
        self._token_expiry: float = 0.0

    @property
    def refresh_token(self) -> str | None:
        """Return the current refresh token (for persistence)."""
        return self._refresh_token

    async def async_get_access_token(self) -> str:
        """Return a valid access token, refreshing or re-authenticating as needed."""
        # Reuse cached token (60s safety buffer), mirroring the TS client.
        if self._access_token and time.time() < self._token_expiry - 60:
            return self._access_token

        if self._refresh_token:
            try:
                await self._refresh()
                return self._access_token  # type: ignore[return-value]
            except LegrandError as err:
                _LOGGER.warning("Token refresh failed, re-authenticating: %s", err)

        await self._authenticate()
        return self._access_token  # type: ignore[return-value]

    # -- OAuth flow -------------------------------------------------------

    async def _authenticate(self) -> None:
        """Run the full B2C sign-in flow and obtain tokens."""
        if not self._email or not self._password:
            raise InvalidAuth("Email and password are required")

        _LOGGER.debug("Authenticating with Legrand cloud (full B2C flow)")

        verifier = _b64url(secrets.token_bytes(32))
        challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
        state = uuid.uuid4().hex.upper()

        # A dedicated cookie jar is required: the B2C flow depends on the
        # x-ms-cpim-* session cookies set across the authorize/SelfAsserted/
        # confirmed requests, which must not mix with other sessions.
        # quote_cookie=False is essential: Azure's cookies (e.g. the
        # "x-ms-cpim-cache|..." cookie and base64 values) must be sent back
        # verbatim, not re-quoted, or B2C rejects the transaction.
        jar = aiohttp.CookieJar(quote_cookie=False)
        async with aiohttp.ClientSession(cookie_jar=jar) as session:
            csrf, tx = await self._start_authorization(session, challenge, state)
            if not csrf or not tx:
                raise InvalidAuth("Could not obtain CSRF token / transaction id")

            await self._submit_credentials(session, csrf, tx)
            code = await self._confirm_and_get_code(session, csrf, tx)
            tokens = await self._exchange_code(session, code, verifier)

        self._store_tokens(tokens)
        _LOGGER.debug("Authentication successful")

    async def _start_authorization(
        self, session: aiohttp.ClientSession, challenge: str, state: str
    ) -> tuple[str, str]:
        """Step 1: hit /authorize, scrape CSRF token and transaction id."""
        params = {
            "client_id": CLIENT_ID,
            "redirect_uri": REDIRECT_URI,
            "response_type": "code",
            "scope": SCOPES,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "prompt": "login",
        }
        headers = {
            "Accept": "text/html,application/xhtml+xml",
            "User-Agent": AUTH_USER_AGENT,
        }
        try:
            async with session.get(
                AUTHORIZE_URL, params=params, headers=headers
            ) as resp:
                body = await resp.text()
        except aiohttp.ClientError as err:
            raise CannotConnect(f"Authorize request failed: {err}") from err

        tx_match = _TX_RE.search(body)
        tx = f"StateProperties={tx_match.group(1)}" if tx_match else ""

        csrf_match = _CSRF_INPUT_RE.search(body)
        csrf = csrf_match.group(1) if csrf_match else ""
        if not csrf:
            # Fall back to the csrf cookie, as the TS client does.
            for cookie in session.cookie_jar:
                if cookie.key == "x-ms-cpim-csrf":
                    csrf = cookie.value
                    break

        return csrf, tx

    async def _submit_credentials(
        self, session: aiohttp.ClientSession, csrf: str, tx: str
    ) -> None:
        """Step 2: POST credentials to the SelfAsserted endpoint."""
        data = {
            "request_type": "RESPONSE",
            "logonIdentifier": self._email,
            "password": self._password,
        }
        headers = {
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "Accept": "application/json",
            "X-Requested-With": "XMLHttpRequest",
            "X-CSRF-TOKEN": csrf,
            "User-Agent": AUTH_USER_AGENT,
            "Origin": AUTH_BASE_URL,
            "Referer": AUTHORIZE_URL,
        }
        url = f"{SELF_ASSERTED_URL}?{tx}&p={AUTH_POLICY}"
        try:
            async with session.post(url, data=data, headers=headers) as resp:
                text = await resp.text()
                status = resp.status
        except aiohttp.ClientError as err:
            raise CannotConnect(f"Credential submission failed: {err}") from err

        if status != 200:
            raise InvalidAuth(f"Credential submission failed: HTTP {status} {text}")

        # SelfAsserted returns JSON; a non-"200" status field signals bad creds.
        try:
            import json

            payload = json.loads(text)
        except ValueError:
            return  # Non-JSON response is acceptable.

        if str(payload.get("status")) == "400" or payload.get("message"):
            raise InvalidAuth(
                f"Login failed: {payload.get('message', 'Invalid credentials')}"
            )

    async def _confirm_and_get_code(
        self, session: aiohttp.ClientSession, csrf: str, tx: str
    ) -> str:
        """Step 3: call /confirmed and extract the authorization code."""
        headers = {
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "X-Requested-With": "XMLHttpRequest",
            "X-CSRF-TOKEN": csrf,
            "User-Agent": AUTH_USER_AGENT,
            "Referer": AUTHORIZE_URL,
        }
        url = f"{CONFIRMED_URL}?{tx}&p={AUTH_POLICY}"
        # Must NOT follow the redirect: it targets a custom (non-HTTP) scheme,
        # and the auth code lives in the Location header.
        try:
            async with session.get(
                url, headers=headers, allow_redirects=False
            ) as resp:
                location = resp.headers.get("Location", "")
                body = await resp.text()
        except aiohttp.ClientError as err:
            raise CannotConnect(f"Confirmation request failed: {err}") from err

        if location:
            match = _CODE_RE.search(location)
            if match:
                return urllib.parse.unquote(match.group(1))

        match = _CODE_RE.search(body)
        if match:
            return urllib.parse.unquote(match.group(1))

        raise InvalidAuth("Could not obtain authorization code from confirmation")

    async def _exchange_code(
        self, session: aiohttp.ClientSession, code: str, verifier: str
    ) -> dict[str, Any]:
        """Step 4: exchange the authorization code for tokens."""
        data = {
            "grant_type": "authorization_code",
            "client_id": CLIENT_ID,
            "code": code,
            "redirect_uri": REDIRECT_URI,
            "code_verifier": verifier,
            "scope": SCOPES,
        }
        return await self._post_token(session, data)

    async def _refresh(self) -> None:
        """Refresh the access token using the stored refresh token."""
        if not self._refresh_token:
            raise InvalidAuth("No refresh token available")

        _LOGGER.debug("Refreshing access token")
        data = {
            "grant_type": "refresh_token",
            "refresh_token": self._refresh_token,
            "client_id": CLIENT_ID,
            "scope": SCOPES,
        }
        async with aiohttp.ClientSession() as session:
            tokens = await self._post_token(session, data)
        self._store_tokens(tokens)

    async def _post_token(
        self, session: aiohttp.ClientSession, data: dict[str, str]
    ) -> dict[str, Any]:
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "User-Agent": AUTH_USER_AGENT,
        }
        try:
            async with session.post(TOKEN_URL, data=data, headers=headers) as resp:
                text = await resp.text()
                status = resp.status
        except aiohttp.ClientError as err:
            raise CannotConnect(f"Token request failed: {err}") from err

        if status != 200:
            raise InvalidAuth(f"Token request failed: HTTP {status} {text}")
        try:
            import json

            return json.loads(text)
        except ValueError as err:
            raise InvalidAuth("Invalid token response") from err

    def invalidate(self) -> None:
        """Discard the cached access token, forcing a refresh/re-auth next time.

        Keeps the refresh token, so the next ``async_get_access_token`` tries a
        refresh first and only falls back to the full B2C login if that fails.
        """
        self._access_token = None
        self._token_expiry = 0.0

    def _store_tokens(self, tokens: dict[str, Any]) -> None:
        self._access_token = tokens["access_token"]
        if tokens.get("refresh_token"):
            self._refresh_token = tokens["refresh_token"]
        self._token_expiry = time.time() + float(tokens.get("expires_in", 3600))


class LegrandCloudApi:
    """Thin client over the Legrand developer cloud API."""

    def __init__(self, auth: LegrandAuth, session: aiohttp.ClientSession) -> None:
        self._auth = auth
        self._session = session

    async def _request(
        self, method: str, url: str, json_body: dict[str, Any] | None = None
    ) -> Any:
        transient = 0  # network / 429 / 5xx attempts consumed
        auth_retried = False  # whether we've already forced a re-auth

        while True:
            token = await self._auth.async_get_access_token()
            headers = {
                "Content-Type": "application/json",
                "Accept": "*/*",
                "User-Agent": API_USER_AGENT,
                "Ocp-Apim-Subscription-Key": SUBSCRIPTION_KEY,
                "Authorization": f"Bearer {token}",
                "Accept-Language": "en-US;q=1.0",
            }

            try:
                async with self._session.request(
                    method, url, json=json_body, headers=headers
                ) as resp:
                    status = resp.status
                    retry_after = resp.headers.get("Retry-After")
                    text = await resp.text()
            except aiohttp.ClientError as err:
                transient += 1
                if transient > MAX_RETRIES:
                    raise CannotConnect(f"Request failed: {err}") from err
                await self._backoff(transient)
                continue

            if status == 404:
                # e.g. 404103: "The device is disconnected or disabled".
                raise DeviceUnavailable(f"HTTP 404: {text}")

            if status in (401, 403):
                # A token rejected mid-life: re-authenticate once and retry
                # before surfacing this as a reauth-triggering failure.
                if not auth_retried:
                    auth_retried = True
                    self._auth.invalidate()
                    continue
                raise InvalidAuth(f"HTTP {status}: {text}")

            if status == 429 or status >= 500:
                transient += 1
                if transient > MAX_RETRIES:
                    raise CannotConnect(f"HTTP {status} after retries: {text}")
                await self._backoff(transient, retry_after)
                continue

            if status < 200 or status >= 300:
                raise CannotConnect(f"HTTP {status}: {text}")

            if not text:
                return {}
            import json

            return json.loads(text)

    @staticmethod
    async def _backoff(attempt: int, retry_after: str | None = None) -> None:
        """Sleep before a retry: honor Retry-After, else exponential + jitter."""
        if retry_after and retry_after.isdigit():
            delay = float(retry_after)
        else:
            delay = min(BACKOFF_CAP, BACKOFF_BASE * 2 ** (attempt - 1))
            delay += random.uniform(0, 0.3)
        await asyncio.sleep(delay)

    async def async_get_plants(self) -> list[dict[str, Any]]:
        """List the user's homes (plants)."""
        url = f"{API_BASE_URL}/servicecatalog/api/v3.0/plants"
        result = await self._request("GET", url)
        return result if isinstance(result, list) else []

    async def async_get_modules(self, plant_id: str) -> list[dict[str, Any]]:
        """List devices (modules) for a plant."""
        url = f"{API_BASE_URL}/servicecatalog/api/v3.0/plants/{plant_id}/modules"
        result = await self._request("GET", url)
        return result if isinstance(result, list) else []

    async def async_discover(self) -> list[dict[str, Any]]:
        """Discover every device across all plants, tagging each with its plant id."""
        modules: list[dict[str, Any]] = []
        for plant in await self.async_get_plants():
            plant_id = plant.get("id")
            for module in await self.async_get_modules(plant_id):
                module.setdefault("plantId", plant_id)
                modules.append(module)
        return modules

    async def async_get_state(self, device_id: str) -> dict[str, Any] | None:
        """Get real-time device state via the getState command.

        Returns ``{"on": bool, "brightness": int | None}`` or ``None``.
        """
        url = (
            f"{API_BASE_URL}/devicemanagement/api/v2.0/modules/{device_id}"
            "/commands/getState"
        )
        body = {"timeout": 10, "command": {"correlationID": str(uuid.uuid4())}}
        result = await self._request("POST", url, body)
        payload = result.get("payload") if isinstance(result, dict) else None
        if not payload:
            return None
        level = payload.get("level")
        return {
            "on": payload.get("state") == "on",
            "brightness": level if isinstance(level, int) else None,
        }

    async def async_set_state(self, device_id: str, on: bool) -> None:
        """Turn a device on or off."""
        await self._send_command(device_id, {"state": "on" if on else "off"})

    async def async_set_brightness(self, device_id: str, level: int) -> None:
        """Set a dimmer level (0-100). 0 turns the device off."""
        level = max(0, min(100, round(level)))
        command: dict[str, Any] = {
            "state": "on" if level > 0 else "off",
            "level": level,
        }
        await self._send_command(device_id, command)

    async def _send_command(self, device_id: str, command: dict[str, Any]) -> None:
        command["correlationID"] = str(uuid.uuid4())
        url = (
            f"{API_BASE_URL}/devicemanagement/api/v2.0/modules/{device_id}"
            "/commands/setState"
        )
        await self._request("POST", url, {"command": command, "timeout": 10})
