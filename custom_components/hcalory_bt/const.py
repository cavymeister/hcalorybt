DOMAIN = "hcalory_bt"

CONF_ADDRESS = "address"
CONF_NAME = "name"

PLATFORMS = ["binary_sensor", "climate", "sensor", "switch"]

# BLE
WRITE_UUID = "0000bdf7-0000-1000-8000-00805f9b34fb"
READ_UUID = "0000bdf8-0000-1000-8000-00805f9b34fb"
SERVICE_UUID = "0000bd39-0000-1000-8000-00805f9b34fb"

# Polling / connection handling
# The heater only talks to one BLE client at a time, and an ESPHome proxy has
# few connection slots, so we connect on demand and drop the link when idle.
DEFAULT_SCAN_INTERVAL = 30  # seconds between polls
IDLE_DISCONNECT_DELAY = 10  # seconds of inactivity before disconnecting
STATUS_TIMEOUT = 6.0  # seconds to wait for a status notification
HANDSHAKE_ATTEMPTS = 2
