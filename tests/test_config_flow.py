"""Test the config flow."""

import pytest

from custom_components.pc_control.const import (
    CONF_INSTANCE_ID,
    CONF_OUTLET,
    CONF_START_METHOD,
    DOMAIN,
)
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_HOST, CONF_MAC, CONF_TOKEN
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from .conftest import BASE_URL, CONNECTION, MAC, OPTIONS, FakePc, setup_entry


async def test_user_flow(hass: HomeAssistant, pc: FakePc) -> None:
    """Test a setup, with the MAC address read from the PC."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**CONNECTION, CONF_TOKEN: " secret\n"}
    )
    assert result["step_id"] == "power"
    suggested = {
        str(key): (key.description or {}).get("suggested_value")
        for key in result["data_schema"].schema
    }
    assert suggested[CONF_MAC] == MAC

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**OPTIONS, CONF_MAC: "01-23-45-67-89-AB"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "DESKTOP"
    assert result["data"] == {**CONNECTION, CONF_INSTANCE_ID: "instance-1"}
    assert result["options"] == OPTIONS
    assert pc.aioclient.mock_calls[0][3]["Authorization"] == "Bearer secret"


@pytest.mark.parametrize(
    ("response", "errors"),
    [
        ({"exc": TimeoutError()}, {"base": "cannot_connect"}),
        ({"json": {"hello": "world"}}, {"base": "cannot_connect"}),
        ({"json": {"app": "ha-pc-control"}}, {"base": "cannot_connect"}),
        ({"text": "<html>"}, {"base": "cannot_connect"}),
        (
            {"json": {"app": "ha-pc-control"}, "status": 401},
            {CONF_TOKEN: "invalid_auth"},
        ),
    ],
)
async def test_connection_errors(
    hass: HomeAssistant, pc: FakePc, response: dict, errors: dict
) -> None:
    """Test that connection errors can be corrected."""
    pc.aioclient.clear_requests()
    pc.aioclient.get(f"{BASE_URL}/status", **response)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data=CONNECTION
    )
    assert result["errors"] == errors

    pc.set(app=True)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CONNECTION
    )
    assert result["step_id"] == "power"


async def test_power_errors(hass: HomeAssistant, pc: FakePc) -> None:
    """Test validation of the power settings."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data=CONNECTION
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {**OPTIONS, CONF_MAC: "nonsense", CONF_START_METHOD: "power_cycle"},
    )
    assert result["errors"] == {
        CONF_MAC: "invalid_mac",
        CONF_OUTLET: "outlet_required",
    }


async def test_already_configured_updates_address(
    hass: HomeAssistant, pc: FakePc
) -> None:
    """Test that adding the same PC again updates its address."""
    entry = await setup_entry(hass)
    pc.aioclient.get("http://192.0.2.11:8723/api/v1/status", json=pc.status)
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_USER},
        data={**CONNECTION, CONF_HOST: "192.0.2.11"},
    )
    await hass.async_block_till_done()
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == "192.0.2.11"


async def test_reconfigure(hass: HomeAssistant, pc: FakePc) -> None:
    """Test changing the connection, but not to another PC."""
    entry = await setup_entry(hass)
    new = {**CONNECTION, CONF_TOKEN: "other"}

    pc.status["instance_id"] = "instance-2"
    pc.set(app=True)
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], new)
    assert result["reason"] == "wrong_pc"

    pc.status["instance_id"] = "instance-1"
    pc.set(app=True)
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], new)
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_TOKEN] == "other"
    assert entry.data[CONF_INSTANCE_ID] == "instance-1"


async def test_reauth(hass: HomeAssistant, pc: FakePc) -> None:
    """Test that a rejected token asks for a new one."""
    pc.set(app=True, http_status=401)
    entry = await setup_entry(hass)
    # The app answered, so the PC is on.
    assert hass.states.get("sensor.desktop_status").state == "on"

    flows = hass.config_entries.flow.async_progress()
    assert len(flows) == 1
    assert flows[0]["step_id"] == "reauth_confirm"

    pc.set(app=True)
    result = await hass.config_entries.flow.async_configure(
        flows[0]["flow_id"], {CONF_TOKEN: "new"}
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful"
    assert entry.data == {
        **CONNECTION,
        CONF_TOKEN: "new",
        CONF_INSTANCE_ID: "instance-1",
    }


async def test_options(hass: HomeAssistant, pc: FakePc) -> None:
    """Test changing and clearing the smart socket."""
    entry = await setup_entry(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    options = {**OPTIONS, CONF_START_METHOD: "power_cycle", CONF_OUTLET: "switch.pc"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], options
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == options
    assert entry.runtime_data.outlet == "switch.pc"

    result = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(result["flow_id"], OPTIONS)
    await hass.async_block_till_done()
    assert CONF_OUTLET not in entry.options
