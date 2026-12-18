"""Config flow for PC Control."""

from collections.abc import Mapping
import re
from typing import Any, override

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_MAC, CONF_PORT, CONF_TOKEN, UnitOfPower
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import format_mac

from .api import InvalidTokenError, PcControlClient, PcControlError, PcInfo
from .const import (
    CONF_INSTANCE_ID,
    CONF_OFF_SECONDS,
    CONF_OUTLET,
    CONF_POWER_SENSOR,
    CONF_POWER_THRESHOLD,
    CONF_START_METHOD,
    DEFAULT_OFF_SECONDS,
    DEFAULT_PORT,
    DEFAULT_POWER_THRESHOLD,
    DOMAIN,
    StartMethod,
)

MAC_PATTERN = re.compile(r"^([0-9a-f]{2}:){5}[0-9a-f]{2}$")

TOKEN_SELECTOR = selector.TextSelector(
    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
)
CONNECTION_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): selector.TextSelector(),
        vol.Required(CONF_PORT, default=DEFAULT_PORT): vol.All(
            selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=1, max=65535, mode=selector.NumberSelectorMode.BOX
                )
            ),
            vol.Coerce(int),
        ),
        vol.Required(CONF_TOKEN): TOKEN_SELECTOR,
    }
)
REAUTH_SCHEMA = vol.Schema({vol.Required(CONF_TOKEN): TOKEN_SELECTOR})
OPTIONS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_MAC): selector.TextSelector(),
        vol.Required(
            CONF_START_METHOD, default=StartMethod.WAKE_ON_LAN.value
        ): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[method.value for method in StartMethod],
                translation_key=CONF_START_METHOD,
            )
        ),
        vol.Optional(CONF_OUTLET): selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["switch", "input_boolean"])
        ),
        vol.Required(
            CONF_OFF_SECONDS, default=DEFAULT_OFF_SECONDS
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=1,
                max=120,
                unit_of_measurement="s",
                mode=selector.NumberSelectorMode.BOX,
            )
        ),
        vol.Optional(CONF_POWER_SENSOR): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="sensor", device_class="power")
        ),
        vol.Required(
            CONF_POWER_THRESHOLD, default=DEFAULT_POWER_THRESHOLD
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=1,
                max=1000,
                step="any",
                unit_of_measurement=UnitOfPower.WATT,
                mode=selector.NumberSelectorMode.BOX,
            )
        ),
    }
)


def _clean(user_input: dict[str, Any]) -> dict[str, Any]:
    """Remove whitespace that is easily copied along."""
    return {
        key: value.strip() if isinstance(value, str) else value
        for key, value in user_input.items()
    }


def _validate_options(
    user_input: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, str]]:
    """Return the options with a normalized MAC address, and form errors."""
    options = _clean(user_input)
    options[CONF_MAC] = format_mac(options[CONF_MAC])
    errors: dict[str, str] = {}
    if not MAC_PATTERN.match(options[CONF_MAC]):
        errors[CONF_MAC] = "invalid_mac"
    if options[CONF_START_METHOD] != StartMethod.WAKE_ON_LAN and not options.get(
        CONF_OUTLET
    ):
        errors[CONF_OUTLET] = "outlet_required"
    return options, errors


class PcControlConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the setup of a PC."""

    def __init__(self) -> None:
        """Initialize the flow."""
        self._connection: dict[str, Any] = {}
        self._info: PcInfo | None = None

    @staticmethod
    @callback
    @override
    def async_get_options_flow(config_entry: ConfigEntry) -> PcControlOptionsFlow:
        """Return the options flow."""
        return PcControlOptionsFlow()

    async def _async_connect(
        self, connection: Mapping[str, Any]
    ) -> tuple[PcInfo | None, dict[str, str]]:
        """Contact the app and return its information or form errors."""
        client = PcControlClient(
            async_get_clientsession(self.hass),
            connection[CONF_HOST],
            connection[CONF_PORT],
            connection[CONF_TOKEN],
        )
        try:
            return await client.async_get_info(), {}
        except InvalidTokenError:
            return None, {CONF_TOKEN: "invalid_auth"}
        except PcControlError:
            return None, {"base": "cannot_connect"}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask how to reach the app on the PC."""
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input = _clean(user_input)
            info, errors = await self._async_connect(user_input)
            if info is not None:
                await self.async_set_unique_id(info.instance_id)
                self._abort_if_unique_id_configured(updates=user_input)
                self._connection = user_input
                self._info = info
                return await self.async_step_power()
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                CONNECTION_SCHEMA, user_input
            ),
            errors=errors,
        )

    async def async_step_power(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask how to start the PC, and for the optional smart socket."""
        assert self._info is not None
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input, errors = _validate_options(user_input)
            if not errors:
                return self.async_create_entry(
                    title=self._info.hostname,
                    data={
                        **self._connection,
                        CONF_INSTANCE_ID: self._info.instance_id,
                    },
                    options=user_input,
                )
        return self.async_show_form(
            step_id="power",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA,
                user_input or {CONF_MAC: self._info.mac_address or ""},
            ),
            description_placeholders={"name": self._info.hostname},
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address, port or token."""
        entry = self._get_reconfigure_entry()
        suggested = {key: entry.data[key] for key in (CONF_HOST, CONF_PORT)}
        return await self._async_update_connection(
            "reconfigure", CONNECTION_SCHEMA, entry, user_input, suggested
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Handle a rejected token."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the new token."""
        return await self._async_update_connection(
            "reauth_confirm", REAUTH_SCHEMA, self._get_reauth_entry(), user_input, {}
        )

    async def _async_update_connection(
        self,
        step_id: str,
        schema: vol.Schema,
        entry: ConfigEntry,
        user_input: dict[str, Any] | None,
        suggested: dict[str, Any],
    ) -> ConfigFlowResult:
        """Show a form with connection settings and update the entry."""
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input = _clean(user_input)
            info, errors = await self._async_connect({**entry.data, **user_input})
            if info is not None:
                await self.async_set_unique_id(info.instance_id)
                self._abort_if_unique_id_mismatch(reason="wrong_pc")
                return self.async_update_reload_and_abort(
                    entry, data_updates=user_input
                )
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or suggested
            ),
            description_placeholders={"name": entry.title},
            errors=errors,
        )


class PcControlOptionsFlow(OptionsFlowWithReload):
    """Change how the PC is started, and the smart socket."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the options."""
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input, errors = _validate_options(user_input)
            if not errors:
                return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA, user_input or self.config_entry.options
            ),
            errors=errors,
        )
