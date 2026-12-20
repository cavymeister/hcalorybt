# DevStuff: Hcalory BLE diesel heater control

Goal: control and monitor an Hcalory diesel heater over Bluetooth LE, from a Python CLI and from Home Assistant.
(`PFC/` is a separate, unrelated project with its own `CLAUDE.md`. Ignore it for heater work.)

## Layout
- `hcalory_bt/`: standalone async library + CLI (bleak). `protocol.py` (frame/command builders), `models.py` (status parser), `client.py` (`HcaloryHeater`), `cli.py`.
- `custom_components/hcalory_bt/`: Home Assistant integration. Same `protocol.py`/`models.py` (copied, so keep them in sync), plus `coordinator.py`, `climate.py`, `config_flow.py`. Only the `climate` platform exists.
- `docs/captures/ble-capture.csv`: the BT capture the protocol was decoded from. `archive/`: early reverse-engineering notes and script, **historical and partly wrong**; trust `hcalory_bt/protocol.py` and `models.py` over them.

## Protocol facts
- Service `0000bd39-…`, write char `0000bdf7-…`, notify char `0000bdf8-…` (verified on the real heater; matches upstream).
- Connect sequence: subscribe to notify, then init (fn 0x0c), config query (0x0b) twice, state query (0x04, action 0). Then send a keepalive (0x0a, carries the time) about every second, because the heater only reports status in response to it.
- Status is a 43-byte notification. Anything shorter is an ACK.
- Checksum = sum(bytes[8..n-2]) % 256.

## Running it
Needs `bleak`. There is no project venv. Make one, e.g. `python3 -m venv .venv && .venv/bin/pip install bleak`.

    python -m hcalory_bt scan
    python -m hcalory_bt -v --address <HEATER_ADDRESS> status    # heater advertises as "Heater####"

Hardware: Asahi Linux on Apple hardware (BlueZ). `client.py` always does a fresh scan before connecting to avoid BlueZ cache connection aborts.

## Status (2026-12-20)
- Verified: scan finds the heater, connect, handshake and status decode work against the real device.
- Connect retries up to 3 times (teardown + rescan between attempts) because the first handshake sometimes gets no status. 5 of 5 live runs succeeded, but none needed a retry, so it was only tested with a simulated failure.
- HA integration (v0.2.0) was rewritten to use HA's Bluetooth stack (works with ESPHome proxies), connect-on-demand with a 10 s idle disconnect, plus sensor and switch platforms and strings. Coordinator logic passes a stubbed test, but it has **never been run in a real HA**. Target: Docker HA + ESP32 ESPHome active proxy. User docs are in `docs/`.
- Temps verified 2026-12-20 against a running heater in a ~50°F garage: body = bytes 27-28 (big-endian)/10 = ~446°F, ambient = bytes 30-31/10 = ~51°F, setpoint (byte 22) is also °F. This unit reports °F, and no unit flag has been found. The old code's `heat_exchanger_temp` and byte-11 ambient were wrong and are removed. Byte 11 (0x1e) is still unidentified.
- `manifest.json` still has `OWNER/REPO` placeholder URLs.

## Conventions / caution
- Commands that start or stop the heater (`start`, `stop`, `fan`) act on a real diesel burner. Ask the user before sending them. `scan` and `status` are safe.
- Don't commit the heater's real MAC, HA host details or credentials. Use placeholders.

## Home Assistant deployment (verified 2026-12-20)
- HA 2026.12.3 in Docker on a separate Ubuntu host; Bluetooth via an ESPHome active proxy . Docker there is a snap, so `docker cp` cannot read the host's `/tmp`; stage files under the user's home dir.
- Deploy: tar `custom_components/hcalory_bt` (exclude `__pycache__`) into `<hass-config>/custom_components/`, then `docker restart hass`. Verify imports inside the container with `docker exec -w /config hass python3 -c "import custom_components.hcalory_bt.climate"`.
- Entities: climate, sensors (body, ambient, voltage, run state), switches (auto start, high altitude), binary sensors (Shutting down, Safe to power off).
- Safety: `safe_to_power_off` is true ONLY for run state 0x00. Never cut the heater's power on any other state. `docs/heater_guard.yaml` is the guarded plug switch. Cooldown takes minutes and varies; never hard-code a time or temperature.
- Observed shutdown states: 0x45 -> 0x43 -> 0x41 -> 0x00 (see `docs/PROTOCOL.md`).
- Don't send start/stop/fan commands to the real heater without the user asking.
