"""Test states, actions and the start sequence."""

import asyncio
from datetime import timedelta
import socket
from unittest.mock import MagicMock, patch

from freezegun.api import FrozenDateTimeFactory
import pytest

from custom_components.pc_control import coordinator as coordinator_module
from custom_components.pc_control.const import (
    CARD_URL,
    CONF_OUTLET,
    CONF_POWER_SENSOR,
    CONF_START_METHOD,
    DOMAIN,
    PcState,
    StartMethod,
)
from custom_components.pc_control.network import send_magic_packet
from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.loader import async_get_integration
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant.typing import ClientSessionGenerator

from .conftest import BASE_URL, MAC, FakePc, setup_entry

OUTLET = "switch.pc"
POWER = "sensor.pc_power"
STATUS = "sensor.desktop_status"
SOCKET_OPTIONS = {CONF_OUTLET: OUTLET, CONF_POWER_SENSOR: POWER}


def status(hass: HomeAssistant) -> str:
    """Return the state of the PC."""
    return hass.states.get(STATUS).state


def set_power(hass: HomeAssistant, value: float | str, unit: str = "W") -> None:
    """Set the power measurement."""
    hass.states.async_set(POWER, str(value), {"unit_of_measurement": unit})


async def press(hass: HomeAssistant, button: str) -> None:
    """Press a button of the PC."""
    await hass.services.async_call(
        "button", "press", {"entity_id": f"button.desktop_{button}"}, blocking=True
    )


async def poll(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Let the coordinator poll once."""
    freezer.tick(timedelta(seconds=16))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


@pytest.fixture
def outlet(hass: HomeAssistant) -> list[str]:
    """Return the states a working smart socket was switched to."""
    calls: list[str] = []
    hass.states.async_set(OUTLET, STATE_ON)

    async def switch(call: ServiceCall) -> None:
        assert call.data["entity_id"] in (OUTLET, [OUTLET])
        state = STATE_ON if call.service == "turn_on" else STATE_OFF
        calls.append(state)
        hass.states.async_set(OUTLET, state)

    hass.services.async_register("switch", "turn_on", switch)
    hass.services.async_register("switch", "turn_off", switch)
    return calls


@pytest.fixture
def no_delays() -> None:
    """Skip the waiting times of the start sequence."""
    real_sleep = asyncio.sleep

    with patch.object(coordinator_module.asyncio, "sleep", lambda _: real_sleep(0)):
        yield


@pytest.fixture
def down_long_enough() -> None:
    """Pretend the PC has been down for long enough to cut its power."""
    with patch.object(coordinator_module, "MIN_DOWN_SECONDS", 0):
        yield


async def finish_start(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Wait for the start sequence."""
    await entry.runtime_data._start_task
    await hass.async_block_till_done()


async def test_load_unload(
    hass: HomeAssistant, pc: FakePc, hass_client_no_auth: ClientSessionGenerator
) -> None:
    """Test setup, the served card, and unloading."""
    entry = await setup_entry(hass)
    version = (await async_get_integration(hass, DOMAIN)).version
    assert f"{CARD_URL}?v={version}" in hass.data[DATA_EXTRA_MODULE_URL].urls
    response = await (await hass_client_no_auth()).get(CARD_URL)
    assert response.status == 200
    assert "javascript" in response.content_type

    assert status(hass) == PcState.ON
    for key in ("running", "ping", "app"):
        assert hass.states.get(f"binary_sensor.desktop_{key}").state == STATE_ON
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_setup_while_off(hass: HomeAssistant, pc: FakePc) -> None:
    """Test that a PC that is off does not prevent the setup."""
    pc.set(app=False)
    entry = await setup_entry(hass)
    assert entry.state is ConfigEntryState.LOADED
    assert status(hass) == PcState.OFF
    assert hass.states.get("binary_sensor.desktop_running").state == STATE_OFF
    assert hass.states.get("button.desktop_start").state != STATE_UNAVAILABLE
    assert hass.states.get("button.desktop_shut_down").state == STATE_UNAVAILABLE


@pytest.mark.parametrize(
    ("app", "ping", "power", "unit", "expected"),
    [
        (True, False, 0, "W", PcState.ON),
        (False, True, 0, "W", PcState.APP_OFFLINE),
        (False, False, 80, "W", PcState.UNRESPONSIVE),
        (False, False, 0.08, "kW", PcState.UNRESPONSIVE),
        (False, False, 3, "W", PcState.OFF),
        (False, False, "unavailable", "W", PcState.OFF),
    ],
)
async def test_states(
    hass: HomeAssistant,
    pc: FakePc,
    app: bool,
    ping: bool,
    power: float | str,
    unit: str,
    expected: PcState,
) -> None:
    """Test how the signals are combined."""
    set_power(hass, power, unit)
    pc.set(app=app, ping=ping)
    await setup_entry(hass, **SOCKET_OPTIONS)
    assert status(hass) == expected


async def test_power_change_updates_state(hass: HomeAssistant, pc: FakePc) -> None:
    """Test that the power sensor changes the state between polls."""
    pc.set(app=False)
    set_power(hass, 2)
    await setup_entry(hass, **SOCKET_OPTIONS)
    assert status(hass) == PcState.OFF
    set_power(hass, 90)
    await hass.async_block_till_done()
    assert status(hass) == PcState.UNRESPONSIVE


async def test_only_allowed_actions_are_available(
    hass: HomeAssistant, pc: FakePc
) -> None:
    """Test that buttons follow the settings of the app."""
    await setup_entry(hass)
    assert hass.states.get("button.desktop_hibernate").state != STATE_UNAVAILABLE
    assert hass.states.get("button.desktop_sleep").state == STATE_UNAVAILABLE


async def test_shutdown(
    hass: HomeAssistant, pc: FakePc, freezer: FrozenDateTimeFactory
) -> None:
    """Test stopping the PC."""
    set_power(hass, 80)
    await setup_entry(hass, **SOCKET_OPTIONS)
    await press(hass, "shut_down")
    assert pc.actions == ["shutdown"]
    assert status(hass) == PcState.STOPPING

    # It leaves the network before it is off.
    pc.set(app=False)
    await poll(hass, freezer)
    assert status(hass) == PcState.STOPPING
    set_power(hass, 1)
    await hass.async_block_till_done()
    assert status(hass) == PcState.OFF


async def test_blocked_shutdown_times_out(
    hass: HomeAssistant, pc: FakePc, freezer: FrozenDateTimeFactory
) -> None:
    """Test that a PC that stays on is shown as on again."""
    entry = await setup_entry(hass)
    await press(hass, "shut_down")
    entry.runtime_data._transition.deadline = 0
    await poll(hass, freezer)
    assert status(hass) == PcState.ON


async def test_restart(
    hass: HomeAssistant, pc: FakePc, freezer: FrozenDateTimeFactory
) -> None:
    """Test that a restart is complete once the app is back."""
    await setup_entry(hass)
    await press(hass, "restart")
    await poll(hass, freezer)
    assert status(hass) == PcState.RESTARTING
    pc.set(app=False)
    await poll(hass, freezer)
    assert status(hass) == PcState.RESTARTING
    pc.set(app=True)
    await poll(hass, freezer)
    assert status(hass) == PcState.ON


async def test_rejected_action(hass: HomeAssistant, pc: FakePc) -> None:
    """Test that the reason of the app is shown."""
    await setup_entry(hass)
    pc.aioclient.clear_requests()
    pc.aioclient.post(
        f"{BASE_URL}/actions/shutdown",
        status=409,
        json={"app": "ha-pc-control", "message": "The PC is locked"},
    )
    with pytest.raises(HomeAssistantError, match="The PC is locked"):
        await press(hass, "shut_down")
    assert status(hass) == PcState.ON


async def test_wake_on_lan(
    hass: HomeAssistant,
    pc: FakePc,
    magic_packet: MagicMock,
    no_delays: None,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test starting the PC with Wake-on-LAN."""
    pc.set(app=False)
    entry = await setup_entry(hass)
    await press(hass, "start")
    assert status(hass) == PcState.STARTING
    await finish_start(hass, entry)
    assert magic_packet.call_count == 3
    mac, targets = magic_packet.call_args.args
    assert mac == MAC
    assert {"255.255.255.255", "192.0.2.10"} <= set(targets)

    pc.set(app=False, ping=True)
    await poll(hass, freezer)
    assert status(hass) == PcState.APP_OFFLINE


async def test_start_while_running_does_nothing(
    hass: HomeAssistant, pc: FakePc, magic_packet: MagicMock, outlet: list[str]
) -> None:
    """Test that a running PC is never power cycled, even if the last poll is old."""
    pc.set(app=False)
    await setup_entry(
        hass, **{CONF_OUTLET: OUTLET, CONF_START_METHOD: StartMethod.POWER_CYCLE}
    )
    assert status(hass) == PcState.OFF
    pc.set(app=False, ping=True)
    await press(hass, "start")
    assert status(hass) == PcState.APP_OFFLINE
    assert outlet == []
    magic_packet.assert_not_called()


async def test_power_cycle(
    hass: HomeAssistant, pc: FakePc, outlet: list[str], no_delays: None
) -> None:
    """Test starting the PC by cycling its power."""
    pc.set(app=False)
    set_power(hass, 1)
    entry = await setup_entry(
        hass, **SOCKET_OPTIONS, **{CONF_START_METHOD: StartMethod.POWER_CYCLE}
    )
    await press(hass, "start")
    await finish_start(hass, entry)
    assert outlet == [STATE_OFF, STATE_ON]
    assert status(hass) == PcState.STARTING


async def test_outlet_off_is_only_switched_on(
    hass: HomeAssistant, pc: FakePc, outlet: list[str], no_delays: None
) -> None:
    """Test that a smart socket that is off is not cycled."""
    pc.set(app=False)
    hass.states.async_set(OUTLET, STATE_OFF)
    entry = await setup_entry(
        hass, **{CONF_OUTLET: OUTLET, CONF_START_METHOD: StartMethod.POWER_CYCLE}
    )
    await press(hass, "start")
    await finish_start(hass, entry)
    assert outlet == [STATE_ON]


@pytest.mark.parametrize(
    ("power", "outlet_state", "message"),
    [
        (80, STATE_ON, "draws 80 W"),
        ("unavailable", STATE_ON, "no value"),
        (1, STATE_UNAVAILABLE, "not available"),
    ],
)
async def test_power_is_not_cut_when_unsafe(
    hass: HomeAssistant,
    pc: FakePc,
    outlet: list[str],
    power: float | str,
    outlet_state: str,
    message: str,
) -> None:
    """Test that the power stays on if the PC might be running."""
    pc.set(app=False)
    set_power(hass, power)
    hass.states.async_set(OUTLET, outlet_state)
    await setup_entry(
        hass, **SOCKET_OPTIONS, **{CONF_START_METHOD: StartMethod.POWER_CYCLE}
    )
    with pytest.raises(HomeAssistantError, match=message):
        await press(hass, "start")
    assert outlet == []


async def test_power_is_not_cut_while_hibernating(
    hass: HomeAssistant,
    pc: FakePc,
    outlet: list[str],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test that a PC that just left the network keeps its power."""
    await setup_entry(
        hass, **{CONF_OUTLET: OUTLET, CONF_START_METHOD: StartMethod.POWER_CYCLE}
    )
    await press(hass, "hibernate")
    pc.set(app=False)
    await poll(hass, freezer)
    assert status(hass) == PcState.OFF
    with pytest.raises(HomeAssistantError, match="still running less than 60"):
        await press(hass, "start")
    assert outlet == []


@pytest.mark.parametrize(
    ("method", "packets"),
    [(StartMethod.POWER_CYCLE, 3), (StartMethod.WAKE_ON_LAN_THEN_POWER_CYCLE, 3)],
)
async def test_sleeping_pc_is_not_power_cycled(
    hass: HomeAssistant,
    pc: FakePc,
    outlet: list[str],
    magic_packet: MagicMock,
    no_delays: None,
    down_long_enough: None,
    freezer: FrozenDateTimeFactory,
    method: StartMethod,
    packets: int,
) -> None:
    """Test that a PC that was put to sleep is only woken."""
    pc.status["allowed_actions"] = ["sleep"]
    pc.set(app=True)
    entry = await setup_entry(hass, **{CONF_OUTLET: OUTLET, CONF_START_METHOD: method})
    await press(hass, "sleep")
    pc.set(app=False)
    await poll(hass, freezer)
    await press(hass, "start")
    await finish_start(hass, entry)
    assert magic_packet.call_count == packets
    assert outlet == []


@pytest.mark.parametrize("wakes", [True, False])
async def test_fallback_to_power_cycle(
    hass: HomeAssistant,
    pc: FakePc,
    outlet: list[str],
    magic_packet: MagicMock,
    no_delays: None,
    wakes: bool,
) -> None:
    """Test that the power is only cycled if Wake-on-LAN had no effect."""
    pc.set(app=False)
    entry = await setup_entry(
        hass,
        **{
            CONF_OUTLET: OUTLET,
            CONF_START_METHOD: StartMethod.WAKE_ON_LAN_THEN_POWER_CYCLE,
        },
    )
    if wakes:
        magic_packet.side_effect = lambda *_: pc.set(app=True)
    await press(hass, "start")
    await finish_start(hass, entry)
    assert outlet == ([] if wakes else [STATE_OFF, STATE_ON])


async def test_power_returns_if_unloaded_while_cut(
    hass: HomeAssistant, pc: FakePc, outlet: list[str]
) -> None:
    """Test that unloading during a power cycle does not leave the PC without power."""
    pc.set(app=False)
    entry = await setup_entry(
        hass, **{CONF_OUTLET: OUTLET, CONF_START_METHOD: StartMethod.POWER_CYCLE}
    )
    power_cut = asyncio.Event()
    resume = asyncio.Event()

    async def sleep(_: float) -> None:
        power_cut.set()
        await resume.wait()

    with patch.object(coordinator_module.asyncio, "sleep", sleep):
        await press(hass, "start")
        await power_cut.wait()
        assert outlet == [STATE_OFF]
        assert await hass.config_entries.async_unload(entry.entry_id)
        resume.set()
        await hass.async_block_till_done()
    assert outlet == [STATE_OFF, STATE_ON]


@pytest.mark.usefixtures("socket_enabled")
def test_magic_packet() -> None:
    """Test the content of the packet, and that one bad target does not matter."""
    with patch("custom_components.pc_control.network.socket.socket") as mock_socket:
        sock = mock_socket.return_value.__enter__.return_value
        sock.sendto.side_effect = [socket.gaierror, None]
        send_magic_packet(MAC, ["unknown", "255.255.255.255"])
        packet, address = sock.sendto.call_args.args
        assert packet == b"\xff" * 6 + bytes.fromhex("0123456789ab") * 16
        assert address == ("255.255.255.255", 9)

        sock.sendto.side_effect = OSError
        with pytest.raises(OSError):
            send_magic_packet(MAC, ["unknown"])
