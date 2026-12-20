# Hcalory BLE heater control

Control and monitor an Hcalory diesel heater over Bluetooth LE, from a Python CLI and from Home Assistant.

- `hcalory_bt/`: standalone async library + CLI (`python -m hcalory_bt --help`)
- `custom_components/hcalory_bt/`: Home Assistant integration (works through ESPHome Bluetooth proxies)
- `docs/HOME_ASSISTANT_SETUP.md`: install, shutdown-safety and troubleshooting guide
- `docs/heater_guard.yaml`: guarded smart-plug switch (won't cut power unless the heater is safe)
- `docs/esphome-bluetooth-proxy.yaml`: example ESP32 proxy config
- `docs/PROTOCOL.md`: protocol write-up; `docs/captures/`: the raw capture it came from
- `archive/`: early notes, superseded

Verified on real hardware with Home Assistant 2026.12.3 (Docker) and an ESPHome Bluetooth proxy. See the setup guide for what is and isn't tested.

**Safety:** this controls a real diesel burner. Never cut its power during cooldown; use the `Safe to power off` signal. Use at your own risk.

## Credits
Prior art that made this possible: [`evanfoster/hcalory-ble`](https://github.com/evanfoster/hcalory-ble) (Home Assistant integration) and `hcalory-control` by Evan Foster (LGPL-3.0-or-later). This project is an independent implementation and does not include their code.

## License
MIT. See [LICENSE](LICENSE).
