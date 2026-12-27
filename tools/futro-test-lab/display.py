#!/usr/bin/env python3
"""Local-only controls for the currently active Futro X11 test display."""
import argparse
import ctypes as c
import os
from pathlib import Path
import struct
import subprocess
import zlib

ROOT = Path(__file__).resolve().parent
DISPLAY = os.environ.get('DISPLAY', ':0')
env = os.environ.copy()
env['DISPLAY'] = DISPLAY
env['LD_LIBRARY_PATH'] = str(ROOT / 'local/usr/lib/x86_64-linux-gnu') + ':' + env.get('LD_LIBRARY_PATH', '')
xdotool = str(ROOT / 'local/usr/bin/xdotool')


def x11():
    os.environ['DISPLAY'] = DISPLAY
    lib = c.CDLL('libX11.so.6')
    lib.XOpenDisplay.argtypes = [c.c_char_p]
    lib.XOpenDisplay.restype = c.c_void_p
    display = lib.XOpenDisplay(None)
    if not display:
        raise SystemExit(f'Cannot open X display {DISPLAY}; start the graphical session first.')
    return lib, display


def screenshot(path):
    lib, display = x11()
    lib.XDefaultRootWindow.argtypes = [c.c_void_p]
    lib.XDefaultRootWindow.restype = c.c_ulong
    lib.XDefaultScreen.argtypes = [c.c_void_p]
    lib.XDisplayWidth.argtypes = [c.c_void_p, c.c_int]
    lib.XDisplayHeight.argtypes = [c.c_void_p, c.c_int]
    screen = lib.XDefaultScreen(display)
    width, height = lib.XDisplayWidth(display, screen), lib.XDisplayHeight(display, screen)
    lib.XGetImage.argtypes = [c.c_void_p,c.c_ulong,c.c_int,c.c_int,c.c_uint,c.c_uint,c.c_ulong,c.c_int]
    lib.XGetImage.restype = c.c_void_p
    img = lib.XGetImage(display, lib.XDefaultRootWindow(display), 0, 0, width, height, c.c_ulong(-1).value, 2)
    if not img:
        raise SystemExit('XGetImage failed')
    lib.XGetPixel.argtypes = [c.c_void_p,c.c_int,c.c_int]
    lib.XGetPixel.restype = c.c_ulong
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for x in range(width):
            v = lib.XGetPixel(img, x, y)
            rows.extend(((v >> 16) & 255, (v >> 8) & 255, v & 255))
    def chunk(t, data):
        return struct.pack('>I', len(data)) + t + data + struct.pack('>I', zlib.crc32(t + data))
    png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB',width,height,8,2,0,0,0)) + chunk(b'IDAT',zlib.compress(rows, 3)) + chunk(b'IEND',b'')
    path.write_bytes(png)
    lib.XDestroyImage.argtypes = [c.c_void_p]
    lib.XDestroyImage(img)
    print(f'{path}: {width}x{height}; protected or overlay video may be absent')


def wake():
    lib, d = x11()
    ext = c.CDLL('libXext.so.6')
    lib.XResetScreenSaver.argtypes = [c.c_void_p]
    lib.XFlush.argtypes = [c.c_void_p]
    ext.DPMSForceLevel.argtypes = [c.c_void_p,c.c_ushort]
    ext.DPMSForceLevel(d, 0)
    lib.XResetScreenSaver(d)
    lib.XFlush(d)
    print('Wake requested')


def keep_awake():
    """Disable X11 screen blanking and DPMS for the current TV session."""
    lib, d = x11()
    ext = c.CDLL('libXext.so.6')
    lib.XSetScreenSaver.argtypes = [c.c_void_p, c.c_int, c.c_int, c.c_int, c.c_int]
    lib.XSetScreenSaver(d, 0, 0, 0, 0)
    ext.DPMSCapable.argtypes = [c.c_void_p]
    ext.DPMSCapable.restype = c.c_int
    if ext.DPMSCapable(d):
        ext.DPMSDisable.argtypes = [c.c_void_p]
        ext.DPMSForceLevel.argtypes = [c.c_void_p, c.c_ushort]
        ext.DPMSForceLevel(d, 0)
        ext.DPMSDisable(d)
    lib.XResetScreenSaver.argtypes = [c.c_void_p]
    lib.XFlush.argtypes = [c.c_void_p]
    lib.XResetScreenSaver(d)
    lib.XFlush(d)
    print('Disabled X11 screen blanking and DPMS for this session')


p = argparse.ArgumentParser(description=__doc__)
p.add_argument('action', choices=['status','key','screenshot','wake','keep-awake'])
p.add_argument('value', nargs='?', help='Key name or screenshot path')
a = p.parse_args()
if a.action == 'status':
    subprocess.run([xdotool, 'getactivewindow', 'getwindowname'], env=env, check=True)
elif a.action == 'key':
    if not a.value: p.error('key requires an X11 key name, e.g. space or F11')
    subprocess.run([xdotool, 'key', '--clearmodifiers', a.value], env=env, check=True)
elif a.action == 'screenshot':
    if not a.value: p.error('screenshot requires an output path')
    screenshot(Path(a.value))
elif a.action == 'wake':
    wake()
else:
    keep_awake()
