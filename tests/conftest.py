"""Fixtures for the PC Control tests."""

from collections.abc import Generator
from dataclasses import dataclass, field
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from custom_components.pc_control.const import (
    CONF_INSTANCE_ID,
    CONF_OFF_SECONDS,
    CONF_POWER_THRESHOLD,
    CONF_START_METHOD,
    DOMAIN,
    StartMethod,
)
from homeassistant.const import CONF_HOST, CONF_MAC, CONF_PORT, CONF_TOKEN
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

HOST = "192.0.2.10"
PORT = 8723
TOKEN = "secret"
MAC = "01:23:45:67:89:ab"
BASE_URL = f"http://{HOST}:{PORT}/api/v1"
CONNECTION = {CONF_HOST: HOST, CONF_PORT: PORT, CONF_TOKEN: TOKEN}
OPTIONS = {
    CONF_MAC: MAC,
    CONF_START_METHOD: StartMethod.WAKE_ON_LAN.value,
    CONF_OFF_SECONDS: 10,
    CONF_POWER_THRESHOLD: 15,
}
STATUS = {
    "app": "ha-pc-control",
    "version": "1.0.0",
    "instance_id": "instance-1",
    "hostname": "DESKTOP",
    "mac_address": MAC,
    "allowed_actions": ["shutdown", "hibernate", "restart"],
}


@dataclass
class FakePc:
    """Controls how the PC behaves on the network."""

    aioclient: AiohttpClientMocker
    ping: bool = True
    status: dict[str, Any] = field(default_factory=lambda: dict(STATUS))

    def set(self, *, app: bool, ping: bool | None = None, http_status: int = 200):
        """Change whether the app and the PC answer."""
        self.ping = app if ping is None else ping
        self.aioclient.clear_requests()
        if not app:
            self.aioclient.get(f"{BASE_URL}/status", exc=TimeoutError())
            return
        self.aioclient.get(f"{BASE_URL}/status", json=self.status, status=http_status)
        for action in ("shutdown", "hibernate", "sleep", "restart"):
            self.aioclient.post(
                f"{BASE_URL}/actions/{action}",
                json={"app": "ha-pc-control"},
                status=202,
            )

    @property
    def actions(self) -> list[str]:
        """Return the actions that were requested."""
        return [
            call[1].path.rsplit("/", 1)[-1]
            for call in self.aioclient.mock_calls
            if call[0].upper() == "POST"
        ]


@pytest.fixture
def pc(aioclient_mock: AiohttpClientMocker) -> Generator[FakePc]:
    """Return a PC that is on."""
    fake = FakePc(aioclient_mock)
    fake.set(app=True)

    async def is_alive(_: object) -> bool:
        return fake.ping

    with patch("custom_components.pc_control.network.Pinger.async_is_alive", is_alive):
        yield fake


@pytest.fixture
def magic_packet() -> Generator[MagicMock]:
    """Catch Wake-on-LAN packets."""
    with patch(
        "custom_components.pc_control.coordinator.send_magic_packet"
    ) as mock_send:
        yield mock_send


async def setup_entry(hass: HomeAssistant, **options: Any) -> MockConfigEntry:
    """Set up the integration with a PC."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="DESKTOP",
        unique_id="instance-1",
        data={**CONNECTION, CONF_INSTANCE_ID: "instance-1"},
        options={**OPTIONS, **options},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
