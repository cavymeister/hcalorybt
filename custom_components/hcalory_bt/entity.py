"""Shared base entity."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import HcaloryCoordinator


class HcaloryEntity(CoordinatorEntity[HcaloryCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: HcaloryCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.address}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.address)},
            name=coordinator.heater_name,
            manufacturer="Hcalory",
            model="BT Diesel Heater",
        )

    @property
    def available(self) -> bool:
        return self.coordinator.available
