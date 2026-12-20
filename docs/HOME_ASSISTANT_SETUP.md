# Hcalory heater in Home Assistant (Docker + ESPHome Bluetooth proxy)

**Status:** working on real hardware. Verified on Home Assistant 2026.12.3 (Docker) with an ESPHome active Bluetooth proxy: discovery, connect, status, setpoint changes, a full shutdown/cooldown cycle, and the guarded power switch (logic tested offline; see Safety). Not yet verified: heater turned on from cold through HA, and behavior when the heater is fully unpowered. Expect rough edges and please report them.

## What you get
| Entity | Notes |
|---|---|
| `climate.<heater>` | Heat on/off, target temperature, fan-only, fan speed (Hz mode). **During cooldown it shows Fan Only, never Off**, and refuses conflicting commands |
| `sensor` Body temperature | °F (about 440-450 when running) |
| `sensor` Ambient temperature | °F |
| `sensor` Supply voltage | V |
| `sensor` Run state | `off`, `heat_running`, `shutdown_cooldown`, `shutdown_ending`, `shutdown_cooling`, ... |
| `binary_sensor` Shutting down (cooldown) | On for the whole shutdown sequence |
| `binary_sensor` Safe to power off | **On only when the heater itself reports fully OFF.** Anything else, including unknown states and unreachable, is not safe |
| `switch` Auto start / High altitude mode | The heater only has toggle commands; the integration reads state first and toggles only if needed |

This heater reports °F natively. Home Assistant converts for display if your system is metric.

## Requirements
- Home Assistant (Docker is fine) with the **Bluetooth** integration enabled.
- An **ESP32 running ESPHome with an *active* Bluetooth proxy**, within range of the heater. Start from `docs/esphome-bluetooth-proxy.yaml`. After flashing it appears in HA as an ESPHome device and as a scanner under Settings → Devices → Bluetooth. Signal around -75 to -85 dBm worked but is marginal; closer is better.
- The heater powered. (We have only tested with it already running or cooling down; whether it advertises when fully unpowered is unverified.)
- **Close the Hcalory phone app.** The heater accepts one Bluetooth connection at a time.
- No other copy of an Hcalory integration using the same service ID (see Troubleshooting).

## Install
1. Copy `custom_components/hcalory_bt/` from this repo into your HA config directory so you have `<config>/custom_components/hcalory_bt/manifest.json`. (`<config>` is whatever you mount at `/config`.)
   - Docker snap installs: `docker cp` can't read the host's `/tmp`. Copy straight into the bind-mounted config directory instead.
   - Don't copy `__pycache__`.
2. Restart Home Assistant (`docker restart <container>`).
3. Settings → Devices & services. The heater (advertises as `Heater####`) is normally **auto-discovered**; click **Configure**. Otherwise **Add integration → Hcalory BT Heater** and pick it.
4. No extra Python packages are needed; HA installs `bleak-retry-connector` from the manifest.

## How it behaves
- Polls every 30 s: connect, handshake, read status, disconnect ~10 s later. This keeps the ESP32's few connection slots free and lets the phone app work between polls.
- A command connects on demand, so the first one after idle takes a few seconds.
- Connect and handshake are retried automatically.

## Shutdown, cooldown and cutting power
A diesel heater must finish its cooldown before power is removed, or it can be damaged. Cooldown length varies with ambient temperature, burn level and how hot the body was (one observed run took about 7 minutes: states `0x45` → `0x43` → `0x41` → `0x00`, body cooling from ~450°F to ~118°F). **Don't use a timer or a temperature threshold.** Use the heater's own reported state, exposed as `Safe to power off`.

### The guarded power switch
If a smart plug feeds the heater, use `docs/heater_guard.yaml`: a template switch that mirrors the plug but only passes **off** through when `Safe to power off` is on. It never sends any command to the heater itself.

1. Copy `docs/heater_guard.yaml` next to your `configuration.yaml`.
2. Edit the two entity IDs in it (your plug, and this integration's `Safe to power off` sensor).
3. Add `template: !include heater_guard.yaml` to `configuration.yaml` (merge into an existing `template:` if you have one), restart HA.
4. Use the new `switch.…_guarded` on dashboards and in automations. Hide the raw plug entity (Settings → Entities → plug → Visible off) so it isn't offered by default.

Behavior: turn-on always passes through. Turn-off while the heater isn't safe is refused, the plug stays on, and HA posts a "Heater power-off blocked" notification. Unreachable or unknown counts as unsafe.

Know the limits:
- **A refusal is quiet.** The service call returns normally (HA doesn't surface an error from a switch's action), so an automation can't tell it was refused. Design automations as a retry, as below.
- It protects against mistakes, not a determined user: the plug's physical button, the hidden raw entity, and automations that target the plug by device ID all bypass it.
- If the Bluetooth link is down you can't switch the plug off through the guard (fail-safe). Use the physical plug for an emergency.

### Example: switch the plug off at night, safely
Triggers on the clock and again the moment the heater becomes safe, so a heater that is still cooling at 22:30 gets cut as soon as it's done. Note it will also cut the plug if you run the heater late and it finishes before 06:00.
```yaml
- alias: "Heater plug off at night (guarded)"
  triggers:
    - trigger: time
      at: "22:30:00"
    - trigger: state
      entity_id: binary_sensor.<your_heater>_safe_to_power_off
      to: "on"
  conditions:
    - condition: time
      after: "22:30:00"
      before: "06:00:00"
    - condition: state
      entity_id: switch.<your_guarded_switch>
      state: "on"
  actions:
    - action: switch.turn_off
      target:
        entity_id: switch.<your_guarded_switch>
```
Don't put the raw plug in a broad "turn everything off" automation.

## Troubleshooting
| Symptom | Likely cause / fix |
|---|---|
| Heater not discovered | ESP32 too far or the proxy isn't `active: true`. Look for `Heater####` under Settings → Devices → Bluetooth → Advertisement monitor. |
| "No devices found" adding manually | Same, or it's already configured. |
| Entities `unavailable` | Phone app or another client is connected; close it. Otherwise weak signal; move the ESP32 closer. |
| Errors mentioning `hcalory-control` / `hcalory_ble` in the log | An older third-party Hcalory integration is also installed and can't install its dependency against current HA. Remove or move it out of `custom_components`. |
| Run state `unknown_0x..` | A heater state we haven't seen. It counts as unsafe. Please report the value and what the heater was doing. |
| Setup works but commands fail | Enable debug logging (below) and send the log. |
| Temperature looks wrong | This heater reports °F. If yours reports °C, tell us; no unit flag has been found yet. |

Debug logging, in `configuration.yaml`:
```yaml
logger:
  logs:
    custom_components.hcalory_bt: debug
```

## Safety
- Heat, Fan only and Off act on a real diesel burner. Watch it behave correctly by hand before automating anything.
- Never run it unattended in an enclosed space without proper exhaust and ventilation.
- Never cut its power during startup or cooldown. Only `Safe to power off = on` (heater reports fully off) is safe.
- The guard's refusal logic was verified offline in a throwaway Home Assistant instance with the real script engine (safe, unsafe, unavailable, unknown and missing-sensor cases). It has not been exercised live against a running heater, on purpose.

## Reporting problems
Send: HA version, the debug log around the failure, and the heater model. For wrong values, the raw 43-byte status packet from the debug log is the most useful thing.

## Testing without HA
The standalone CLI talks to the heater from any computer with Bluetooth. Use it first to prove the heater works before involving HA:
```
python3 -m venv .venv && .venv/bin/pip install bleak
.venv/bin/python -m hcalory_bt scan
.venv/bin/python -m hcalory_bt --address <ADDRESS> status
```
Only one client can connect at a time, so don't run it while HA is polling.
