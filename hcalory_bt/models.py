"""
Heater status models and enums.
"""

from dataclasses import dataclass
from enum import IntEnum

from .protocol import verify_checksum


class RunState(IntEnum):
    """Byte 20 of status message. High nibble = major mode, low nibble = sub-state."""
    OFF = 0x00
    FAN_STARTING = 0xC0
    FAN_RUNNING = 0xC1
    HEAT_STARTING = 0x80
    HEAT_GLOW_PLUG = 0x81
    HEAT_COMBUSTION = 0x83
    HEAT_RUNNING = 0x85
    HEAT_STABILIZED = 0x87
    SHUTDOWN_INITIATED = 0x44
    SHUTDOWN_COOLDOWN = 0x45
    SHUTDOWN_ENDING = 0x43
    SHUTDOWN_COOLING = 0x41  # final cooldown stage, observed after 0x43 (body still hot)
    TRANSITIONAL_OFF = 0x01

    @property
    def major_mode(self) -> str:
        hi = self.value & 0xF0
        if hi == 0x00:
            return "off"
        elif hi == 0x80:
            return "heating"
        elif hi == 0xC0:
            return "fan"
        elif hi == 0x40:
            return "shutdown"
        return f"unknown(0x{hi:02x})"

    @property
    def is_on(self) -> bool:
        return self.major_mode in ("heating", "fan")

    @property
    def is_heating(self) -> bool:
        return self.major_mode == "heating"

    @property
    def is_fan_only(self) -> bool:
        return self.major_mode == "fan"

    @property
    def is_shutting_down(self) -> bool:
        return self.major_mode == "shutdown"


class OperatingMode(IntEnum):
    """Byte 21 of status message."""
    OFF = 0x00
    TEMPERATURE = 0x01
    HZ = 0x02
    FAN_ONLY = 0x03


STATUS_LENGTH = 43


@dataclass(frozen=True)
class HeaterStatus:
    """Decoded 43-byte status message from the heater."""
    run_state: RunState
    operating_mode: OperatingMode
    setting: int  # speed (1-10) in Hz mode, target temp (°F on this unit) in temp mode
    auto_start: bool
    supply_voltage: float  # volts
    body_temp: float  # °F, bytes 27-28 big-endian / 10 (~450 when running)
    ambient_temp: float  # °F, bytes 30-31 big-endian / 10
    high_altitude: bool
    raw: bytes

    @classmethod
    def from_bytes(cls, data: bytes) -> "HeaterStatus":
        if len(data) != STATUS_LENGTH:
            raise ValueError(f"Expected {STATUS_LENGTH} bytes, got {len(data)}")
        if not verify_checksum(data):
            raise ValueError("Checksum mismatch")

        try:
            run_state = RunState(data[20])
        except ValueError:
            # Unknown state — store raw value
            run_state = data[20]  # type: ignore[assignment]

        try:
            operating_mode = OperatingMode(data[21])
        except ValueError:
            operating_mode = data[21]  # type: ignore[assignment]

        return cls(
            run_state=run_state,
            operating_mode=operating_mode,
            setting=data[22],
            auto_start=data[23] == 0x01,
            supply_voltage=data[25] / 10.0,
            body_temp=int.from_bytes(data[27:29], "big") / 10.0,
            ambient_temp=int.from_bytes(data[30:32], "big") / 10.0,
            high_altitude=data[36] == 0x01,
            raw=bytes(data),
        )

    @property
    def shutting_down(self) -> bool:
        """True while the heater is in its shutdown / cooldown sequence.

        Any state in the 0x4X range counts, including ones we have not seen yet,
        so a new cooldown stage can never make this indicator drop early.
        """
        raw = int(self.run_state)
        return (raw & 0xF0) == 0x40 or raw == RunState.TRANSITIONAL_OFF

    @property
    def safe_to_power_off(self) -> bool:
        """True only when the heater reports fully OFF.

        Deliberately strict: starting, running, fan-only, any shutdown/cooldown
        stage, and any state we do not recognise all count as NOT safe. Cutting
        power during cooldown can damage the heater.
        """
        return isinstance(self.run_state, RunState) and self.run_state == RunState.OFF

    @property
    def message_type(self) -> str:
        """Whether this is an unsolicited status (00 01) or ACK (00 03)."""
        if self.raw[0:2] == b"\x00\x01":
            return "status"
        elif self.raw[0:2] == b"\x00\x03":
            return "ack"
        return f"unknown({self.raw[0:2].hex()})"

    def asdict(self) -> dict:
        run_state_name = self.run_state.name if isinstance(self.run_state, RunState) else f"0x{self.run_state:02x}"
        mode_name = self.operating_mode.name if isinstance(self.operating_mode, OperatingMode) else f"0x{self.operating_mode:02x}"
        return {
            "run_state": run_state_name,
            "operating_mode": mode_name,
            "setting": self.setting,
            "auto_start": self.auto_start,
            "supply_voltage": self.supply_voltage,
            "body_temp": self.body_temp,
            "ambient_temp": self.ambient_temp,
            "high_altitude": self.high_altitude,
            "shutting_down": self.shutting_down,
            "safe_to_power_off": self.safe_to_power_off,
        }

    def __str__(self) -> str:
        run = self.run_state.name if isinstance(self.run_state, RunState) else f"0x{self.run_state:02x}"
        mode = self.operating_mode.name if isinstance(self.operating_mode, OperatingMode) else f"0x{self.operating_mode:02x}"
        setting_label = f"{self.setting}°F" if self.operating_mode == OperatingMode.TEMPERATURE else f"Hz {self.setting}"
        return (
            f"[{run}/{mode}] "
            f"Setting: {setting_label} | "
            f"Voltage: {self.supply_voltage:.1f}V | "
            f"Body: {self.body_temp:.1f}°F | "
            f"Ambient: {self.ambient_temp:.1f}°F | "
            f"HighAlt: {'ON' if self.high_altitude else 'OFF'} | "
            f"AutoStart: {'ON' if self.auto_start else 'OFF'}"
        )
