"""Constants for the PC Control integration."""

from datetime import timedelta
from enum import StrEnum
import logging

DOMAIN = "pc_control"
LOGGER = logging.getLogger(__package__)

DEFAULT_PORT = 8723

# Connection settings, stored in the config entry data.
CONF_INSTANCE_ID = "instance_id"

# Behaviour settings, stored in the config entry options.
CONF_START_METHOD = "start_method"
CONF_OUTLET = "outlet_entity"
CONF_POWER_SENSOR = "power_entity"
CONF_POWER_THRESHOLD = "power_threshold"
CONF_OFF_SECONDS = "off_seconds"

DEFAULT_POWER_THRESHOLD = 15
DEFAULT_OFF_SECONDS = 10

SCAN_INTERVAL = timedelta(seconds=15)
SCAN_INTERVAL_TRANSITION = timedelta(seconds=5)

CARD_FILENAME = "pc-control-card.js"
CARD_URL = f"/{DOMAIN}/{CARD_FILENAME}"


class StartMethod(StrEnum):
    """How to switch the PC on."""

    WAKE_ON_LAN = "wake_on_lan"
    POWER_CYCLE = "power_cycle"
    WAKE_ON_LAN_THEN_POWER_CYCLE = "wake_on_lan_then_power_cycle"


class PcAction(StrEnum):
    """Actions the Windows app can carry out."""

    SHUTDOWN = "shutdown"
    HIBERNATE = "hibernate"
    SLEEP = "sleep"
    RESTART = "restart"


class PcState(StrEnum):
    """Overall state of the PC, derived from all available signals."""

    ON = "on"
    APP_OFFLINE = "app_offline"
    UNRESPONSIVE = "unresponsive"
    STARTING = "starting"
    STOPPING = "stopping"
    RESTARTING = "restarting"
    OFF = "off"
