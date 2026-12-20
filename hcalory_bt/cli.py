"""
CLI tool for Hcalory heater control.

Usage:
    python -m hcalory_bt scan
    python -m hcalory_bt --address XX:XX:XX:XX:XX:XX status
    python -m hcalory_bt --address XX:XX:XX:XX:XX:XX start
    python -m hcalory_bt --address XX:XX:XX:XX:XX:XX stop
    python -m hcalory_bt --address XX:XX:XX:XX:XX:XX fan
    python -m hcalory_bt --address XX:XX:XX:XX:XX:XX speed 5
    python -m hcalory_bt --address XX:XX:XX:XX:XX:XX temp 25
    python -m hcalory_bt --address XX:XX:XX:XX:XX:XX monitor
"""

import argparse
import asyncio
import json
import logging
import sys

from bleak import BleakScanner

from .client import HcaloryHeater


async def cmd_scan(args: argparse.Namespace) -> None:
    print("Scanning for BLE devices (10 seconds)...")
    devices = await BleakScanner.discover(timeout=10, return_adv=True)
    for addr, (device, adv) in sorted(devices.items(), key=lambda x: x[1][1].rssi, reverse=True):
        name = device.name or adv.local_name or "(unknown)"
        print(f"  {addr}  RSSI:{adv.rssi:4d}  {name}")
    print(f"\nFound {len(devices)} devices")


async def cmd_status(args: argparse.Namespace) -> None:
    async with HcaloryHeater(args.address) as heater:
        status = heater.status
        print(json.dumps(status.asdict(), indent=2))
        print(f"\n{status}")


async def cmd_monitor(args: argparse.Namespace) -> None:
    async with HcaloryHeater(args.address) as heater:
        print("Monitoring heater (Ctrl+C to stop)...\n")
        heater.on_status(lambda s: print(s))
        try:
            while True:
                await asyncio.sleep(1)
        except asyncio.CancelledError:
            pass


async def cmd_start(args: argparse.Namespace) -> None:
    async with HcaloryHeater(args.address) as heater:
        status = await heater.start_heat()
        print(f"Heater started: {status}")


async def cmd_stop(args: argparse.Namespace) -> None:
    async with HcaloryHeater(args.address) as heater:
        status = await heater.stop_heat()
        print(f"Heater stopped: {status}")


async def cmd_fan(args: argparse.Namespace) -> None:
    async with HcaloryHeater(args.address) as heater:
        status = await heater.toggle_fan()
        print(f"Fan toggled: {status}")


async def cmd_speed(args: argparse.Namespace) -> None:
    async with HcaloryHeater(args.address) as heater:
        status = await heater.set_speed(args.level)
        print(f"Speed set: {status}")


async def cmd_temp(args: argparse.Namespace) -> None:
    async with HcaloryHeater(args.address) as heater:
        status = await heater.set_temperature(args.degrees)
        print(f"Temperature set: {status}")


async def cmd_temp_mode(args: argparse.Namespace) -> None:
    async with HcaloryHeater(args.address) as heater:
        status = await heater.switch_to_temp_mode()
        print(f"Switched to temp mode: {status}")


async def cmd_auto_start(args: argparse.Namespace) -> None:
    async with HcaloryHeater(args.address) as heater:
        status = await heater.toggle_auto_start()
        print(f"Auto-start toggled: {status}")


async def cmd_high_altitude(args: argparse.Namespace) -> None:
    async with HcaloryHeater(args.address) as heater:
        status = await heater.toggle_high_altitude()
        print(f"High altitude toggled: {status}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Hcalory BLE heater control")
    parser.add_argument("--address", "-a", type=str, help="Bluetooth address or name")
    parser.add_argument("--verbose", "-v", action="store_true", help="Enable debug logging")

    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("scan", help="Scan for BLE devices")
    sub.add_parser("status", help="Get current heater status")
    sub.add_parser("monitor", help="Monitor heater status continuously")
    sub.add_parser("start", help="Start heating (Hz mode)")
    sub.add_parser("stop", help="Stop heating")
    sub.add_parser("fan", help="Toggle fan-only mode")
    sub.add_parser("temp-mode", help="Switch to temperature mode")
    sub.add_parser("auto-start", help="Toggle auto-start")
    sub.add_parser("high-altitude", help="Toggle high-altitude plateau")

    speed_parser = sub.add_parser("speed", help="Set Hz speed level")
    speed_parser.add_argument("level", type=int, choices=range(1, 11), help="Speed level 1-10")

    temp_parser = sub.add_parser("temp", help="Set target temperature")
    temp_parser.add_argument("degrees", type=int, help="Target temperature, °F on this unit (8-99)")

    args = parser.parse_args()

    if args.verbose:
        logging.basicConfig(level=logging.DEBUG, format="%(levelname)s %(name)s: %(message)s")
    else:
        logging.basicConfig(level=logging.INFO, format="%(message)s")

    commands = {
        "scan": cmd_scan,
        "status": cmd_status,
        "monitor": cmd_monitor,
        "start": cmd_start,
        "stop": cmd_stop,
        "fan": cmd_fan,
        "speed": cmd_speed,
        "temp": cmd_temp,
        "temp-mode": cmd_temp_mode,
        "auto-start": cmd_auto_start,
        "high-altitude": cmd_high_altitude,
    }

    if args.command != "scan" and not args.address:
        parser.error("--address is required for this command")

    asyncio.run(commands[args.command](args))


if __name__ == "__main__":
    main()
