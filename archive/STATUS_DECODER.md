# Diesel Heater Status Message Decoder

## Status Message Structure

The heater sends 43-byte status messages every ~1 second on handle 0x0005 (opcode 0x1b).

## Decoded Fields

Based on analysis of your capture, here are the identified fields:

```
Byte Index | Field Name           | Values Observed | Notes
-----------|---------------------|-----------------|---------------------------
0          | Header              | Always 0x00     | Protocol header
1          | Message Type?       | 0x01, 0x03      | Alternates, might be packet counter
2-19       | Fixed Header        | (constant)      | Protocol overhead
20         | STATE_BYTE          | See below       | Main state indicator
21         | SUB_MODE            | 0x00-0x03       | Sub-state or mode stage
22         | CURRENT_SETTING     | 0x00-0x3f       | Current gear/temp setting
23         | Unknown flag        | 0x01-0x02       |
24         | Fixed               | Always 0x00     |
25         | BODY_TEMP           | 0x6e-0x82       | Body/exhaust temp (110-130°F range)
26         | Fixed               | Always 0x00     |
27         | FAN_SPEED/GEAR      | 0x03-0x09       | Current fan speed or gear level
28         | TEMP_VALUE          | 0x02-0xec       | Temperature reading (wide range)
29-30      | Fixed               | Always 0x00 0x02|
31         | AMBIENT_TEMP        | 0x58, 0x62      | 88°F, 98°F - room temperature?
32-35      | Fixed               | (constant)      |
36         | FLAG                | 0x00, 0x01      | Binary flag (on/off?)
37-41      | Fixed               | (constant)      |
42         | CHECKSUM            | varies          | Message checksum
```

## Key Field Details

### Byte 20: STATE_BYTE (Main State Indicator)

| Value | State | Description |
|-------|-------|-------------|
| 0x00  | OFF   | System is off |
| 0xC0-0xC1 | FAN_MODE | Fan running without heat |
| 0x80-0x87 | HEAT_MODE | Heating active |
| 0x43-0x45 | ? | Unknown intermediate state |

This is the main field to check if the heater is on/off and in what mode.

### Byte 21: SUB_MODE

| Value | Likely Meaning |
|-------|----------------|
| 0x00  | Idle/Off |
| 0x01  | ? |
| 0x02  | Heating mode (steady state) |
| 0x03  | Fan mode or heating startup |

### Byte 22: CURRENT_SETTING (Gear/Temp Level)

**This is the current setpoint!**

Values observed: 0x00, 0x05, 0x06, 0x3e, 0x3f

This appears to be the current gear level or temperature setpoint. When you send "speed up" or "temp up" commands, this value should change to reflect the new setting.

**This is what you need to read to know the current setpoint before adjusting!**

### Byte 25: BODY_TEMP (Body/Exhaust Temperature)

Temperature readings in Fahrenheit (or close to it):
- 0x6e = 110°F
- 0x78 = 120°F  
- 0x82 = 130°F

This appears to be the heater body or exhaust temperature. Useful for monitoring if the heater is actually producing heat.

### Byte 27: FAN_SPEED / GEAR_LEVEL

Range: 3-9 (decimal)

This tracks with speed/gear commands. Likely the actual fan RPM level or gear setting.

### Byte 28: TEMP_VALUE

Wide range: 0x02 (2) to 0xec (236)

Could be:
- Temperature in Celsius × 10
- Temperature in a different scale
- Different sensor reading

Values seen:
- 0x10 (16) = 16°C or 1.6°C?
- 0x38 (56) = 56°C or 5.6°C?
- 0x7e (126) = 126°C or 12.6°C?
- 0x9c (156) = 156°C or 15.6°C?
- 0xca (202) = 202°C or 20.2°C?

### Byte 31: AMBIENT_TEMP

Values observed:
- 0x58 = 88°F
- 0x62 = 98°F

This appears to be the ambient/room temperature. It changed from 88 to 98 during your test, which makes sense as the room warmed up from the heater.

## Reading Current State

To read the current heater state from a status message:

```python
def decode_heater_status(status_bytes):
    """
    Decode a 43-byte status message.
    
    Args:
        status_bytes: bytes object (43 bytes)
    
    Returns:
        dict with decoded fields
    """
    if len(status_bytes) != 43:
        return {'error': 'Invalid status length'}
    
    state_byte = status_bytes[20]
    
    # Determine main state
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
    
    return {
        'state': state,
        'state_byte': f'0x{state_byte:02x}',
        'sub_mode': status_bytes[21],
        'current_setting': status_bytes[22],  # *** CURRENT GEAR/TEMP LEVEL ***
        'body_temp_f': status_bytes[25],      # Body temperature (approx °F)
        'fan_speed_gear': status_bytes[27],   # Fan speed or gear (3-9)
        'temp_value': status_bytes[28],       # Secondary temp reading
        'ambient_temp_f': status_bytes[31],   # Room temperature (approx °F)
        'flag': status_bytes[36],
        'raw_hex': status_bytes.hex()
    }
```

## To Get Current Setpoint for Adjustments

**Problem**: You need to know the current setting to send the right number of UP/DOWN commands.

**Solution**: Read byte 22 (CURRENT_SETTING) from the status message!

```python
async def get_current_setting(heater):
    """
    Wait for a status update and return the current setting.
    
    Returns:
        int: Current gear/temp setting (byte 22)
    """
    # Status updates come every ~1 second, so wait for one
    status = await heater.wait_for_status()  # You'll need to implement this
    return status['current_setting']

async def set_to_specific_level(heater, target_level):
    """
    Set heater to a specific level by sending multiple UP/DOWN commands.
    
    Args:
        heater: HeaterController instance
        target_level: Desired setting level (0-63 based on byte 22 range)
    """
    # Get current level
    current = await get_current_setting(heater)
    
    print(f"Current setting: {current}, Target: {target_level}")
    
    # Calculate how many steps needed
    steps = target_level - current
    
    if steps > 0:
        # Need to go UP
        print(f"Sending {steps} UP commands...")
        for i in range(steps):
            await heater.send_command('heat_level_up')  # or fan_speed_up
            await asyncio.sleep(0.5)  # Wait between commands
            
            # Optional: verify after each step
            new_setting = await get_current_setting(heater)
            print(f"  Step {i+1}/{steps}: Now at {new_setting}")
            
    elif steps < 0:
        # Need to go DOWN
        steps = abs(steps)
        print(f"Sending {steps} DOWN commands...")
        for i in range(steps):
            await heater.send_command('heat_level_down')  # or fan_speed_down
            await asyncio.sleep(0.5)
            
            # Optional: verify after each step
            new_setting = await get_current_setting(heater)
            print(f"  Step {i+1}/{steps}: Now at {new_setting}")
    
    # Final verification
    final = await get_current_setting(heater)
    print(f"Final setting: {final} (target was {target_level})")
    
    if final != target_level:
        print(f"WARNING: Setting is off by {final - target_level}")
        # Could retry here
```

## Monitoring Temperature

```python
async def monitor_temperatures(heater, duration=60):
    """Monitor heater temperatures for a duration"""
    start_time = time.time()
    
    print("Time | State | Body Temp | Ambient | Setting | Fan/Gear")
    print("-" * 60)
    
    while time.time() - start_time < duration:
        status = await heater.wait_for_status()
        
        print(f"{time.time() - start_time:5.1f}s | "
              f"{status['state']:10s} | "
              f"{status['body_temp_f']:3d}°F | "
              f"{status['ambient_temp_f']:3d}°F | "
              f"{status['current_setting']:2d} | "
              f"{status['fan_speed_gear']:2d}")
        
        await asyncio.sleep(1)
```

## Important Notes

1. **Byte 22 (CURRENT_SETTING) is the key!** This tells you the current gear/temp level.

2. **Status updates every ~1 second** - You can wait for the next update to read the current state.

3. **Verify after commands** - After sending UP/DOWN commands, wait for status update to confirm the change took effect.

4. **Temperature readings**:
   - Byte 25: Body/exhaust temp (~110-130°F)
   - Byte 28: Unknown temp reading
   - Byte 31: Ambient/room temp (~88-98°F)

5. **State byte (20)** tells you if heater is off (0x00), in fan mode (0xC0-0xC7), or heating (0x80-0x8F).

## Next Steps

To fully decode all fields, you should:

1. Run the heater through its full range of settings while monitoring byte 22
2. Map each gear/temp level to its byte 22 value
3. Monitor temperatures (bytes 25, 28, 31) during warmup to understand the scale
4. Create a lookup table for precise control

Example:
```
Gear 1 = byte 22 value 0x05
Gear 2 = byte 22 value 0x0a
Gear 3 = byte 22 value 0x0f
... etc
```

Then you can directly send commands to reach any specific gear!
