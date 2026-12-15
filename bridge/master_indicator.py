"""Read only paired MASTER button regions on the visible two-deck Windows layout."""
import ctypes as c
from ctypes import wintypes as w
import struct

import numpy as np


def _crop(hwnd, x, y, width, height):
    user, gdi = c.windll.user32, c.windll.gdi32
    for func in (user.GetDC, gdi.CreateCompatibleDC, gdi.CreateDIBSection, gdi.SelectObject):
        func.restype = c.c_void_p
    src = w.HDC(user.GetDC(hwnd))
    if not src:
        return
    dst = w.HDC(gdi.CreateCompatibleDC(src))
    bits = c.c_void_p()
    info = struct.pack("<IiiHHIIiiII", 40, width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
    bmp = w.HBITMAP(gdi.CreateDIBSection(src, info, 0, c.byref(bits), None, 0))
    try:
        if not dst or not bmp or not bits.value:
            return
        old = w.HANDLE(gdi.SelectObject(dst, bmp))
        try:
            if gdi.BitBlt(dst, 0, 0, width, height, src, x, y, 0x00CC0020):
                gdi.GdiFlush()
                return np.frombuffer(c.string_at(bits, width * height * 4), np.uint8).reshape(height, width, 4)
        finally:
            gdi.SelectObject(dst, old)
    finally:
        if bmp:
            gdi.DeleteObject(bmp)
        if dst:
            gdi.DeleteDC(dst)
        user.ReleaseDC(hwnd, src)


def read_side(pid):
    layout = locate(pid)
    if layout:
        return layout[0]


def locate(pid):
    user = c.windll.user32
    user.FindWindowW.restype = c.c_void_p
    hwnd = w.HWND(user.FindWindowW(None, "rekordbox"))
    owner = w.DWORD()
    user.GetWindowThreadProcessId(hwnd, c.byref(owner))
    if not hwnd or owner.value != pid or user.IsIconic(hwnd) or not user.IsWindowVisible(hwnd):
        return
    rect = w.RECT()
    if not user.GetClientRect(hwnd, c.byref(rect)) or rect.right < 1100:
        return
    scale = user.GetDpiForWindow(hwnd) / 96
    if not 1 <= scale <= 3:
        return
    width, height = int(159 * scale), int(164 * scale)
    y = int(230 * scale)
    if rect.bottom < y + height:
        return
    pair = [_crop(hwnd, edge - width, y, width, height) for edge in (rect.right // 2, rect.right)]
    if all(a is not None for a in pair):
        match = _buttons(*pair)
        if match:
            side, row = match
            return side, hwnd, rect.right, y + row, scale


def detect(left, right):
    match = _buttons(left, right)
    if match:
        return match[0]


def _buttons(left, right):
    """Require matched button outlines AND the same centered white caption."""
    if left.shape != right.shape:
        return None
    scale = left.shape[1] / 159
    h, width = round(12 * scale), round(68 * scale)
    if h < 10 or len(left) <= h:
        return None
    buttons = []
    for region, gap in ((left, 64), (right, 9)):
        x = region.shape[1] - round(gap * scale) - width
        button = region[:, x:x+width, :3].astype(int)
        b, g, r = button.transpose(2, 0, 1)
        blue = (b > 120) & (b-r > 55) & (b-g > 30)
        grey = (abs(b-r) < 10) & (abs(b-g) < 10) & (b > 67) & (b < 145)
        outlines = []
        for mask in (blue, grey):
            horizontal = mask.mean(axis=1) > .91
            outlines.append(horizontal[:-h] & horizontal[h:])
        buttons.append((*outlines, button.min(axis=2) > 155))
    lb, lg, lt = buttons[0]
    rb, rg, rt = buttons[1]
    rows = np.flatnonzero((lb & rg) | (lg & rb))
    if not len(rows) or rows[-1] - rows[0] > 2:
        return None
    y = int(rows[0])
    a, b = lt[y+1:y+h], rt[y+1:y+h]
    margin = round(8 * scale)
    if (not .07 < a.mean() < .32 or not .07 < b.mean() < .32
            or a[:, :margin].any() or a[:, -margin:].any()
            or (a != b).mean() > .04):
        return None
    return (1 if lb[y] else 2), y
