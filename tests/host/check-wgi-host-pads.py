#!/usr/bin/env python3
"""XInput pads as Windows.Gaming.Input gamepads (wine/dlls/windows.gaming.input); no Wine runs.

Horizon Zero Dawn (build 471, 2026-10-09 15:01) reads its controller only
through Windows.Gaming.Input.Gamepad, which Wine feeds from HID devices alone.
provider.c adds a provider per connected XInput slot.
"""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
wgi = root / 'wine/dlls/windows.gaming.input'


def function(source, signature, closing='\n}\n'):
    start = source.index(signature)
    return source[start:source.index(closing, start) + len(closing)]


with tempfile.TemporaryDirectory(prefix='madeira-wgi-') as directory:
    temporary = Path(directory)
    provider = (wgi / 'provider.c').read_text()

    # The conversion, followed by Wine's own reading code from gamepad.c.
    xstate = function(provider, 'struct madeira_xstate          /* XINPUT_STATE */', '\n};\n')
    axis = function(provider, 'static DOUBLE madeira_host_axis( SHORT value )')
    convert = function(provider, 'static void madeira_host_state(')
    gamepad = (wgi / 'gamepad.c').read_text()
    reading = gamepad[gamepad.index('        impl->state_changed = TRUE;\n'):]
    reading = reading[:reading.index('        value->Timestamp = state.timestamp;')]
    reading = reading.replace('        impl->state_changed = TRUE;\n', '')
    harness = r'''
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint32_t DWORD; typedef uint16_t WORD; typedef uint8_t BYTE; typedef int16_t SHORT;
typedef double DOUBLE; typedef unsigned char BOOLEAN; typedef unsigned int UINT; typedef uint64_t UINT64;
#define ARRAY_SIZE(x) (sizeof(x) / sizeof((x)[0]))
typedef enum
{
    GameControllerSwitchPosition_Center, GameControllerSwitchPosition_Up, GameControllerSwitchPosition_UpRight,
    GameControllerSwitchPosition_Right, GameControllerSwitchPosition_DownRight, GameControllerSwitchPosition_Down,
    GameControllerSwitchPosition_DownLeft, GameControllerSwitchPosition_Left, GameControllerSwitchPosition_UpLeft,
} GameControllerSwitchPosition;
struct WineGameControllerState { UINT64 timestamp; DOUBLE axes[32]; BOOLEAN buttons[128]; GameControllerSwitchPosition switches[4]; };
/* Windows.Gaming.Input.GamepadButtons */
enum { GamepadButtons_Menu = 0x1, GamepadButtons_View = 0x2, GamepadButtons_A = 0x4, GamepadButtons_B = 0x8,
       GamepadButtons_X = 0x10, GamepadButtons_Y = 0x20, GamepadButtons_DPadUp = 0x40, GamepadButtons_DPadDown = 0x80,
       GamepadButtons_DPadLeft = 0x100, GamepadButtons_DPadRight = 0x200, GamepadButtons_LeftShoulder = 0x400,
       GamepadButtons_RightShoulder = 0x800, GamepadButtons_LeftThumbstick = 0x1000,
       GamepadButtons_RightThumbstick = 0x2000 };
struct GamepadReading { UINT64 Timestamp; unsigned Buttons; DOUBLE LeftTrigger, RightTrigger, LeftThumbstickX,
                        LeftThumbstickY, RightThumbstickX, RightThumbstickY; };
#define FAIL(...) do { fprintf(stderr, __VA_ARGS__); exit(1); } while (0)
''' + xstate + axis + convert + r'''
static struct GamepadReading read_pad( WORD buttons, BYTE lt, BYTE rt, SHORT lx, SHORT ly, SHORT rx, SHORT ry )
{
    struct madeira_xstate in = { 1, buttons, lt, rt, lx, ly, rx, ry };
    struct WineGameControllerState state;
    struct GamepadReading reading = {0}, *value = &reading;

    madeira_host_state( &in, &state );
    {
''' + reading + r'''
    }
    return reading;
}

static int near( double a, double b ) { return fabs( a - b ) < 1e-4; }

int main( void )
{
    /* XInput button bits and the GamepadButtons Windows reports for them */
    static const struct { WORD bit; unsigned want; } buttons[] =
    {
        { 0x1000, GamepadButtons_A }, { 0x2000, GamepadButtons_B }, { 0x4000, GamepadButtons_X },
        { 0x8000, GamepadButtons_Y }, { 0x0100, GamepadButtons_LeftShoulder },
        { 0x0200, GamepadButtons_RightShoulder }, { 0x0020, GamepadButtons_View }, { 0x0010, GamepadButtons_Menu },
        { 0x0040, GamepadButtons_LeftThumbstick }, { 0x0080, GamepadButtons_RightThumbstick },
        { 0x0001, GamepadButtons_DPadUp }, { 0x0002, GamepadButtons_DPadDown },
        { 0x0004, GamepadButtons_DPadLeft }, { 0x0008, GamepadButtons_DPadRight },
        { 0x0009, GamepadButtons_DPadUp | GamepadButtons_DPadRight },
        { 0x0006, GamepadButtons_DPadDown | GamepadButtons_DPadLeft },
        { 0x0005, GamepadButtons_DPadUp | GamepadButtons_DPadLeft },
        { 0x000a, GamepadButtons_DPadDown | GamepadButtons_DPadRight },
        { 0x1000 | 0x0200 | 0x0008, GamepadButtons_A | GamepadButtons_RightShoulder | GamepadButtons_DPadRight },
    };
    struct GamepadReading r;
    unsigned i;

    r = read_pad( 0, 0, 0, 0, 0, 0, 0 );
    if (r.Buttons || !near( r.LeftThumbstickX, 0 ) || !near( r.LeftThumbstickY, 0 ) || !near( r.RightThumbstickX, 0 ) ||
        !near( r.RightThumbstickY, 0 ) || r.LeftTrigger != 0 || r.RightTrigger != 0)
        FAIL( "a pad at rest reads %#x %f %f %f %f %f %f\n", r.Buttons, r.LeftThumbstickX, r.LeftThumbstickY,
              r.RightThumbstickX, r.RightThumbstickY, r.LeftTrigger, r.RightTrigger );
    for (i = 0; i < ARRAY_SIZE(buttons); i++)
    {
        r = read_pad( buttons[i].bit, 0, 0, 0, 0, 0, 0 );
        if (r.Buttons != buttons[i].want) FAIL( "XInput %#x reads as %#x, not %#x\n", buttons[i].bit, r.Buttons, buttons[i].want );
    }
    printf( "PASS: every XInput button and d-pad direction reads as the GamepadButtons Windows gives\n" );

    r = read_pad( 0, 0, 0, 32767, 0, 0, 0 );
    if (!near( r.LeftThumbstickX, 1 ) || !near( r.LeftThumbstickY, 0 )) FAIL( "left stick right: %f %f\n", r.LeftThumbstickX, r.LeftThumbstickY );
    r = read_pad( 0, 0, 0, -32768, 0, 0, 0 );
    if (!near( r.LeftThumbstickX, -1 )) FAIL( "left stick left: %f\n", r.LeftThumbstickX );
    r = read_pad( 0, 0, 0, 0, 32767, 0, 0 );
    if (!near( r.LeftThumbstickY, 1 ) || !near( r.LeftThumbstickX, 0 )) FAIL( "left stick up: %f %f\n", r.LeftThumbstickX, r.LeftThumbstickY );
    r = read_pad( 0, 0, 0, 0, -32768, 0, 0 );
    if (!near( r.LeftThumbstickY, -1 )) FAIL( "left stick down: %f\n", r.LeftThumbstickY );
    r = read_pad( 0, 0, 0, 0, 0, 16384, -16384 );
    if (!near( r.RightThumbstickX, 16384 / 32767. ) || !near( r.RightThumbstickY, -0.5 ))
        FAIL( "right stick half right, half down: %f %f\n", r.RightThumbstickX, r.RightThumbstickY );
    r = read_pad( 0, 255, 128, 0, 0, 0, 0 );
    if (!near( r.LeftTrigger, 1 ) || !near( r.RightTrigger, 128 / 255. )) FAIL( "triggers: %f %f\n", r.LeftTrigger, r.RightTrigger );
    printf( "PASS: sticks (up positive, as in XInput and Windows.Gaming.Input) and triggers keep their values\n" );
    return 0;
}
'''
    source = temporary / 'wgi.c'
    source.write_text(harness)
    binary = temporary / 'wgi'
    flags = ['-std=c11', '-Wall', '-Werror']
    if shutil.which(os.environ.get('CC', 'cc')):
        subprocess.run([os.environ.get('CC', 'cc'), *flags, str(source), '-lm', '-o', str(binary)], check=True)
        subprocess.run([str(binary)], check=True)
    else:
        print('SKIP: no C compiler')
