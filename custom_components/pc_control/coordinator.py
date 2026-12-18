"""Coordinator that combines all signals about the PC into one state."""

import asyncio
from dataclasses import dataclass
from typing import override

from homeassistant.components.network import async_get_ipv4_broadcast_addresses
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_UNIT_OF_MEASUREMENT,
    CONF_HOST,
    CONF_MAC,
    CONF_PORT,
    CONF_TOKEN,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    UnitOfPower,
)
from homeassistant.core import (
    Event,
    EventStateChangedData,
    HomeAssistant,
    callback,
    split_entity_id,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util.unit_conversion import PowerConverter

from .api import (
    CannotConnectError,
    InvalidTokenError,
    PcControlClient,
    PcControlError,
    PcInfo,
)
from .const import (
    CONF_OFF_SECONDS,
    CONF_OUTLET,
    CONF_POWER_SENSOR,
    CONF_POWER_THRESHOLD,
    CONF_START_METHOD,
    DEFAULT_OFF_SECONDS,
    DEFAULT_POWER_THRESHOLD,
    DOMAIN,
    LOGGER,
    SCAN_INTERVAL,
    SCAN_INTERVAL_TRANSITION,
    PcAction,
    PcState,
    StartMethod,
)
from .network import Pinger, send_magic_packet

type PcControlConfigEntry = ConfigEntry[PcControlCoordinator]

# How long a requested change may take before the plain state is shown again.
TRANSITION_TIMEOUTS = {
    PcState.STARTING: 180,
    PcState.STOPPING: 120,
    PcState.RESTARTING: 300,
}

WAKE_PACKETS = 3
# Time Wake-on-LAN gets to show an effect before the power is cycled.
WAKE_GRACE_SECONDS = 60
# A PC leaves the network before it finished shutting down or writing the hibernation
# file, so its power is never cut this soon after it was last seen.
MIN_DOWN_SECONDS = 60
# Time a network card needs to listen for magic packets once it has power again.
OUTLET_SETTLE_SECONDS = 5
OUTLET_ON_ATTEMPTS = 3
OUTLET_RETRY_SECONDS = 5


@dataclass(frozen=True, slots=True)
class PcSignals:
    """Result of one poll of the PC."""

    ping: bool
    info: PcInfo | None
    token_rejected: bool = False

    @property
    def app_reachable(self) -> bool:
        """Return True if the app answered, even if it rejected the token."""
        return self.info is not None or self.token_rejected

    @property
    def reachable(self) -> bool:
        """Return True if the PC is certainly running."""
        return self.ping or self.app_reachable


@dataclass(slots=True)
class Transition:
    """A requested change that has not completed yet."""

    target: PcState
    deadline: float
    seen_down: bool = False


class PcControlCoordinator(DataUpdateCoordinator[PcSignals]):
    """Poll the PC and carry out power actions."""

    config_entry: PcControlConfigEntry

    def __init__(self, hass: HomeAssistant, entry: PcControlConfigEntry) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=entry.title,
            update_interval=SCAN_INTERVAL,
        )
        self.host: str = entry.data[CONF_HOST]
        self.client = PcControlClient(
            async_get_clientsession(hass),
            self.host,
            entry.data[CONF_PORT],
            entry.data[CONF_TOKEN],
        )
        self.outlet: str | None = entry.options.get(CONF_OUTLET)
        self.power_sensor: str | None = entry.options.get(CONF_POWER_SENSOR)
        self.state = PcState.OFF
        self._pinger = Pinger(self.host)
        self._transition: Transition | None = None
        self._start_task: asyncio.Task[None] | None = None
        self._last_seen: float | None = None
        # Cutting the power of a sleeping PC would lose the open session.
        self._put_to_sleep = False

    @property
    def power(self) -> float | None:
        """Return the power draw in watts, if it is known."""
        if self.power_sensor is None or not (
            state := self.hass.states.get(self.power_sensor)
        ):
            return None
        try:
            return PowerConverter.convert(
                float(state.state),
                state.attributes.get(ATTR_UNIT_OF_MEASUREMENT, UnitOfPower.WATT),
                UnitOfPower.WATT,
            )
        except ValueError, HomeAssistantError:
            return None

    @property
    def draws_power(self) -> bool:
        """Return True if the PC draws more power than it does while off."""
        power = self.power
        return power is not None and power >= self.config_entry.options.get(
            CONF_POWER_THRESHOLD, DEFAULT_POWER_THRESHOLD
        )

    @callback
    def async_track_socket(self) -> None:
        """Follow the smart socket between polls."""
        if entities := [e for e in (self.outlet, self.power_sensor) if e]:
            self.config_entry.async_on_unload(
                async_track_state_change_event(
                    self.hass, entities, self._async_socket_changed
                )
            )

    @callback
    def _async_socket_changed(self, event: Event[EventStateChangedData]) -> None:
        """Update the state when the smart socket reports a change."""
        previous = self.state
        self._async_refresh_state(self.data)
        if self.state is not previous:
            self.async_update_listeners()

    @override
    async def _async_update_data(self) -> PcSignals:
        """Poll the PC. A PC that does not answer is a normal result."""
        signals = await self._async_poll()
        if signals.token_rejected:
            self.config_entry.async_start_reauth(self.hass)
        self._async_refresh_state(signals)
        return signals

    async def _async_poll(self) -> PcSignals:
        """Collect the network signals."""
        ping, (info, token_rejected) = await asyncio.gather(
            self._pinger.async_is_alive(), self._async_get_info()
        )
        signals = PcSignals(ping=ping, info=info, token_rejected=token_rejected)
        if signals.reachable:
            self._last_seen = self.hass.loop.time()
        return signals

    async def _async_get_info(self) -> tuple[PcInfo | None, bool]:
        """Return the app information, and whether the token was rejected."""
        try:
            return await self.client.async_get_info(), False
        except InvalidTokenError:
            return None, True
        except PcControlError as err:
            LOGGER.debug("No health response from %s: %s", self.host, err)
            return None, False

    @callback
    def _async_refresh_state(self, signals: PcSignals) -> None:
        """Derive the state from the signals and any requested change."""
        if signals.app_reachable:
            state = PcState.ON
        elif signals.ping:
            state = PcState.APP_OFFLINE
        elif self.draws_power:
            state = PcState.UNRESPONSIVE
        else:
            state = PcState.OFF

        if (transition := self._transition) is not None:
            if not signals.app_reachable:
                transition.seen_down = True
            match transition.target:
                case PcState.STARTING:
                    done = signals.reachable
                case PcState.STOPPING:
                    done = state is PcState.OFF
                case _:
                    done = transition.seen_down and signals.app_reachable
            if done or self.hass.loop.time() >= transition.deadline:
                self._transition = None
            else:
                state = transition.target

        if self._transition is None and signals.reachable:
            self._put_to_sleep = False
        self.state = state
        self.update_interval = (
            SCAN_INTERVAL if self._transition is None else SCAN_INTERVAL_TRANSITION
        )

    @callback
    def _async_begin_transition(self, target: PcState) -> None:
        """Show a requested change until it completed or timed out."""
        self._transition = Transition(
            target, self.hass.loop.time() + TRANSITION_TIMEOUTS[target]
        )
        self._async_refresh_state(self.data)
        # Also schedules the next poll with the shorter interval.
        self.async_set_updated_data(self.data)

    async def async_send_action(self, action: PcAction) -> None:
        """Ask the app on the PC to carry out an action."""
        try:
            await self.client.async_execute(action)
        except InvalidTokenError as err:
            self.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except CannotConnectError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"error": str(err)},
            ) from err
        except PcControlError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="action_rejected",
                translation_placeholders={"error": str(err)},
            ) from err

        self._last_seen = self.hass.loop.time()
        self._put_to_sleep = action is PcAction.SLEEP
        self._async_begin_transition(
            PcState.RESTARTING if action is PcAction.RESTART else PcState.STOPPING
        )

    async def async_start(self) -> None:
        """Switch the PC on with the configured method."""
        if self._start_task is not None and not self._start_task.done():
            LOGGER.debug("%s is already being started", self.name)
            return

        signals = await self._async_poll()
        if signals.reachable:
            LOGGER.debug("%s is already running", self.name)
            self._async_refresh_state(signals)
            self.async_set_updated_data(signals)
            return

        method = StartMethod(
            self.config_entry.options.get(CONF_START_METHOD, StartMethod.WAKE_ON_LAN)
        )
        if self._put_to_sleep and method is StartMethod.POWER_CYCLE:
            LOGGER.info("%s is asleep, waking it instead of cutting power", self.name)
            method = StartMethod.WAKE_ON_LAN
        outlet_is_off = self._outlet_is_off()
        if method is StartMethod.POWER_CYCLE and not outlet_is_off:
            self._raise_if_unsafe_to_cut_power()

        self._start_task = self.config_entry.async_create_background_task(
            self.hass,
            self._async_run_start(method, outlet_is_off),
            f"{DOMAIN} start {self.name}",
        )
        self._async_begin_transition(PcState.STARTING)

    async def _async_run_start(self, method: StartMethod, outlet_is_off: bool) -> None:
        """Carry out the start sequence in the background."""
        try:
            if outlet_is_off:
                # Nothing to cycle: the PC starts when it gets its power back.
                await self._async_switch_outlet(SERVICE_TURN_ON)
                if method is StartMethod.POWER_CYCLE:
                    return
                await asyncio.sleep(OUTLET_SETTLE_SECONDS)

            if method is StartMethod.POWER_CYCLE:
                await self._async_power_cycle()
                return

            for _ in range(WAKE_PACKETS):
                await self._async_wake()
                await asyncio.sleep(1)
            if method is StartMethod.WAKE_ON_LAN:
                return

            await asyncio.sleep(WAKE_GRACE_SECONDS)
            if (await self._async_poll()).reachable or self.draws_power:
                return
            if self._put_to_sleep:
                LOGGER.warning(
                    "%s did not react to Wake-on-LAN. Its power is not cycled because"
                    " it was put to sleep, and cutting the power loses the session",
                    self.name,
                )
                return
            self._raise_if_unsafe_to_cut_power()
            LOGGER.info("%s did not react to Wake-on-LAN, cycling power", self.name)
            await self._async_power_cycle()
            self._async_begin_transition(PcState.STARTING)
        except (HomeAssistantError, OSError) as err:
            LOGGER.error("Could not start %s: %s", self.name, err)
            self._transition = None
            await self.async_request_refresh()

    async def _async_wake(self) -> None:
        """Send a magic packet to the local networks and to the PC itself."""
        targets = {
            str(address)
            for address in await async_get_ipv4_broadcast_addresses(self.hass)
        }
        targets.add(self.host)
        await self.hass.async_add_executor_job(
            send_magic_packet, self.config_entry.options[CONF_MAC], sorted(targets)
        )

    def _outlet_is_off(self) -> bool:
        """Return True if the smart socket is configured and switched off."""
        return bool(
            self.outlet
            and (state := self.hass.states.get(self.outlet))
            and state.state == STATE_OFF
        )

    def _raise_if_unsafe_to_cut_power(self) -> None:
        """Make sure that cutting the power does not hit a running PC."""
        outlet = self.hass.states.get(self.outlet) if self.outlet else None
        if outlet is None or outlet.state != STATE_ON:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="outlet_unavailable"
            )
        if self.power_sensor and (power := self.power) is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="power_unknown"
            )
        if self.draws_power:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="still_drawing_power",
                translation_placeholders={"power": f"{power:.0f}"},
            )
        if (
            self._last_seen is not None
            and self.hass.loop.time() - self._last_seen < MIN_DOWN_SECONDS
        ):
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="recently_running",
                translation_placeholders={"seconds": str(MIN_DOWN_SECONDS)},
            )

    async def _async_power_cycle(self) -> None:
        """Switch the smart socket off and on again.

        Runs in a task of its own: once the power is cut it has to come back, even if
        the config entry is unloaded in the meantime.
        """
        await asyncio.shield(
            self.hass.async_create_task(
                self._async_power_cycle_uninterrupted(),
                f"{DOMAIN} power cycle {self.name}",
            )
        )

    async def _async_power_cycle_uninterrupted(self) -> None:
        """Switch the smart socket off and on again."""
        try:
            await self._async_switch_outlet(SERVICE_TURN_OFF)
            await asyncio.sleep(
                self.config_entry.options.get(CONF_OFF_SECONDS, DEFAULT_OFF_SECONDS)
            )
        finally:
            for attempt in range(1, OUTLET_ON_ATTEMPTS + 1):
                try:
                    await self._async_switch_outlet(SERVICE_TURN_ON)
                    break
                except HomeAssistantError:
                    if attempt == OUTLET_ON_ATTEMPTS:
                        raise
                    await asyncio.sleep(OUTLET_RETRY_SECONDS)

    async def _async_switch_outlet(self, service: str) -> None:
        """Switch the smart socket."""
        assert self.outlet is not None
        await self.hass.services.async_call(
            split_entity_id(self.outlet)[0],
            service,
            {ATTR_ENTITY_ID: self.outlet},
            blocking=True,
        )
