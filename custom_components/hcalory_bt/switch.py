"""Switches for Hcalory BT Heater (auto-start, high-altitude plateau mode).

The heater only exposes *toggle* commands for these, so we read the current
state from the last status and toggle only when it differs from the request.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import HcaloryCoordinator
from .entity import HcaloryEntity
from .models import HeaterStatus


@dataclass(frozen=True, kw_only=True)
class HcalorySwitchDescription(SwitchEntityDescription):
    is_on_fn: Callable[[HeaterStatus], bool]
    toggle_fn: Callable[[HcaloryCoordinator], Awaitable[HeaterStatus]]


SWITCHES: tuple[HcalorySwitchDescription, ...] = (
    HcalorySwitchDescription(
        key="auto_start",
        name="Auto start",
        is_on_fn=lambda s: s.auto_start,
        toggle_fn=lambda c: c.async_toggle_auto_start(),
    ),
    HcalorySwitchDescription(
        key="high_altitude",
        name="High altitude mode",
        is_on_fn=lambda s: s.high_altitude,
        toggle_fn=lambda c: c.async_toggle_high_altitude(),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: HcaloryCoordinator = entry.runtime_data
    async_add_entities(HcalorySwitch(coordinator, d) for d in SWITCHES)


class HcalorySwitch(HcaloryEntity, SwitchEntity):
    entity_description: HcalorySwitchDescription

    def __init__(
        self, coordinator: HcaloryCoordinator, description: HcalorySwitchDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        if self.coordinator.data is None:
            return None
        return self.entity_description.is_on_fn(self.coordinator.data)

    async def _set(self, want: bool) -> None:
        if self.is_on != want:
            await self.entity_description.toggle_fn(self.coordinator)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)
