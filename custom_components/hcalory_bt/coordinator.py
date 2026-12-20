"""Data coordinator for Hcalory BT Heater.

Connects through Home Assistant's Bluetooth stack (so ESPHome Bluetooth
proxies work), polls the heater for status, and sends commands. The BLE link
is opened on demand and closed after a short idle period.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from bleak import BleakClient
from bleak.exc import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from . import protocol
from .const import (
    DEFAULT_SCAN_INTERVAL,
    HANDSHAKE_ATTEMPTS,
    IDLE_DISCONNECT_DELAY,
    READ_UUID,
    STATUS_TIMEOUT,
    WRITE_UUID,
)
from .models import STATUS_LENGTH, HeaterStatus

_LOGGER = logging.getLogger(__name__)


class HcaloryCoordinator(DataUpdateCoordinator[HeaterStatus]):
    """Coordinator that manages the BLE connection and polls the heater."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, address: str, name: str
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=name,
            config_entry=entry,
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )
        self.address = address
        self.heater_name = name
        self._client: BleakClient | None = None
        self._status: HeaterStatus | None = None
        self._status_event = asyncio.Event()
        self._lock = asyncio.Lock()
        self._idle_handle: asyncio.TimerHandle | None = None

    @property
    def available(self) -> bool:
        return self.last_update_success and self.data is not None

    # --- BLE plumbing -----------------------------------------------------

    def _get_ble_device(self):
        return bluetooth.async_ble_device_from_address(
            self.hass, self.address, connectable=True
        )

    def _handle_notification(self, _sender, data: bytearray) -> None:
        for frame in protocol.split_frames(bytes(data)):
            if len(frame) == STATUS_LENGTH:
                try:
                    self._status = HeaterStatus.from_bytes(frame)
                except ValueError:
                    _LOGGER.debug("Bad status packet: %s", frame.hex(" "))
                    continue
                self._status_event.set()
            else:
                _LOGGER.debug("ACK (%d bytes): %s", len(frame), frame.hex(" "))

    def _handle_disconnect(self, _client: BleakClient) -> None:
        _LOGGER.debug("Heater %s disconnected", self.address)
        self._client = None

    def _cancel_idle_timer(self) -> None:
        if self._idle_handle is not None:
            self._idle_handle.cancel()
            self._idle_handle = None

    def _schedule_idle_disconnect(self) -> None:
        self._cancel_idle_timer()
        self._idle_handle = self.hass.loop.call_later(
            IDLE_DISCONNECT_DELAY,
            lambda: self.hass.async_create_task(self._async_idle_disconnect()),
        )

    async def _async_idle_disconnect(self) -> None:
        async with self._lock:
            self._idle_handle = None
            await self._async_disconnect()

    async def _async_disconnect(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            try:
                await client.disconnect()
            except (BleakError, TimeoutError, OSError):
                _LOGGER.debug("Disconnect error (ignored)", exc_info=True)

    async def _write(self, data: bytes) -> None:
        if self._client is None or not self._client.is_connected:
            raise UpdateFailed("Not connected to heater")
        await self._client.write_gatt_char(WRITE_UUID, data)

    async def _request_status(self) -> HeaterStatus:
        """Send a keepalive (which triggers a status) and wait for it."""
        self._status_event.clear()
        await self._write(protocol.cmd_keepalive())
        try:
            await asyncio.wait_for(self._status_event.wait(), timeout=STATUS_TIMEOUT)
        except TimeoutError as err:
            raise UpdateFailed("No status received from heater") from err
        assert self._status is not None
        return self._status

    async def _async_handshake(self) -> None:
        self._status_event.clear()
        await self._write(protocol.cmd_init())
        await asyncio.sleep(0.3)
        await self._write(protocol.cmd_config_query())
        await asyncio.sleep(0.1)
        await self._write(protocol.cmd_config_query())
        await asyncio.sleep(0.3)
        await self._write(protocol.cmd_query_state())
        try:
            await asyncio.wait_for(self._status_event.wait(), timeout=STATUS_TIMEOUT)
        except TimeoutError as err:
            raise UpdateFailed("No status after init handshake") from err

    async def _async_ensure_connected(self) -> None:
        """Connect and handshake if needed. Caller must hold the lock."""
        self._cancel_idle_timer()
        if self._client is not None and self._client.is_connected:
            return

        last_err: Exception | None = None
        for attempt in range(1, HANDSHAKE_ATTEMPTS + 1):
            ble_device = self._get_ble_device()
            if ble_device is None:
                raise UpdateFailed(
                    f"Heater {self.address} not found by any Bluetooth adapter or proxy"
                )
            try:
                self._client = await establish_connection(
                    BleakClientWithServiceCache,
                    ble_device,
                    self.heater_name,
                    disconnected_callback=self._handle_disconnect,
                    ble_device_callback=self._get_ble_device,
                )
                await self._client.start_notify(READ_UUID, self._handle_notification)
                await self._async_handshake()
                return
            except (BleakError, TimeoutError, OSError, UpdateFailed) as err:
                last_err = err
                _LOGGER.debug(
                    "Connect/handshake attempt %d/%d failed: %s",
                    attempt, HANDSHAKE_ATTEMPTS, err,
                )
                await self._async_disconnect()
                await asyncio.sleep(1.0)
        raise UpdateFailed(f"Could not connect to heater: {last_err}") from last_err

    # --- Coordinator hooks ------------------------------------------------

    async def _async_update_data(self) -> HeaterStatus:
        async with self._lock:
            try:
                await self._async_ensure_connected()
                status = await self._request_status()
            except (BleakError, TimeoutError, OSError) as err:
                await self._async_disconnect()
                raise UpdateFailed(f"Update failed: {err}") from err
            except UpdateFailed:
                await self._async_disconnect()
                raise
            self._schedule_idle_disconnect()
            return status

    async def async_shutdown(self) -> None:
        await super().async_shutdown()
        self._cancel_idle_timer()
        async with self._lock:
            await self._async_disconnect()

    # --- Commands for entities -------------------------------------------

    async def async_send_command(self, cmd: bytes) -> HeaterStatus:
        async with self._lock:
            try:
                await self._async_ensure_connected()
                await self._write(cmd)
                await asyncio.sleep(0.5)
                status = await self._request_status()
            except (BleakError, TimeoutError, OSError) as err:
                await self._async_disconnect()
                raise UpdateFailed(f"Command failed: {err}") from err
            except UpdateFailed:
                await self._async_disconnect()
                raise
            self._schedule_idle_disconnect()
        self.async_set_updated_data(status)
        return status

    async def async_start_heat(self) -> HeaterStatus:
        return await self.async_send_command(protocol.cmd_heater_on())

    async def async_stop_heat(self) -> HeaterStatus:
        return await self.async_send_command(protocol.cmd_heater_off())

    async def async_toggle_fan(self) -> HeaterStatus:
        return await self.async_send_command(protocol.cmd_fan_toggle())

    async def async_set_speed(self, speed: int) -> HeaterStatus:
        return await self.async_send_command(protocol.cmd_set_speed(speed))

    async def async_set_temperature(self, temp: int) -> HeaterStatus:
        return await self.async_send_command(protocol.cmd_set_temperature(temp))

    async def async_switch_to_temp_mode(self) -> HeaterStatus:
        return await self.async_send_command(protocol.cmd_switch_to_temp_mode())

    async def async_toggle_auto_start(self) -> HeaterStatus:
        return await self.async_send_command(protocol.cmd_toggle_auto_start())

    async def async_toggle_high_altitude(self) -> HeaterStatus:
        return await self.async_send_command(protocol.cmd_toggle_high_altitude())
