"""Client for the HTTP API of the PC Control Windows app."""

from dataclasses import dataclass
from http import HTTPStatus
from typing import Any

import aiohttp
from yarl import URL

from .const import PcAction

APP_ID = "ha-pc-control"
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=4)


class PcControlError(Exception):
    """Base error for the PC Control app."""


class CannotConnectError(PcControlError):
    """The app could not be reached, or something else answered."""


class InvalidTokenError(PcControlError):
    """The app rejected the access token."""


class ActionRejectedError(PcControlError):
    """The app refused to carry out an action."""


@dataclass(frozen=True, slots=True)
class PcInfo:
    """Health response of the app."""

    instance_id: str
    hostname: str
    version: str
    mac_address: str | None
    allowed_actions: frozenset[PcAction]


class PcControlClient:
    """Talk to the Windows app."""

    def __init__(
        self, session: aiohttp.ClientSession, host: str, port: int, token: str
    ) -> None:
        """Initialize the client."""
        self._session = session
        self._host = host
        self._port = port
        self._headers = {"Authorization": f"Bearer {token}"}

    async def async_get_info(self) -> PcInfo:
        """Return the health information of the app."""
        data = await self._async_request("GET", "status")
        known_actions = {action.value for action in PcAction}
        try:
            return PcInfo(
                instance_id=data["instance_id"],
                hostname=data["hostname"],
                version=data["version"],
                mac_address=data.get("mac_address"),
                allowed_actions=frozenset(
                    PcAction(action)
                    for action in data["allowed_actions"]
                    if action in known_actions
                ),
            )
        except (KeyError, TypeError) as err:
            raise CannotConnectError("Unexpected response from the PC") from err

    async def async_execute(self, action: PcAction) -> None:
        """Ask the app to carry out an action."""
        await self._async_request("POST", f"actions/{action.value}")

    async def _async_request(self, method: str, path: str) -> dict[str, Any]:
        """Send a request and return the JSON object in the response."""
        try:
            url = URL.build(
                scheme="http",
                host=self._host,
                port=self._port,
                path=f"/api/v1/{path}",
            )
            async with self._session.request(
                method,
                url,
                headers=self._headers,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
            ) as response:
                data = await response.json()
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise CannotConnectError(str(err) or type(err).__name__) from err

        if not isinstance(data, dict) or data.get("app") != APP_ID:
            raise CannotConnectError("The PC Control app is not at this address")
        if response.status == HTTPStatus.UNAUTHORIZED:
            raise InvalidTokenError("The access token was rejected")
        if response.status >= HTTPStatus.BAD_REQUEST:
            raise ActionRejectedError(
                data.get("message") or f"HTTP status {response.status}"
            )
        return data
