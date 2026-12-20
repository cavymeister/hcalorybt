"""
Hcalory BLE heater protocol implementation.

Message frame:
  [0:2]  Direction (00 02=cmd, 00 01=unsolicited, 00 03=ack)
  [2:4]  Device addr high (00 01)
  [4:6]  Device addr low (00 01 normal, 00 00 alt)
  [6]    0x00
  [7]    Payload length (bytes remaining after this byte, including checksum)
  [8]    Function code
  [9:10] Reserved (00 00)
  [11..] Function-specific data
  [last]  Checksum = sum(bytes[8..n-2]) % 256
"""

from datetime import datetime

WRITE_UUID = "0000bdf7-0000-1000-8000-00805f9b34fb"
READ_UUID = "0000bdf8-0000-1000-8000-00805f9b34fb"

CMD_HEADER = bytes([0x00, 0x02, 0x00, 0x01, 0x00, 0x01, 0x00])


def _checksum(data: bytes) -> int:
    """Calculate checksum: sum of bytes[8..n-2] mod 256."""
    return sum(data[8:-1]) % 256


def _build_message(payload: bytes) -> bytes:
    """Build a complete message with header, length, payload, and checksum."""
    length = len(payload) + 1  # +1 for checksum byte
    msg = CMD_HEADER + bytes([length]) + payload + bytes([0x00])
    # Calculate and set checksum
    msg = bytearray(msg)
    msg[-1] = _checksum(msg)
    return bytes(msg)


def split_frames(data: bytes) -> list[bytes]:
    """Split a notification into complete frames.

    BLE proxies (e.g. ESPHome) may coalesce several frames into one
    notification, so a single notification can hold more than one frame.
    Each frame is 8 header bytes plus the length given in byte 7.
    """
    frames: list[bytes] = []
    i = 0
    while i + 8 <= len(data):
        total = 8 + data[i + 7]
        if i + total > len(data):
            break  # truncated trailing frame
        frames.append(bytes(data[i : i + total]))
        i += total
    return frames


def verify_checksum(data: bytes) -> bool:
    """Verify a received message's checksum."""
    if len(data) < 9:
        return False
    expected = sum(data[8:-1]) % 256
    return data[-1] == expected


# --- Command builders ---

def cmd_init() -> bytes:
    """Initial connection handshake (function 0x0c)."""
    payload = bytes([0x0c, 0x00, 0x00, 0x05, 0x01, 0x00, 0x00, 0x00, 0x00])
    return _build_message(payload)


def cmd_config_query() -> bytes:
    """Configuration query (function 0x0b)."""
    payload = bytes([0x0b, 0x00, 0x00, 0x02, 0x02, 0x01])
    return _build_message(payload)


def cmd_state_control(action: int) -> bytes:
    """State control command (function 0x04).

    Actions:
        0x00 = state query
        0x01 = heater OFF
        0x02 = heater ON (Hz mode)
        0x05 = toggle auto-start
        0x06 = switch to temperature mode
        0x08 = toggle fan-only mode
        0x09 = toggle high-altitude plateau
    """
    payload = bytes([
        0x04, 0x00, 0x00, 0x09,
        0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
        action,
    ])
    return _build_message(payload)


def cmd_set_speed(speed: int) -> bytes:
    """Set Hz/frequency speed level (function 0x07).

    Args:
        speed: Speed level 1-10.
    """
    if not 1 <= speed <= 10:
        raise ValueError(f"Speed must be 1-10, got {speed}")
    payload = bytes([0x07, 0x00, 0x00, 0x01, speed])
    return _build_message(payload)


def cmd_set_temperature(temp_c: int) -> bytes:
    """Set target temperature in Celsius (function 0x06).

    Args:
        temp_c: Target temperature in degrees Celsius.
    """
    if not 8 <= temp_c <= 99:
        raise ValueError(f"Temperature must be 8-99°C, got {temp_c}")
    payload = bytes([0x06, 0x00, 0x00, 0x02, temp_c, 0x01])
    return _build_message(payload)


def cmd_keepalive(now: datetime | None = None) -> bytes:
    """Keepalive/time sync (function 0x0a). Triggers status response.

    Args:
        now: Optional datetime to use. Defaults to current time.
    """
    if now is None:
        now = datetime.now()
    hour = now.hour
    minute = now.minute
    second = now.second
    # isoweekday: 1=Monday..7=Sunday
    dow = now.isoweekday()
    payload = bytes([0x0a, 0x00, 0x00, 0x05, hour, minute, second, dow, 0x00])
    return _build_message(payload)


# --- Convenience command shortcuts ---

def cmd_query_state() -> bytes:
    return cmd_state_control(0x00)

def cmd_heater_on() -> bytes:
    return cmd_state_control(0x02)

def cmd_heater_off() -> bytes:
    return cmd_state_control(0x01)

def cmd_fan_toggle() -> bytes:
    return cmd_state_control(0x08)

def cmd_toggle_auto_start() -> bytes:
    return cmd_state_control(0x05)

def cmd_switch_to_temp_mode() -> bytes:
    return cmd_state_control(0x06)

def cmd_toggle_high_altitude() -> bytes:
    return cmd_state_control(0x09)
