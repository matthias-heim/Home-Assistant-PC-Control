"""Wake-on-LAN and ping helpers."""

import asyncio
from collections.abc import Iterable
import socket

from icmplib import ICMPLibError, SocketPermissionError, async_ping

from .const import LOGGER

WOL_PORT = 9
PING_COUNT = 2
PING_TIMEOUT = 1


def send_magic_packet(mac_address: str, targets: Iterable[str]) -> None:
    """Send a Wake-on-LAN packet to every target address.

    Raises OSError only if the packet could not be sent to any of them.
    """
    packet = b"\xff" * 6 + bytes.fromhex(mac_address.replace(":", "")) * 16
    last_error: OSError | None = None
    sent = False
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for target in targets:
            try:
                sock.sendto(packet, (target, WOL_PORT))
            except OSError as err:
                LOGGER.debug("Could not send magic packet to %s: %s", target, err)
                last_error = err
            else:
                sent = True
    if not sent and last_error is not None:
        raise last_error


class Pinger:
    """Ping a host with the best method this system permits."""

    def __init__(self, host: str) -> None:
        """Initialize the pinger."""
        self._host = host
        # Raw sockets first, then unprivileged ICMP sockets. None is the ping binary.
        self._methods: list[bool | None] = [True, False, None]

    async def async_is_alive(self) -> bool:
        """Return True if the host answers."""
        while (privileged := self._methods[0]) is not None:
            try:
                result = await async_ping(
                    self._host,
                    count=PING_COUNT,
                    interval=0.2,
                    timeout=PING_TIMEOUT,
                    privileged=privileged,
                )
            except SocketPermissionError:
                self._methods.pop(0)
            except (ICMPLibError, OSError) as err:
                LOGGER.debug("Ping to %s failed: %s", self._host, err)
                return False
            else:
                return result.is_alive
        return await self._async_ping_binary()

    async def _async_ping_binary(self) -> bool:
        """Ping with the command line tool."""
        try:
            process = await asyncio.create_subprocess_exec(
                "ping",
                "-c",
                str(PING_COUNT),
                f"-W{PING_TIMEOUT}",
                "--",
                self._host,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
                close_fds=False,  # required for posix_spawn
            )
        except OSError as err:
            LOGGER.debug("Could not run ping: %s", err)
            return False
        try:
            async with asyncio.timeout(PING_COUNT + PING_TIMEOUT + 2):
                return await process.wait() == 0
        except TimeoutError:
            process.kill()
            return False
