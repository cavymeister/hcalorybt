# Hcalory BLE protocol notes

Reverse-engineered from a Bluetooth capture of the vendor app and verified against a real heater (advertises as `Heater####`). Source of truth is `hcalory_bt/protocol.py` and `hcalory_bt/models.py`; the early notes in `archive/` are historical and partly wrong. The raw capture the protocol was derived from is `docs/captures/ble-capture.csv` (timestamps made relative).

## GATT
- Service `0000bd39-0000-1000-8000-00805f9b34fb`
- Write: `0000bdf7-…` (write / write-without-response)
- Notify: `0000bdf8-…` (read / notify)
- BLE manufacturer ID 272.

## Frames
```
[0:2]  direction  00 02 = command, 00 01 = unsolicited status, 00 03 = ACK
[2:4]  00 01
[4:6]  00 01
[6]    00
[7]    length of the rest (including checksum)
[8]    function code
[9:11] 00 00
[11..] function-specific data
[last] checksum = sum(bytes[8 .. n-2]) mod 256
```

## Commands (function code)
| Fn | Purpose | Data |
|---|---|---|
| 0x0c | init handshake | `05 01 00 00 00 00` |
| 0x0b | config query (app sends twice) | `02 02 01` |
| 0x04 | state control | 9 bytes; last = action: 00 query, 01 off, 02 on, 05 toggle auto-start, 06 switch to temperature mode, 08 toggle fan-only, 09 toggle high-altitude |
| 0x07 | set Hz level | speed 1-10 |
| 0x06 | set target temperature | temp, 01 |
| 0x0a | keepalive / time sync | h, m, s, weekday. **Triggers a status reply.** |

Connect sequence: subscribe to notify → init → config query ×2 → state query → then keepalives. The heater sends a 43-byte status only in response.

## Status packet (43 bytes)
| Byte | Field | Notes |
|---|---|---|
| 20 | run state | 00 off, C0/C1 fan starting/running, 80/81/83/85/87 heating stages (85 = running), 44/45/43/41 shutdown (see below) |
| 21 | mode | 01 temperature, 02 Hz, 03 fan-only |
| 22 | setting | target temp (°F on tested unit) in temperature mode, or Hz level |
| 23 | auto-start | 01 = on |
| 25 | supply voltage | ÷10 |
| 27-28 | body temperature | big-endian ÷10, °F (about 440-450 when running) |
| 30-31 | ambient temperature | big-endian ÷10, °F |
| 36 | high-altitude | 01 = on |
| 42 | checksum | |

Unidentified: byte 11 (observed 0x1e), and a possible unit flag (the tested unit reports °F; we have not found a °C/°F selector).

## Verification (2026-12-20)
Heater running in a ~50°F garage (unheated): body read 439-450°F, ambient 51-52°F, voltage 12.0 V. Setting the target to 78 was reflected in byte 22 on a fresh connection.

## Shutdown sequence (observed 2026-12-20, one run, ~59°F ambient)
Heater running at ~450°F body, then shutdown requested:

| Time | State | Body °F | Plug draw |
|---|---|---|---|
| 0:00 | 0x45 cooldown | ~450 | ~105 W (fan at full speed) |
| 0:31 | 0x43 ending | 399 | ~105 W |
| 1:03 | 0x41 cooling | 374 | drops to ~3 W, then ~14 W |
| 6:48 | 0x00 off | 118 | ~0.7 W |

- Total 6m48s, of which the 0x41 stage was ~5m45s. Duration depends on ambient temperature, burn level and how hot the body was; do not hard-code timing.
- The heater reported OFF itself when the body had cooled to ~120°F. The integration relies only on that reported state (`safe_to_power_off` = run state 0x00), not on a timer or temperature threshold.
- Plug power draw is NOT a reliable "safe" signal: it fell below 4 W while the heater was still in 0x41 and 129°F.
- Upstream (`hcalory-control`) lists the same states: 69 (0x45), 67 (0x43), 65 (0x41).
