"""Локальные признаки смены USB-устройств и экранов. Читаются только метаданные ОС."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys


LIMIT = 512


def _read_bounded(path, limit):
    fd = os.open(
        path,
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_CLOEXEC", 0),
    )
    try:
        stream = os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise
    with stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("unexpected topology file")
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("topology file too large")
    return data


def _linux_usb(root):
    rows = []
    for port in root.iterdir():
        if re.fullmatch(r"[0-9]+-[0-9]+(?:\.[0-9]+)*", port.name):
            number = _read_bounded(port / "devnum", 64).decode("ascii").strip()
            if not number.isdecimal() or len(rows) >= LIMIT:
                raise ValueError("unavailable USB inventory")
            rows.append((port.name, number))
    return rows


def _linux_displays(root):
    rows = []
    for connector in root.iterdir():
        if not re.fullmatch(r"card[0-9]+-.+", connector.name):
            continue
        state = _read_bounded(connector / "status", 64).decode("ascii").strip()
        if state not in {"connected", "disconnected"} or len(rows) >= LIMIT:
            raise ValueError("unknown connector status")
        if state == "connected":
            # EDID может отсутствовать. Серийные номера в отчёт не передаются.
            try:
                edid = _read_bounded(connector / "edid", 4096)
            except FileNotFoundError:
                edid = b""
            rows.append((connector.name, hashlib.sha256(edid).hexdigest()))
    return rows


def _mac_usb():
    kit = ctypes.CDLL("/System/Library/Frameworks/IOKit.framework/IOKit")
    uint = ctypes.c_uint32
    pointer = ctypes.c_void_p
    kit.IOServiceMatching.argtypes = [ctypes.c_char_p]
    kit.IOServiceMatching.restype = pointer
    kit.IOServiceGetMatchingServices.argtypes = [uint, pointer, ctypes.POINTER(uint)]
    kit.IOIteratorNext.argtypes = [uint]
    kit.IOIteratorNext.restype = uint
    kit.IOIteratorIsValid.argtypes = [uint]
    kit.IOIteratorIsValid.restype = ctypes.c_uint
    kit.IORegistryEntryGetRegistryEntryID.argtypes = [uint, ctypes.POINTER(ctypes.c_uint64)]
    kit.IOObjectRelease.argtypes = [uint]
    match = kit.IOServiceMatching(b"IOUSBHostDevice")
    iterator = uint()
    if not match or kit.IOServiceGetMatchingServices(0, match, ctypes.byref(iterator)):
        raise OSError("USB registry unavailable")
    ids = []
    try:
        while device := kit.IOIteratorNext(iterator):
            try:
                ident = ctypes.c_uint64()
                if kit.IORegistryEntryGetRegistryEntryID(device, ctypes.byref(ident)) or len(ids) >= LIMIT:
                    raise OSError("incomplete USB inventory")
                ids.append(ident.value)
            finally:
                kit.IOObjectRelease(device)
        if not kit.IOIteratorIsValid(iterator):
            raise OSError("USB equipment changed during observation")
    finally:
        kit.IOObjectRelease(iterator)
    return ids


def _mac_displays():
    cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
    uint = ctypes.c_uint32
    cg.CGGetOnlineDisplayList.argtypes = [uint, ctypes.POINTER(uint), ctypes.POINTER(uint)]
    displays = (uint * (LIMIT + 1))()
    count = uint()
    if cg.CGGetOnlineDisplayList(len(displays), displays, ctypes.byref(count)) or count.value > LIMIT:
        raise OSError("display inventory unavailable")
    return list(displays[:count.value])


def topology():
    readers = {}
    if sys.platform == "darwin":
        readers = {"usb": _mac_usb, "displays": _mac_displays}
    elif sys.platform.startswith("linux"):
        readers = {"usb": lambda: _linux_usb(Path("/sys/bus/usb/devices")),
                   "displays": lambda: _linux_displays(Path("/sys/class/drm"))}
    groups = {"usb": None, "displays": None}
    for kind, read in readers.items():
        try:
            groups[kind] = sorted(read())
        except (OSError, ValueError, AttributeError):
            pass
    counts = {kind: None if ids is None else len(ids) for kind, ids in groups.items()}
    # Отпечаток сравнивается только внутри работающего CORE.
    digest = hashlib.sha256(json.dumps(groups, sort_keys=True, allow_nan=False).encode("ascii")).hexdigest()
    return counts, digest
