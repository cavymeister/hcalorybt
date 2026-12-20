"""Binary sensors for Hcalory BT Heater: shutdown / safe-to-power-off signals."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import HcaloryCoordinator
from .entity import HcaloryEntity
from .models import HeaterStatus


@dataclass(frozen=True, kw_only=True)
class HcaloryBinaryDescription(BinarySensorEntityDescription):
    is_on_fn: Callable[[HeaterStatus], bool]


BINARY_SENSORS: tuple[HcaloryBinaryDescription, ...] = (
    HcaloryBinaryDescription(
        key="shutting_down",
        name="Shutting down (cooldown)",
        icon="mdi:timer-sand",
        is_on_fn=lambda s: s.shutting_down,
    ),
    HcaloryBinaryDescription(
        key="safe_to_power_off",
        name="Safe to power off",
        icon="mdi:power-plug-off",
        is_on_fn=lambda s: s.safe_to_power_off,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: HcaloryCoordinator = entry.runtime_data
    async_add_entities(HcaloryBinarySensor(coordinator, d) for d in BINARY_SENSORS)


class HcaloryBinarySensor(HcaloryEntity, BinarySensorEntity):
    entity_description: HcaloryBinaryDescription

    def __init__(
        self, coordinator: HcaloryCoordinator, description: HcaloryBinaryDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        # When unavailable HA shows "unavailable"; consumers must treat that as NOT safe.
        if self.coordinator.data is None:
            return None
        return self.entity_description.is_on_fn(self.coordinator.data)
