"""Sensors for Hcalory BT Heater."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfElectricPotential, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import HcaloryCoordinator
from .entity import HcaloryEntity
from .models import HeaterStatus, RunState


def _run_state(s: HeaterStatus) -> str:
    if isinstance(s.run_state, RunState):
        return s.run_state.name.lower()
    return f"unknown_0x{int(s.run_state):02x}"


@dataclass(frozen=True, kw_only=True)
class HcalorySensorDescription(SensorEntityDescription):
    value_fn: Callable[[HeaterStatus], float | str | None]


SENSORS: tuple[HcalorySensorDescription, ...] = (
    HcalorySensorDescription(
        key="body_temp",
        translation_key="body_temp",
        name="Body temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.FAHRENHEIT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s: s.body_temp,
    ),
    HcalorySensorDescription(
        key="ambient_temp",
        name="Ambient temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.FAHRENHEIT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s: s.ambient_temp,
    ),
    HcalorySensorDescription(
        key="voltage",
        name="Supply voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s: s.supply_voltage,
    ),
    HcalorySensorDescription(
        key="run_state",
        name="Run state",
        value_fn=_run_state,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: HcaloryCoordinator = entry.runtime_data
    async_add_entities(HcalorySensor(coordinator, d) for d in SENSORS)


class HcalorySensor(HcaloryEntity, SensorEntity):
    entity_description: HcalorySensorDescription

    def __init__(
        self, coordinator: HcaloryCoordinator, description: HcalorySensorDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self):
        if self.coordinator.data is None:
            return None
        return self.entity_description.value_fn(self.coordinator.data)
