"""
BLE client for Hcalory heaters.
"""

import asyncio
import logging
from typing import Callable

from bleak import BleakClient, BleakScanner, BLEDevice
from bleak.exc import BleakError

from . import protocol
from .models import HeaterStatus, STATUS_LENGTH

logger = logging.getLogger(__name__)


class HcaloryHeater:
    """BLE client for controlling an Hcalory heater."""

    def __init__(self, address_or_device: str | BLEDevice, timeout: float = 20.0):
        self._address = address_or_device if isinstance(address_or_device, str) else address_or_device.address
        self._device = address_or_device if isinstance(address_or_device, BLEDevice) else None
        self._device_given = self._device
        self._timeout = timeout
        self._client: BleakClient | None = None
        self._status: HeaterStatus | None = None
        self._status_event = asyncio.Event()
        self._status_callbacks: list[Callable[[HeaterStatus], None]] = []
        self._keepalive_task: asyncio.Task | None = None

    @property
    def status(self) -> HeaterStatus | None:
        """Last received status, or None if not yet connected."""
        return self._status

    @property
    def is_connected(self) -> bool:
        return self._client is not None and self._client.is_connected

    def on_status(self, callback: Callable[[HeaterStatus], None]) -> None:
        """Register a callback for status updates."""
        self._status_callbacks.append(callback)

    def _handle_notification(self, _sender: int, data: bytearray) -> None:
        """Handle incoming BLE notifications (may hold several coalesced frames)."""
        for frame in protocol.split_frames(bytes(data)):
            if len(frame) == STATUS_LENGTH:
                try:
                    status = HeaterStatus.from_bytes(frame)
                except ValueError as e:
                    logger.warning("Failed to decode status (%d bytes): %s", len(frame), e)
                    logger.debug("Raw: %s", frame.hex(" "))
                    continue
                self._status = status
                self._status_event.set()
                for cb in self._status_callbacks:
                    try:
                        cb(status)
                    except Exception:
                        logger.exception("Status callback error")
                logger.debug("Status: %s", status)
            else:
                # Short ACK messages (19 bytes for init, 15 for config, etc.)
                logger.debug("ACK/short message (%d bytes): %s", len(frame), frame.hex(" "))

    async def connect(self, attempts: int = 3) -> HeaterStatus:
        """Connect to the heater and perform the init handshake, with retries.

        The first attempt sometimes gets no status back (weak signal, stale
        BlueZ state). On failure the half-open connection is torn down, the
        device is rescanned and the whole handshake is retried.

        Returns the first status message received.
        """
        last_err: Exception | None = None
        for attempt in range(1, attempts + 1):
            try:
                return await self._connect_once()
            except (TimeoutError, ConnectionError, OSError, EOFError, BleakError) as err:
                last_err = err
                logger.warning("Connect attempt %d/%d failed: %s", attempt, attempts, err)
                await self.disconnect()
                if self._device_given is None:
                    self._device = None  # force a fresh scan
                if attempt < attempts:
                    await asyncio.sleep(1.0)
        raise ConnectionError(f"Could not connect to {self._address} after {attempts} attempts") from last_err

    async def _connect_once(self) -> HeaterStatus:
        if self._device is None:
            logger.info("Scanning for %s...", self._address)
            # Always do a full scan to get a fresh BLEDevice — avoids BlueZ
            # caching issues that cause le-connection-abort-by-local on some
            # platforms (notably Asahi Linux on Apple hardware).
            devices = await BleakScanner.discover(timeout=self._timeout, return_adv=True)
            for addr, (dev, adv) in devices.items():
                name = dev.name or adv.local_name or ""
                if addr == self._address or name == self._address:
                    self._device = dev
                    break
            if self._device is None:
                raise ConnectionError(f"Device {self._address} not found")
            logger.info("Found %s (%s)", self._device.name, self._device.address)

        logger.info("Connecting to %s...", self._address)
        self._client = BleakClient(self._device, timeout=self._timeout)
        await self._client.connect()
        logger.info("Connected.")

        # Subscribe to notifications
        await self._client.start_notify(protocol.READ_UUID, self._handle_notification)

        # Init handshake
        self._status_event.clear()
        await self._write(protocol.cmd_init())
        await asyncio.sleep(0.3)

        # Config query (sent twice, as the app does)
        await self._write(protocol.cmd_config_query())
        await asyncio.sleep(0.1)
        await self._write(protocol.cmd_config_query())
        await asyncio.sleep(0.3)

        # State query — triggers the first 43-byte status
        await self._write(protocol.cmd_query_state())
        await asyncio.sleep(0.3)

        # Wait for the first status
        await self._wait_for_status(timeout=5.0)

        # Start keepalive polling
        self._keepalive_task = asyncio.create_task(self._keepalive_loop())

        return self._status

    async def disconnect(self) -> None:
        """Disconnect from the heater."""
        if self._keepalive_task is not None:
            self._keepalive_task.cancel()
            try:
                await self._keepalive_task
            except asyncio.CancelledError:
                pass
            self._keepalive_task = None

        if self._client is not None and self._client.is_connected:
            try:
                await self._client.disconnect()
            except Exception:
                logger.debug("Disconnect error (non-fatal)", exc_info=True)
            self._client = None
        logger.info("Disconnected.")

    async def _write(self, data: bytes) -> None:
        """Write data to the heater's write characteristic."""
        assert self._client is not None
        logger.debug("TX (%d bytes): %s", len(data), data.hex(" "))
        await self._client.write_gatt_char(protocol.WRITE_UUID, data)

    async def _wait_for_status(self, timeout: float = 5.0) -> HeaterStatus:
        """Wait for the next status notification."""
        self._status_event.clear()
        try:
            await asyncio.wait_for(self._status_event.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            raise TimeoutError("No status received from heater")
        return self._status

    async def _keepalive_loop(self) -> None:
        """Send keepalive packets every second to keep the connection alive and get status."""
        while True:
            try:
                await self._write(protocol.cmd_keepalive())
            except Exception:
                logger.debug("Keepalive write failed", exc_info=True)
                break
            await asyncio.sleep(1.0)

    # --- Commands ---

    async def get_status(self) -> HeaterStatus:
        """Request and wait for a fresh status update."""
        await self._write(protocol.cmd_keepalive())
        return await self._wait_for_status()

    async def start_heat(self) -> HeaterStatus:
        """Start heating in Hz mode."""
        await self._write(protocol.cmd_heater_on())
        await asyncio.sleep(0.5)
        return await self.get_status()

    async def stop_heat(self) -> HeaterStatus:
        """Stop heating (initiates shutdown/cooldown)."""
        await self._write(protocol.cmd_heater_off())
        await asyncio.sleep(0.5)
        return await self.get_status()

    async def toggle_fan(self) -> HeaterStatus:
        """Toggle fan-only mode on/off."""
        await self._write(protocol.cmd_fan_toggle())
        await asyncio.sleep(0.5)
        return await self.get_status()

    async def set_speed(self, speed: int) -> HeaterStatus:
        """Set Hz speed level (1-10)."""
        await self._write(protocol.cmd_set_speed(speed))
        await asyncio.sleep(0.5)
        return await self.get_status()

    async def set_temperature(self, temp: int) -> HeaterStatus:
        """Set target temperature (°F on this unit)."""
        await self._write(protocol.cmd_set_temperature(temp))
        await asyncio.sleep(0.5)
        return await self.get_status()

    async def switch_to_temp_mode(self) -> HeaterStatus:
        """Switch from Hz mode to temperature mode."""
        await self._write(protocol.cmd_switch_to_temp_mode())
        await asyncio.sleep(0.5)
        return await self.get_status()

    async def toggle_auto_start(self) -> HeaterStatus:
        """Toggle auto-start on/off."""
        await self._write(protocol.cmd_toggle_auto_start())
        await asyncio.sleep(0.5)
        return await self.get_status()

    async def toggle_high_altitude(self) -> HeaterStatus:
        """Toggle high-altitude plateau on/off."""
        await self._write(protocol.cmd_toggle_high_altitude())
        await asyncio.sleep(0.5)
        return await self.get_status()

    # --- Context manager ---

    async def __aenter__(self) -> "HcaloryHeater":
        await self.connect()
        return self

    async def __aexit__(self, *args) -> None:
        await self.disconnect()
