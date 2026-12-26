from collections import deque
import ctypes
import ctypes.wintypes
import math
import os
import random
import re
import shutil
import subprocess
import sys
import time
import tkinter as tk
from tkinter import filedialog
import psutil

LOADER_PATH = ""
LOADER_NAME = ""
TARGET_PROCESSES = {"VALORANT-Win64-Shipping.exe", "RiotClientServices.exe"}

# Tight normalized bounding box inside the bottom-center "FIND MATCH" button
FIND_MATCH_BOX_NORM = (0.435, 0.895, 0.565, 0.945)
# Flanking dark-navy/slate lobby background boxes (left & right of FIND MATCH)
LOBBY_FLANK_LEFT_NORM = (0.31, 0.895, 0.39, 0.945)
LOBBY_FLANK_RIGHT_NORM = (0.61, 0.895, 0.69, 0.945)
RED_RATIO_THRESHOLD = 0.22
NAVY_RATIO_THRESHOLD = 0.40
LOBBY_CONFIRM_POLLS = 2
COOLDOWN_SECONDS = 10.0

POLL_INTERVAL = 0.8
ANIM_INTERVAL = 0.09

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
kernel32 = ctypes.windll.kernel32

# Explicit 64-bit safe signatures for GDI/User32 handles
user32.FindWindowW.argtypes = [ctypes.wintypes.LPCWSTR, ctypes.wintypes.LPCWSTR]
user32.FindWindowW.restype = ctypes.wintypes.HWND
user32.GetForegroundWindow.restype = ctypes.wintypes.HWND
user32.IsWindowVisible.argtypes = [ctypes.wintypes.HWND]
user32.IsWindowVisible.restype = ctypes.wintypes.BOOL
user32.IsIconic.argtypes = [ctypes.wintypes.HWND]
user32.IsIconic.restype = ctypes.wintypes.BOOL
user32.GetWindowRect.argtypes = [ctypes.wintypes.HWND, ctypes.POINTER(ctypes.wintypes.RECT)]
user32.GetWindowRect.restype = ctypes.wintypes.BOOL
user32.GetDC.argtypes = [ctypes.wintypes.HWND]
user32.GetDC.restype = ctypes.wintypes.HDC
user32.ReleaseDC.argtypes = [ctypes.wintypes.HWND, ctypes.wintypes.HDC]
user32.ReleaseDC.restype = ctypes.c_int
user32.SetForegroundWindow.argtypes = [ctypes.wintypes.HWND]
user32.SetForegroundWindow.restype = ctypes.wintypes.BOOL
user32.BringWindowToTop.argtypes = [ctypes.wintypes.HWND]
user32.BringWindowToTop.restype = ctypes.wintypes.BOOL
user32.ShowWindow.argtypes = [ctypes.wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = ctypes.wintypes.BOOL
user32.GetWindowThreadProcessId.argtypes = [ctypes.wintypes.HWND, ctypes.POINTER(ctypes.wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = ctypes.wintypes.DWORD
user32.AttachThreadInput.argtypes = [ctypes.wintypes.DWORD, ctypes.wintypes.DWORD, ctypes.wintypes.BOOL]
user32.AttachThreadInput.restype = ctypes.wintypes.BOOL
user32.GetWindowTextW.argtypes = [ctypes.wintypes.HWND, ctypes.wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.wintypes.BOOL, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)
user32.EnumWindows.argtypes = [WNDENUMPROC, ctypes.wintypes.LPARAM]
user32.EnumWindows.restype = ctypes.wintypes.BOOL
user32.keybd_event.argtypes = [
    ctypes.wintypes.BYTE,
    ctypes.wintypes.BYTE,
    ctypes.wintypes.DWORD,
    ctypes.c_size_t,
]
user32.keybd_event.restype = None

gdi32.CreateCompatibleDC.argtypes = [ctypes.wintypes.HDC]
gdi32.CreateCompatibleDC.restype = ctypes.wintypes.HDC
gdi32.CreateCompatibleBitmap.argtypes = [ctypes.wintypes.HDC, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = ctypes.wintypes.HBITMAP
gdi32.SelectObject.argtypes = [ctypes.wintypes.HDC, ctypes.wintypes.HGDIOBJ]
gdi32.SelectObject.restype = ctypes.wintypes.HGDIOBJ
gdi32.BitBlt.argtypes = [
    ctypes.wintypes.HDC,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.wintypes.HDC,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.wintypes.DWORD,
]
gdi32.BitBlt.restype = ctypes.wintypes.BOOL
gdi32.GetDIBits.argtypes = [
    ctypes.wintypes.HDC,
    ctypes.wintypes.HBITMAP,
    ctypes.wintypes.UINT,
    ctypes.wintypes.UINT,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.wintypes.UINT,
]
gdi32.GetDIBits.restype = ctypes.c_int
gdi32.DeleteObject.argtypes = [ctypes.wintypes.HGDIOBJ]
gdi32.DeleteObject.restype = ctypes.wintypes.BOOL
gdi32.DeleteDC.argtypes = [ctypes.wintypes.HDC]
gdi32.DeleteDC.restype = ctypes.wintypes.BOOL

kernel32.GetStdHandle.argtypes = [ctypes.wintypes.DWORD]
kernel32.GetStdHandle.restype = ctypes.wintypes.HANDLE
kernel32.GetConsoleMode.argtypes = [ctypes.wintypes.HANDLE, ctypes.POINTER(ctypes.wintypes.DWORD)]
kernel32.GetConsoleMode.restype = ctypes.wintypes.BOOL
kernel32.SetConsoleMode.argtypes = [ctypes.wintypes.HANDLE, ctypes.wintypes.DWORD]
kernel32.SetConsoleMode.restype = ctypes.wintypes.BOOL
kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = ctypes.wintypes.DWORD

KEYEVENTF_KEYUP = 0x0002
VK_BACK = 0x08
VK_1 = 0x31
VK_RETURN = 0x0D

SRCCOPY = 0x00CC0020
BI_RGB = 0
DIB_RGB_COLORS = 0


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", ctypes.wintypes.DWORD),
        ("biWidth", ctypes.c_long),
        ("biHeight", ctypes.c_long),
        ("biPlanes", ctypes.wintypes.WORD),
        ("biBitCount", ctypes.wintypes.WORD),
        ("biCompression", ctypes.wintypes.DWORD),
        ("biSizeImage", ctypes.wintypes.DWORD),
        ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long),
        ("biClrUsed", ctypes.wintypes.DWORD),
        ("biClrImportant", ctypes.wintypes.DWORD),
    ]


# Stark monochrome palette (pure black cmd.exe + high-contrast white/silver/ash)
PURE_WHITE = "\033[38;5;231m"
SILVER = "\033[38;5;250m"
MID_GRAY = "\033[38;5;244m"
ASH = "\033[38;5;240m"
SHADOW = "\033[38;5;235m"
RESET = "\033[0m"
CLEAR_LINE = "\033[K"
HOME = "\033[H"
HIDE_CURSOR = "\033[?25l"
SHOW_CURSOR = "\033[?25h"

ANSI_RE = re.compile(r"\033\[[0-9;]*m")

RAMP = " ..::-//=+oO0@"
COL_MONO = (232, 234, 236, 238, 240, 242, 244, 246, 248, 250, 252, 254, 255, 231)

BANNER_LINES = [
    f"{PURE_WHITE}███████╗███╗   ██╗██╗███████╗███████╗███████╗██████╗ ",
    f"{SILVER}██╔════╝████╗  ██║██║██╔════╝██╔════╝██╔════╝██╔══██╗",
    f"{MID_GRAY}███████╗██╔██╗ ██║██║█████╗  █████╗  █████╗  ██████╔╝",
    f"{ASH}╚════██║██║╚██╗██║██║██╔══╝  ██╔══╝  ██╔══╝  ██╔══██╗",
    f"{SHADOW}███████║██║ ╚████║██║██║     ██║     ███████╗██║  ██║",
    f"{SHADOW}╚══════╝╚═╝  ╚═══╝╚═╝╚═╝     ╚═╝     ╚══════╝╚═╝  ╚═╝",
]

SPINNER = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]


def visible_len(text: str) -> int:
    return len(ANSI_RE.sub("", text))


def center_line(text: str, width: int) -> str:
    pad = max(0, (width - visible_len(text)) // 2)
    return (" " * pad) + text + RESET + CLEAR_LINE


def enable_dpi_and_ansi() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    handle = kernel32.GetStdHandle(-11)
    mode = ctypes.c_ulong()
    if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
        kernel32.SetConsoleMode(handle, mode.value | 0x0004)


def timestamp() -> str:
    return time.strftime("%H:%M:%S")


def is_loader_running() -> bool:
    for proc in psutil.process_iter(["name"]):
        try:
            name = (proc.info["name"] or "").lower()
            if name == LOADER_NAME:
                return True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return False


def is_valorant_running() -> bool:
    for proc in psutil.process_iter(["name"]):
        try:
            if proc.info["name"] in TARGET_PROCESSES:
                return True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return False


def find_valorant_hwnd() -> int:
    for class_name, title in (
        (None, "VALORANT  "),
        (None, "VALORANT"),
        ("UnrealWindow", None),
    ):
        hwnd = user32.FindWindowW(class_name, title)
        if hwnd and user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd):
            return hwnd
    return 0


def sample_region_ratios(x1: int, y1: int, x2: int, y2: int, step: int = 4) -> tuple[float, float]:
    w = max(1, x2 - x1)
    h = max(1, y2 - y1)

    hdc_screen = user32.GetDC(0)
    if not hdc_screen:
        return 0.0, 0.0

    hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
    hbmp = gdi32.CreateCompatibleBitmap(hdc_screen, w, h)
    if not hdc_mem or not hbmp:
        if hbmp:
            gdi32.DeleteObject(hbmp)
        if hdc_mem:
            gdi32.DeleteDC(hdc_mem)
        user32.ReleaseDC(0, hdc_screen)
        return 0.0, 0.0

    old_obj = gdi32.SelectObject(hdc_mem, hbmp)
    gdi32.BitBlt(hdc_mem, 0, 0, w, h, hdc_screen, x1, y1, SRCCOPY)

    bmi = BITMAPINFOHEADER()
    bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.biWidth = w
    bmi.biHeight = -h
    bmi.biPlanes = 1
    bmi.biBitCount = 32
    bmi.biCompression = BI_RGB

    buf_size = w * h * 4
    buf = (ctypes.c_ubyte * buf_size)()
    gdi32.GetDIBits(hdc_mem, hbmp, 0, h, buf, ctypes.byref(bmi), DIB_RGB_COLORS)

    gdi32.SelectObject(hdc_mem, old_obj)
    gdi32.DeleteObject(hbmp)
    gdi32.DeleteDC(hdc_mem)
    user32.ReleaseDC(0, hdc_screen)

    total = 0
    red_hits = 0
    navy_hits = 0
    for y in range(0, h, step):
        row = y * w * 4
        for x in range(0, w, step):
            idx = row + x * 4
            b = buf[idx]
            g = buf[idx + 1]
            r = buf[idx + 2]
            total += 1
            if r > 170 and g < 125 and b < 140:
                red_hits += 1
            elif r < 95 and g < 110 and b < 135:
                navy_hits += 1

    if not total:
        return 0.0, 0.0
    return red_hits / total, navy_hits / total


def _box_coords(
    rect: ctypes.wintypes.RECT, w: int, h: int, norm: tuple[float, float, float, float]
) -> tuple[int, int, int, int]:
    return (
        int(rect.left + w * norm[0]),
        int(rect.top + h * norm[1]),
        int(rect.left + w * norm[2]),
        int(rect.top + h * norm[3]),
    )


def get_find_match_red_ratio() -> tuple[bool, float]:
    hwnd = find_valorant_hwnd()
    if not hwnd:
        return False, 0.0

    rect = ctypes.wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return False, 0.0

    w = rect.right - rect.left
    h = rect.bottom - rect.top
    if w < 800 or h < 600:
        return False, 0.0

    btn_red, _ = sample_region_ratios(*_box_coords(rect, w, h, FIND_MATCH_BOX_NORM), step=4)
    if btn_red < RED_RATIO_THRESHOLD:
        return False, btn_red

    left_red, left_navy = sample_region_ratios(*_box_coords(rect, w, h, LOBBY_FLANK_LEFT_NORM), step=6)
    right_red, right_navy = sample_region_ratios(*_box_coords(rect, w, h, LOBBY_FLANK_RIGHT_NORM), step=6)
    flanks_ok = (
        left_red < 0.08
        and right_red < 0.08
        and left_navy >= NAVY_RATIO_THRESHOLD
        and right_navy >= NAVY_RATIO_THRESHOLD
    )
    return flanks_ok, btn_red


def find_loader_hwnd(pid: int) -> int:
    found = 0
    buf = ctypes.create_unicode_buffer(256)

    @WNDENUMPROC
    def _enum_cb(hwnd: int, _lparam: int) -> bool:
        nonlocal found
        if not user32.IsWindowVisible(hwnd):
            return True
        win_pid = ctypes.wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(win_pid))
        if win_pid.value == pid:
            found = hwnd
            return False
        if user32.GetWindowTextW(hwnd, buf, 256) > 0:
            if LOADER_NAME in buf.value.lower():
                found = hwnd
                return False
        return True

    user32.EnumWindows(_enum_cb, 0)
    return found


def force_foreground(hwnd: int) -> None:
    if not hwnd:
        return
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    fg = user32.GetForegroundWindow()
    cur_tid = kernel32.GetCurrentThreadId()
    fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    attached = False
    if fg_tid and fg_tid != cur_tid:
        attached = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(cur_tid, fg_tid, False)


def wait_for_loader_hwnd(pid: int, previous_hwnd: int, timeout: float = 3.0) -> int:
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        hwnd = find_loader_hwnd(pid)
        if hwnd:
            return hwnd
        fg = user32.GetForegroundWindow()
        if fg and fg != previous_hwnd:
            return fg
        time.sleep(0.04)
    return user32.GetForegroundWindow()


def send_vk(vk_code: int, hold: float = 0.015) -> None:
    user32.keybd_event(vk_code, 0, 0, 0)
    time.sleep(hold)
    user32.keybd_event(vk_code, 0, KEYEVENTF_KEYUP, 0)


def launch_and_select(logs: deque[str]) -> bool:
    if not os.path.isfile(LOADER_PATH):
        logs.append(f"{ASH}[{timestamp()}]{RESET} {PURE_WHITE}[-]{RESET} Target binary missing: {LOADER_PATH}")
        return False

    before_hwnd = user32.GetForegroundWindow()
    try:
        proc = subprocess.Popen([LOADER_PATH], creationflags=subprocess.CREATE_NEW_CONSOLE)
    except OSError as exc:
        logs.append(f"{ASH}[{timestamp()}]{RESET} {PURE_WHITE}[-]{RESET} Spawn fault: {exc}")
        return False

    hwnd = wait_for_loader_hwnd(proc.pid, before_hwnd, timeout=3.0)
    force_foreground(hwnd)

    # Allow loader login + menu ("1 - Start Program" / "Choose:") to finish rendering
    time.sleep(1.1)
    force_foreground(hwnd)
    time.sleep(0.08)

    # Clear any stray buffered character before typing "1" + Enter
    send_vk(VK_BACK, hold=0.015)
    time.sleep(0.02)
    send_vk(VK_BACK, hold=0.015)
    time.sleep(0.03)
    send_vk(VK_1, hold=0.02)
    time.sleep(0.05)
    send_vk(VK_RETURN, hold=0.02)
    return True


def build_sweep_bar(width: int, frame: int) -> str:
    span = max(8, width)
    period = (span - 3) * 2
    pos = frame % period
    if pos >= span - 3:
        pos = period - pos
    cells = []
    for i in range(span):
        if i == pos + 1:
            cells.append(f"{PURE_WHITE}█")
        elif i in (pos, pos + 2):
            cells.append(f"{SILVER}▓")
        elif i in (pos - 1, pos + 3):
            cells.append(f"{MID_GRAY}▒")
        else:
            cells.append(f"{SHADOW}░")
    return "".join(cells) + RESET


class TorusRenderer:
    """High-contrast monochrome 3D torus + dual orbiting rings."""

    def __init__(self, width: int = 72, height: int = 18) -> None:
        self.w = width
        self.h = height
        self.glow = [0.0] * (width * height)
        self.depth = [0.0] * (width * height)
        self.rng = random.Random()
        self.u_steps = [i * 0.12 for i in range(53)]
        self.v_steps = [i * 0.24 for i in range(27)]

    def resize(self, width: int, height: int) -> None:
        if width != self.w or height != self.h:
            self.w = width
            self.h = height
            self.glow = [0.0] * (width * height)
            self.depth = [0.0] * (width * height)

    def render_rows(self, t: float) -> list[str]:
        w, h = self.w, self.h
        glow, depth = self.glow, self.depth
        for i in range(w * h):
            glow[i] *= 0.70
            depth[i] = 0.0

        ca, sa = math.cos(t * 1.0), math.sin(t * 1.0)
        cb, sb = math.cos(t * 0.55), math.sin(t * 0.55)
        scale = min(w * 0.5, h * 1.0) * 2.35
        hw = w * 0.5
        hh = h * 0.5

        def plot(x: float, y: float, z: float, light: float) -> None:
            y1 = y * ca - z * sa
            z1 = y * sa + z * ca
            x2 = x * cb - y1 * sb
            y2 = x * sb + y1 * cb
            inv = 1.0 / (z1 + 7.0)
            px = int(hw + scale * inv * x2 * 1.25)
            py = int(hh - scale * inv * y2 * 0.52)
            if px < 0 or py < 0 or px >= w or py >= h:
                return
            idx = py * w + px
            if inv <= depth[idx]:
                return
            depth[idx] = inv
            fog = max(0.25, min(1.0, (inv - 0.09) * 11.0))
            v = max(0.08, min(1.0, light * fog))
            if v > glow[idx]:
                glow[idx] = v

        for u in self.u_steps:
            cu, su = math.cos(u), math.sin(u)
            for v in self.v_steps:
                cv, sv = math.cos(v), math.sin(v)
                r = 1.7 + 0.65 * cv
                nx, ny, nz = cv * cu, cv * su, sv
                ny1 = ny * ca - nz * sa
                nz1 = ny * sa + nz * ca
                ny2 = nx * sb + ny1 * cb
                lit = 0.18 + 0.75 * max(0.0, ny2 * 0.6 - nz1 * 0.8)
                plot(r * cu, r * su, 0.65 * sv, lit)

        for k in range(24):
            a = k * 6.283185 / 24.0 + t * 1.65
            ca_k, sa_k = math.cos(a), math.sin(a)
            s3 = 0.4 * math.sin(a * 3.0)
            plot(3.3 * ca_k, s3, 3.3 * sa_k, 1.0)
            plot(s3, 3.0 * math.cos(-a), 3.0 * math.sin(-a), 0.85)

        for _ in range(3):
            idx = self.rng.randrange(w * h)
            if glow[idx] < 0.05:
                glow[idx] = 0.28

        ramp_max = len(RAMP) - 1
        rows: list[str] = []
        for y in range(h):
            last = -1
            parts: list[str] = []
            row_off = y * w
            for x in range(w):
                n = int(glow[row_off + x] * ramp_max)
                if n > 0:
                    c = COL_MONO[n]
                    if c != last:
                        last = c
                        parts.append(f"\033[38;5;{c}m")
                parts.append(RAMP[n])
            rows.append("".join(parts) + RESET)
        return rows


def render_hud(
    frame: int,
    t: float,
    torus: TorusRenderer,
    val_running: bool,
    on_lobby: bool,
    red_pct: int,
    armed: bool,
    cooldown_rem: float,
    logs: deque[str],
) -> None:
    term = shutil.get_terminal_size((100, 34))
    term_w, term_h = term.columns, term.lines
    spin = SPINNER[frame % len(SPINNER)]

    if on_lobby:
        state_lbl = "LOBBY LOCKED"
        detail_lbl = f"CD {cooldown_rem:02.0f}s" if cooldown_rem > 0 else "TARGET ACQUIRED"
    elif val_running:
        state_lbl = "SNIFFING"
        detail_lbl = "WATCHING FIND MATCH"
    else:
        state_lbl = "SNIFFING"
        detail_lbl = "AWAITING TARGET"

    mini_sweep = build_sweep_bar(10, frame)
    status_pill = (
        f"{PURE_WHITE}{spin}{RESET} {SHADOW}[{mini_sweep}{SHADOW}]{RESET} "
        f"{PURE_WHITE}{state_lbl}{RESET} {SHADOW}│{RESET} "
        f"{SILVER}RED {red_pct:02d}%{RESET} {SHADOW}│{RESET} "
        f"{MID_GRAY}{detail_lbl}{RESET}"
    )

    view_w = max(48, term_w - 2)
    view_h = max(14, term_h - 10)
    torus.resize(view_w, view_h)
    torus_rows = torus.render_rows(t)

    proc_tag = f"{PURE_WHITE}ONLINE{RESET}" if val_running else f"{ASH}OFFLINE{RESET}"
    arm_tag = f"{PURE_WHITE}ARMED{RESET}" if armed else f"{MID_GRAY}LOCKED{RESET}"
    hook_bar = (
        f"{SHADOW}[{RESET} {MID_GRAY}gdi32!BitBlt{RESET} {proc_tag} {SHADOW}│{RESET} "
        f"{MID_GRAY}user32!FindWindowW{RESET} {arm_tag} {SHADOW}]{RESET}"
    )

    lines = [
        *[center_line(line, term_w) for line in BANNER_LINES],
        center_line(status_pill, term_w),
        *[center_line(row, term_w) for row in torus_rows],
        center_line(hook_bar, term_w),
    ]

    for entry in logs:
        lines.append(center_line(entry, term_w))

    sys.stdout.write(HOME + "\n".join(lines) + f"\n{CLEAR_LINE}")
    sys.stdout.flush()


def detect_terminal() -> str:
    """Detect whether the script is running in Windows Terminal, PowerShell, or cmd."""
    if "WT_SESSION" in os.environ:
        return "windows_terminal"
    try:
        parent = psutil.Process(os.getppid()).name().lower()
        if parent in ("powershell.exe", "pwsh.exe"):
            return "powershell"
        if parent == "cmd.exe":
            return "cmd"
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        pass
    return "unknown"


def clear_screen() -> None:
    term = detect_terminal()
    if term in ("windows_terminal", "powershell"):
        sys.stdout.write("\033[2J\033[H")
        sys.stdout.flush()
    elif os.name == "nt":
        os.system("cls")
    else:
        os.system("clear")


def select_loader_path() -> str | None:
    """Open a folder picker dialog and find a 10-character .exe in that folder."""
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    folder = filedialog.askdirectory(title="Select folder containing the loader .exe")
    root.destroy()

    if not folder:
        return None

    matches: list[str] = []
    for entry in os.scandir(folder):
        if entry.is_file() and entry.name.lower().endswith(".exe"):
            stem, _ = os.path.splitext(entry.name)
            if len(stem) == 10:
                matches.append(entry.path)

    if not matches:
        return ""

    return max(matches, key=os.path.getmtime)


def main() -> None:
    global LOADER_PATH, LOADER_NAME
    enable_dpi_and_ansi()
    clear_screen()

    selected = select_loader_path()
    if selected is None:
        print("No folder selected. Exiting.")
        return
    if selected == "":
        print("No 10-character .exe found in the selected folder. Exiting.")
        return

    LOADER_PATH = os.path.normpath(selected)
    LOADER_NAME = os.path.basename(LOADER_PATH).lower()

    logs: deque[str] = deque(maxlen=1)
    logs.append(f"{ASH}[{timestamp()}]{RESET} {SILVER}[*]{RESET} gdi32!BitBlt + user32!FindWindowW armed ({COOLDOWN_SECONDS:.0f}s gate).")

    torus = TorusRenderer(width=72, height=18)
    lobby_armed = True
    confirm_streak = 0
    last_trigger = -COOLDOWN_SECONDS
    last_poll = 0.0
    val_running = False
    on_lobby = False
    red_ratio = 0.0
    frame = 0
    t0 = time.perf_counter()

    sys.stdout.write(HIDE_CURSOR)
    sys.stdout.flush()

    try:
        while True:
            now = time.monotonic()
            if (now - last_poll) >= POLL_INTERVAL:
                val_running = is_valorant_running()
                on_lobby = False
                red_ratio = 0.0
                if val_running:
                    on_lobby, red_ratio = get_find_match_red_ratio()
                last_poll = now

                if on_lobby:
                    confirm_streak += 1
                    if lobby_armed and confirm_streak >= LOBBY_CONFIRM_POLLS and (now - last_trigger) >= COOLDOWN_SECONDS:
                        if is_loader_running():
                            logs.append(f"{ASH}[{timestamp()}]{RESET} {MID_GRAY}[~]{RESET} Hook matched, handle already resident.")
                        else:
                            logs.append(f"{ASH}[{timestamp()}]{RESET} {PURE_WHITE}[+]{RESET} Match signature hit. Spawning handle...")
                            render_hud(
                                frame,
                                time.perf_counter() - t0,
                                torus,
                                val_running,
                                on_lobby,
                                int(round(red_ratio * 100)),
                                lobby_armed,
                                0.0,
                                logs,
                            )
                            if launch_and_select(logs):
                                logs.append(f"{ASH}[{timestamp()}]{RESET} {PURE_WHITE}[+]{RESET} Dispatch complete (1 + ENTER). Rearms post-lobby.")
                        last_trigger = time.monotonic()
                        lobby_armed = False
                else:
                    confirm_streak = 0
                    lobby_armed = True

            red_pct = int(round(red_ratio * 100))
            cooldown_rem = max(0.0, COOLDOWN_SECONDS - (now - last_trigger))
            render_hud(frame, time.perf_counter() - t0, torus, val_running, on_lobby, red_pct, lobby_armed, cooldown_rem, logs)

            frame += 1
            time.sleep(ANIM_INTERVAL)

    except KeyboardInterrupt:
        term_w = shutil.get_terminal_size((100, 30)).columns
        sys.stdout.write("\n" + center_line(f"{SILVER}[!]{RESET} Hooks detached.", term_w) + "\n")
    finally:
        sys.stdout.write(SHOW_CURSOR + RESET)
        sys.stdout.flush()


if __name__ == "__main__":
    main()
