#!/usr/bin/env python3
"""
Diesel Heater BLE Controller

This script provides a framework for controlling a diesel heater via Bluetooth LE.
You'll need to fill in the actual command values after analyzing your captures.

Requirements:
    pip install bleak --break-system-packages

Usage:
    python3 heater_control.py [MAC_ADDRESS]
"""

import asyncio
import sys
from bleak import BleakClient, BleakScanner

# BLE Characteristic UUIDs
# You need to find these using: ./extract_uuids.sh
# Or from Wireshark: Look for the UUIDs associated with handles 0x0003 and 0x0005
CMD_CHAR_UUID = "0000xxxx-0000-1000-8000-00805f9b34fb"  # Handle 0x0003 - REPLACE
STATUS_CHAR_UUID = "0000xxxx-0000-1000-8000-00805f9b34fb"  # Handle 0x0005 - REPLACE

def calculate_checksum(cmd_bytes):
    """Calculate checksum for command (last byte)"""
    # This is a guess - may need adjustment
    return sum(cmd_bytes[:-1]) & 0xFF

def build_main_command(cmd_hi, cmd_lo):
    """
    Build a main command (Pattern A - 18 bytes).
    
    Structure: 00 02 00 01 00 01 00 0a 0a 00 00 05 10 [CMD_HI] [CMD_LO] 07 00 [CS]
    
    Args:
        cmd_hi: Command high byte (mode group: 0x28=fan, 0x29=heat, 0x2a=control)
        cmd_lo: Command low byte (level/parameter)
    
    Returns:
        bytes: Command packet
    """
    cmd = bytearray([
        0x00, 0x02, 0x00, 0x01, 0x00, 0x01, 0x00,
        0x0a,        # Byte 7: command type
        0x0a,        # Byte 8: subtype
        0x00, 0x00, 0x05, 0x10,  # Fixed bytes
        cmd_hi,      # Byte 13: mode group
        cmd_lo,      # Byte 14: level/param
        0x07, 0x00,  # Fixed bytes
        0x00         # Checksum (calculated below)
    ])
    cmd[-1] = calculate_checksum(cmd)
    return bytes(cmd)

def build_toggle_command(param):
    """
    Build a toggle command (Pattern B - 14 bytes).
    
    Structure: 00 02 00 01 00 01 00 06 07 00 00 01 [PARAM] [CS]
    
    Args:
        param: Parameter byte
    
    Returns:
        bytes: Command packet
    """
    cmd = bytearray([
        0x00, 0x02, 0x00, 0x01, 0x00, 0x01, 0x00,
        0x06,        # Byte 7: toggle command type
        0x07,        # Byte 8
        0x00, 0x00, 0x01,  # Fixed bytes
        param,       # Byte 12: parameter
        0x00         # Checksum
    ])
    cmd[-1] = calculate_checksum(cmd)
    return bytes(cmd)

# Current state tracking
current_mode = None  # 'fan', 'heat_gear', 'heat_temp'
current_level = 0x0c  # Start at a reasonable default

def set_fan_speed(level):
    """Set fan speed level (approximate 0-15)"""
    global current_level
    cmd_lo = 0x0a + (level * 2)  # Rough approximation
    current_level = cmd_lo
    return build_main_command(0x28, cmd_lo)

def set_heat_level(level):
    """Set heat level in gear mode (approximate 0-15)"""
    global current_level
    cmd_lo = 0x00 + (level * 2)  # Rough approximation
    current_level = cmd_lo
    return build_main_command(0x29, cmd_lo)

# Command definitions based on capture analysis
COMMANDS = {
    'blow_wind_on': lambda: build_main_command(0x28, 0x0c),
    'blow_wind_off': lambda: build_toggle_command(0x06),
    'heating_on': lambda: build_main_command(0x29, 0x00),  # Transitions to 29 series
    'heating_off': lambda: build_main_command(0x2a, 0x1e),
    'high_plateau_on': lambda: build_main_command(0x2a, 0x0d),
    'high_plateau_off': lambda: build_main_command(0x2a, 0x13),
    'auto_start_on': lambda: build_toggle_command(0x06),
    'auto_start_off': lambda: build_toggle_command(0x05),
    
    # Speed/level adjustments (these increment the current level)
    'fan_speed_1': lambda: build_main_command(0x28, 0x0c),
    'fan_speed_2': lambda: build_main_command(0x28, 0x15),
    'fan_speed_3': lambda: build_main_command(0x28, 0x1e),
    
    'heat_level_1': lambda: build_main_command(0x29, 0x0a),
    'heat_level_2': lambda: build_main_command(0x29, 0x13),
    'heat_level_3': lambda: build_main_command(0x29, 0x1e),
}

def decode_status(data):
    """
    Decode status notification from handle 0x0005.
    
    The status is 43 bytes and sent every ~1 second.
    
    Args:
        data: bytes from status characteristic (43 bytes)
    
    Returns:
        dict: Decoded status information
    """
    if len(data) != 43:
        return {'error': 'Invalid status length', 'length': len(data)}
    
    # Decode main state byte
    state_byte = data[20]
    if state_byte == 0x00:
        state = 'OFF'
    elif 0xC0 <= state_byte <= 0xC7:
        state = 'FAN_MODE'
    elif 0x80 <= state_byte <= 0x8F:
        state = 'HEAT_MODE'
    elif 0x43 <= state_byte <= 0x45:
        state = 'UNKNOWN'
    else:
        state = f'UNKNOWN_0x{state_byte:02x}'
    
    status = {
        'raw': data.hex(),
        'length': len(data),
        
        # Main state
        'state': state,
        'state_byte': f'0x{state_byte:02x}',
        
        # Key fields
        'sub_mode': data[21],
        'current_setting': data[22],      # *** CURRENT GEAR/TEMP LEVEL ***
        'body_temp_f': data[25],           # Body/exhaust temperature (approx °F)
        'fan_speed_gear': data[27],        # Fan speed or gear level (3-9)
        'temp_value': data[28],            # Secondary temperature reading
        'ambient_temp_f': data[31],        # Room/ambient temperature (approx °F)
        'flag': data[36],                  # Unknown flag (0 or 1)
        
        # Human-readable summary
        'summary': f"{state} | Setting: {data[22]} | Body: {data[25]}°F | Ambient: {data[31]}°F"
    }
    
    return status

class HeaterController:
    def __init__(self, address):
        self.address = address
        self.client = None
        self.status_callback = None
    
    async def connect(self):
        """Connect to the heater"""
        print(f"Connecting to {self.address}...")
        self.client = BleakClient(self.address)
        await self.client.connect()
        print("Connected!")
        
        # Start listening for status notifications
        await self.client.start_notify(STATUS_CHAR_UUID, self._status_handler)
    
    async def disconnect(self):
        """Disconnect from the heater"""
        if self.client:
            await self.client.disconnect()
            print("Disconnected")
    
    def _status_handler(self, sender, data):
        """Handle incoming status notifications"""
        status = decode_status(data)
        if self.status_callback:
            self.status_callback(status)
        else:
            print(f"Status: {status}")
    
    async def send_command(self, command_name):
        """
        Send a command to the heater.
        
        Args:
            command_name: Name of command from COMMANDS dict
        """
        if command_name not in COMMANDS:
            print(f"Unknown command: {command_name}")
            print(f"Available commands: {', '.join(COMMANDS.keys())}")
            return
        
        cmd_bytes = COMMANDS[command_name]()
        print(f"Sending {command_name}: {cmd_bytes.hex()}")
        
        await self.client.write_gatt_char(CMD_CHAR_UUID, cmd_bytes)
        print("Command sent")
    
    async def get_status(self):
        """Request current status (if supported)"""
        # Some devices need a specific command to request status
        # Others just send notifications automatically
        pass

async def scan_for_heaters(timeout=10.0):
    """Scan for nearby BLE devices"""
    print(f"Scanning for {timeout} seconds...")
    devices = await BleakScanner.discover(timeout=timeout)
    
    print("\nFound devices:")
    for i, device in enumerate(devices):
        print(f"{i}: {device.address} - {device.name}")
    
    return devices

async def main():
    if len(sys.argv) < 2:
        print("Usage: python3 heater_control.py [MAC_ADDRESS]")
        print("\nOr to scan for devices:")
        print("python3 heater_control.py scan")
        sys.exit(1)
    
    if sys.argv[1].lower() == 'scan':
        await scan_for_heaters()
        return
    
    address = sys.argv[1]
    heater = HeaterController(address)
    
    try:
        await heater.connect()
        
        # Example: Send a command
        # await heater.send_command('blow_wind_on')
        # await asyncio.sleep(2)
        # await heater.send_command('blow_wind_off')
        
        # Interactive mode
        print("\nEnter commands (or 'quit' to exit):")
        print(f"Available: {', '.join(COMMANDS.keys())}")
        
        while True:
            cmd = input("> ").strip()
            if cmd.lower() in ['quit', 'exit', 'q']:
                break
            
            if cmd:
                await heater.send_command(cmd)
                await asyncio.sleep(1)
        
    except Exception as e:
        print(f"Error: {e}")
    finally:
        await heater.disconnect()

if __name__ == '__main__':
    asyncio.run(main())
