"""Hcalory BT Heater integration."""

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN, PLATFORMS, CONF_ADDRESS, CONF_NAME
from .coordinator import HcaloryCoordinator

_LOGGER = logging.getLogger(__name__)

type HcaloryConfigEntry = ConfigEntry[HcaloryCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: HcaloryConfigEntry) -> bool:
    """Set up Hcalory BT Heater from a config entry."""
    address = entry.data[CONF_ADDRESS]
    name = entry.data.get(CONF_NAME, f"Heater {address[-5:]}")

    coordinator = HcaloryCoordinator(hass, entry, address, name)
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    entry.async_on_unload(coordinator.async_shutdown)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: HcaloryConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
