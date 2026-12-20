"""Climate entity for Hcalory BT Heater."""

import logging
from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import HcaloryCoordinator
from .models import HeaterStatus, RunState, OperatingMode

_LOGGER = logging.getLogger(__name__)

FAN_SPEEDS = [str(i) for i in range(1, 11)]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: HcaloryCoordinator = entry.runtime_data
    async_add_entities([HcaloryClimate(coordinator, entry)])


class HcaloryClimate(CoordinatorEntity[HcaloryCoordinator], ClimateEntity):
    """Climate entity representing the Hcalory heater."""

    _attr_has_entity_name = True
    _attr_name = None  # Use device name
    _attr_native_temperature_unit = UnitOfTemperature.FAHRENHEIT
    _attr_min_temp = 8
    _attr_max_temp = 99
    _attr_target_temperature_step = 1
    _attr_fan_modes = FAN_SPEEDS
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.HEAT, HVACMode.FAN_ONLY]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.FAN_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )

    def __init__(
        self, coordinator: HcaloryCoordinator, entry: ConfigEntry
    ) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.address}_climate"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, coordinator.address)},
            "name": coordinator.heater_name,
            "manufacturer": "Hcalory",
            "model": "BT Heater",
        }

    @property
    def available(self) -> bool:
        return self.coordinator.available

    @property
    def _status(self) -> HeaterStatus | None:
        return self.coordinator.data

    @property
    def native_current_temperature(self) -> float | None:
        if self._status is None:
            return None
        return self._status.ambient_temp

    @property
    def native_target_temperature(self) -> float | None:
        if self._status is None:
            return None
        if isinstance(self._status.operating_mode, OperatingMode) and self._status.operating_mode == OperatingMode.TEMPERATURE:
            return self._status.setting
        return None

    @property
    def fan_mode(self) -> str | None:
        if self._status is None:
            return None
        if isinstance(self._status.operating_mode, OperatingMode) and self._status.operating_mode in (
            OperatingMode.HZ,
            OperatingMode.FAN_ONLY,
        ):
            return str(self._status.setting)
        return None

    @property
    def hvac_mode(self) -> HVACMode | None:
        if self._status is None:
            return HVACMode.OFF
        if self._status.shutting_down:
            # Cooldown runs the fan with no flame. Never report OFF until the heater
            # itself reports fully off, so the UI cannot suggest it is safe to cut power.
            return HVACMode.FAN_ONLY
        if not isinstance(self._status.run_state, RunState):
            return None  # unrecognised state: never claim "off"
        if self._status.run_state.is_fan_only:
            return HVACMode.FAN_ONLY
        if self._status.run_state.is_heating:
            return HVACMode.HEAT
        return HVACMode.OFF

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        if self._status is None:
            return {}
        rs = self._status.run_state
        return {
            "run_state": rs.name.lower() if isinstance(rs, RunState) else f"unknown_0x{int(rs):02x}",
            "shutting_down": self._status.shutting_down,
            "safe_to_power_off": self._status.safe_to_power_off,
        }

    def _refuse_if_shutting_down(self) -> bool:
        """Cooldown must not be interrupted. Returns True if the command was refused as a no-op."""
        return self._status is not None and self._status.shutting_down

    @property
    def hvac_action(self) -> HVACAction | None:
        if self._status is None:
            return None
        if not isinstance(self._status.run_state, RunState):
            return None

        state = self._status.run_state
        if state == RunState.OFF:
            return HVACAction.OFF
        if state.is_fan_only:
            return HVACAction.FAN
        if state.is_heating:
            return HVACAction.HEATING
        if self._status.shutting_down:
            return HVACAction.FAN
        return HVACAction.OFF

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if self._refuse_if_shutting_down():
            if hvac_mode == HVACMode.OFF:
                return  # already shutting down; nothing to do
            raise HomeAssistantError(
                "Heater is cooling down. Wait until it reports Off before changing mode."
            )
        if hvac_mode == HVACMode.OFF:
            current = self.hvac_mode
            if current == HVACMode.FAN_ONLY:
                await self.coordinator.async_toggle_fan()
            elif current == HVACMode.HEAT:
                await self.coordinator.async_stop_heat()
        elif hvac_mode == HVACMode.HEAT:
            current = self.hvac_mode
            if current == HVACMode.FAN_ONLY:
                # Turn off fan first, then start heat
                await self.coordinator.async_toggle_fan()
            await self.coordinator.async_start_heat()
        elif hvac_mode == HVACMode.FAN_ONLY:
            current = self.hvac_mode
            if current == HVACMode.HEAT:
                await self.coordinator.async_stop_heat()
            await self.coordinator.async_toggle_fan()

    async def async_set_temperature(self, **kwargs: Any) -> None:
        temp = kwargs.get(ATTR_TEMPERATURE)
        if temp is None:
            return
        # If not in temp mode, switch to it first
        if self._status and isinstance(self._status.operating_mode, OperatingMode):
            if self._status.operating_mode != OperatingMode.TEMPERATURE:
                await self.coordinator.async_switch_to_temp_mode()
        await self.coordinator.async_set_temperature(int(temp))

    async def async_set_fan_mode(self, fan_mode: str) -> None:
        speed = int(fan_mode)
        await self.coordinator.async_set_speed(speed)

    async def async_turn_on(self) -> None:
        if self._refuse_if_shutting_down():
            raise HomeAssistantError(
                "Heater is cooling down. Wait until it reports Off before starting."
            )
        await self.coordinator.async_start_heat()

    async def async_turn_off(self) -> None:
        if self._refuse_if_shutting_down():
            return  # already shutting down
        current = self.hvac_mode
        if current == HVACMode.FAN_ONLY:
            await self.coordinator.async_toggle_fan()
        elif current == HVACMode.HEAT:
            await self.coordinator.async_stop_heat()
