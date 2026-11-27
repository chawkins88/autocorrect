#!/usr/bin/env python3
"""
Phone AutoCorrect for Windows - phone-style autocorrect in every app.

Same brain as the Linux version (phone_autocorrect.py + words.txt, ~59,000 fixes):
  - finished words that aren't real words get swapped for the closest real word
  - at the end of a sentence (. ! ?) or Enter, the whole sentence is proofread
    again: misspellings, "should of" -> "should have", commas, capitals,
    spacing, "i" -> "I", and question marks on questions
  - Shift+Backspace right after a fix = change it back (and remember)
  - it learns from the fixes you make yourself, and which typos you make most
  - Ctrl+Alt+A pause/resume, Ctrl+Alt+X off/on for this app, Ctrl+Alt+Q quit
  - stays off in fullscreen apps and the apps in skip-apps-windows.txt

How it works: a low-level keyboard hook sees every key before the app does.
Normal keys go straight through. When a word or sentence ends, it holds that
one key back, types it itself, then types the fix, so nothing gets out of order.
Needs only Python 3 (no extra packages). Assumes a US keyboard layout.
"""

import ctypes
import ctypes.wintypes as wt
import fnmatch
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import phone_autocorrect as core  # noqa: E402  (shared spelling + sentence code)

LOG_PATH = os.path.join(HERE, "log.txt")
SKIP_PATH = os.path.join(HERE, "skip-apps-windows.txt")

DEFAULT_SKIP = """\
# Apps where Phone AutoCorrect stays off. One program name per line, * works as a wildcard.
# Tip: press Ctrl+Alt+X in any app to add or remove it here.
# Terminals and code editors
windowsterminal.exe
cmd.exe
powershell.exe
pwsh.exe
conhost.exe
code.exe
devenv.exe
notepad++.exe
idea64.exe
pycharm64.exe
# Password managers
keepass*.exe
1password.exe
bitwarden.exe
# Games (fullscreen games are skipped automatically; these cover windowed mode)
steam.exe
*minecraft*
javaw.exe
robloxplayerbeta.exe
epicgameslauncher.exe
"""


def log(*a):
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a) + "\n")
    except OSError:
        pass


core.log = log   # the shared code logs through this too

# ----------------------------- Win32 bits -----------------------------
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WH_KEYBOARD_LL, WH_MOUSE_LL = 13, 14
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x104, 0x105
WM_LBUTTONDOWN, WM_RBUTTONDOWN, WM_MBUTTONDOWN = 0x201, 0x204, 0x207
WM_QUIT = 0x12
LLKHF_INJECTED, LLKHF_EXTENDED = 0x10, 0x01
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP, KEYEVENTF_UNICODE, KEYEVENTF_EXTENDEDKEY = 0x2, 0x4, 0x1
VK_BACK, VK_RETURN, VK_SHIFT, VK_CAPITAL, VK_NUMLOCK = 0x08, 0x0D, 0x10, 0x14, 0x90
MODS = {0x10: "shift", 0xA0: "shift", 0xA1: "shift", 0x11: "ctrl", 0xA2: "ctrl", 0xA3: "ctrl",
        0x12: "alt", 0xA4: "alt", 0xA5: "alt", 0x5B: "win", 0x5C: "win"}
ULONG_PTR = ctypes.c_size_t
LRESULT = ctypes.c_ssize_t


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _INPUTUNION)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]


HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD]
user32.SetWindowsHookExW.restype = wt.HHOOK
user32.CallNextHookEx.argtypes = [wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.SendInput.argtypes = [wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.GetKeyState.restype = ctypes.c_short
user32.GetForegroundWindow.restype = wt.HWND
user32.MonitorFromWindow.restype = wt.HANDLE
user32.MonitorFromWindow.argtypes = [wt.HWND, wt.DWORD]
user32.GetMonitorInfoW.argtypes = [wt.HANDLE, ctypes.POINTER(MONITORINFO)]
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.MessageBoxW.argtypes = [wt.HWND, wt.LPCWSTR, wt.LPCWSTR, wt.UINT]
user32.PostThreadMessageW.argtypes = [wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM]
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
kernel32.CreateMutexW.restype = wt.HANDLE
kernel32.GetModuleHandleW.restype = wt.HMODULE

# US layout: virtual key -> (normal, shifted)
CHARS = {0x20: "  "}
for _c in range(26):
    CHARS[0x41 + _c] = (chr(97 + _c), chr(65 + _c))
for _i, _pair in enumerate(["0)", "1!", "2@", "3#", "4$", "5%", "6^", "7&", "8*", "9("]):
    CHARS[0x30 + _i] = _pair
CHARS.update({0xBA: ";:", 0xBB: "=+", 0xBC: ",<", 0xBD: "-_", 0xBE: ".>", 0xBF: "/?", 0xC0: "`~",
              0xDB: "[{", 0xDC: "\\|", 0xDD: "]}", 0xDE: "'\""})
NUMPAD = {0x60 + i: str(i) for i in range(10)}
NUMPAD[0x6E] = "."
NUMPAD_ALWAYS = {0x6A: "*", 0x6B: "+", 0x6D: "-", 0x6F: "/"}
NAV = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E}   # PgUp..Down arrows, Insert, Delete


def send_keys(events):
    """events: list of (vk, scan, flags)."""
    if not events:
        return
    arr = (INPUT * len(events))()
    for i, (vk, scan, flags) in enumerate(events):
        arr[i].type = INPUT_KEYBOARD
        arr[i].u.ki = KEYBDINPUT(vk, scan, flags, 0, 0)
    user32.SendInput(len(events), arr, ctypes.sizeof(INPUT))


def tap_vk(vk, extended=False):
    f = KEYEVENTF_EXTENDEDKEY if extended else 0
    return [(vk, 0, f), (vk, 0, f | KEYEVENTF_KEYUP)]


def type_text(text):
    ev = []
    for ch in text:
        ev += [(0, ord(ch), KEYEVENTF_UNICODE), (0, ord(ch), KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)]
    return ev


def process_name(hwnd):
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = kernel32.OpenProcess(0x1000, False, pid.value)   # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = wt.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        kernel32.CloseHandle(h)


def is_fullscreen(hwnd):
    if not hwnd or hwnd in (user32.GetDesktopWindow(), user32.GetShellWindow()):
        return False
    r = wt.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return False
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    if not user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, 2), ctypes.byref(mi)):
        return False
    m = mi.rcMonitor
    return r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom


# ----------------------------- the app -----------------------------
class WindowsAutoCorrect:
    def __init__(self):
        self.down = set()          # modifier names held
        self.swallow_up = set()    # key-ups to hold back (keys we typed ourselves)
        self.enabled = True
        self.hwnd = None
        self.app_name = ""
        self.window_allowed = True
        self.load_skip()
        d = core.Dictionary(core.WORDS_PATH)
        self.typist = core.Typist(d, self, self.notify)
        self.pending = []          # what to send at the end of the current key
        self.thread_id = kernel32.GetCurrentThreadId()

    # Typist calls this: erase `erase` characters before the cursor and type `text`
    def replace(self, erase, text):
        self.pending += tap_vk(VK_BACK) * erase if erase else []
        self.pending += type_text(text)
        return True

    def flush(self):
        ev, self.pending = self.pending, []
        if ev:
            # let go of Shift/Ctrl/Alt for a moment so they can't change what we type
            held = [vk for vk in (0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5) if user32.GetAsyncKeyState(vk) & 0x8000]
            send_keys([(vk, 0, KEYEVENTF_KEYUP) for vk in held] + ev + [(vk, 0, 0) for vk in held])

    def notify(self, text):
        log(text)

    # ---------- where it's active ----------
    def load_skip(self):
        if not os.path.exists(SKIP_PATH):
            with open(SKIP_PATH, "w", encoding="utf-8") as fh:
                fh.write(DEFAULT_SKIP)
        with open(SKIP_PATH, encoding="utf-8") as fh:
            self.skip = [l.strip().lower() for l in fh if l.strip() and not l.lstrip().startswith("#")]

    def check_window(self):
        hwnd = user32.GetForegroundWindow()
        if hwnd == self.hwnd:
            return
        self.hwnd = hwnd
        self.app_name = process_name(hwnd)
        skipped = any(fnmatch.fnmatchcase(self.app_name, p) for p in self.skip)
        full = core.PAUSE_IN_FULLSCREEN and is_fullscreen(hwnd) and self.app_name not in ("explorer.exe",)
        self.window_allowed = not skipped and not full
        self.typist.reset(True)
        log("now in: %s - autocorrect %s" % (self.app_name or "?", "ON" if self.window_allowed else "OFF"))

    def active(self):
        return self.enabled and self.window_allowed

    def toggle_skip_app(self):
        c = self.app_name
        if not c:
            return
        with open(SKIP_PATH, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        if c in self.skip:
            lines = [l for l in lines if l.strip().lower() != c]
        else:
            lines.append(c)
        with open(SKIP_PATH, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        self.load_skip()
        self.hwnd = None
        self.check_window()

    # ---------- keys ----------
    def on_key(self, vk, flags, is_down):
        """Return True to block the key (we type it ourselves)."""
        if flags & LLKHF_INJECTED:
            return False                       # our own typing (or another tool's)
        if vk in MODS:
            (self.down.add if is_down else self.down.discard)(MODS[vk])
            return False
        if not is_down:
            if vk in self.swallow_up:
                self.swallow_up.discard(vk)
                return True
            return False
        self.check_window()
        t = self.typist
        shift, ctrl, alt, win = ("shift" in self.down, "ctrl" in self.down, "alt" in self.down, "win" in self.down)

        if ctrl and alt and vk in (0x41, 0x58, 0x51):    # Ctrl+Alt+A / X / Q
            self.swallow_up.add(vk)
            if vk == 0x41:
                self.enabled = not self.enabled
                t.reset(False)
                log("AutoCorrect", "on" if self.enabled else "paused")
            elif vk == 0x58:
                self.toggle_skip_app()
            else:
                user32.PostThreadMessageW(self.thread_id, WM_QUIT, 0, 0)
            return True
        if not self.active():
            return False

        if vk == VK_BACK:
            if shift and not (ctrl or alt or win) and t.undo_ready():
                t.change_back()
                self.swallow_up.add(vk)
                self.flush()
                return True
            if ctrl or alt:
                t.lost_track()
            else:
                t.backspace()                   # held Backspace repeats come here one by one
            return False

        if vk == VK_RETURN:
            if not (shift or ctrl or alt or win):
                t.before_enter()                # proofread the message before it's sent
                if self.pending:
                    extended = bool(flags & LLKHF_EXTENDED)
                    self.pending += tap_vk(VK_RETURN, extended)
                    self.flush()
                    self.swallow_up.add(vk)
                    t.reset(True)
                    return True
                t.reset(True)
            else:
                t.reset(shift)
            return False

        if ctrl or alt or win:
            t.reset(False)                      # shortcuts like Ctrl+V or Alt+Tab
            return False

        ch = None
        caps = bool(user32.GetKeyState(VK_CAPITAL) & 1)
        if vk in CHARS:
            lo, hi = CHARS[vk]
            upper = shift != (caps and lo.isalpha())
            ch = hi if upper else lo
        elif vk in NUMPAD_ALWAYS:
            ch = NUMPAD_ALWAYS[vk]
        elif vk in NUMPAD and user32.GetKeyState(VK_NUMLOCK) & 1:
            ch = NUMPAD[vk]

        if ch is None:
            if vk in (VK_CAPITAL, VK_NUMLOCK, 0x91):
                pass
            elif vk in NAV or vk in NUMPAD:
                t.lost_track()                  # cursor moved
            else:
                t.reset(False)                  # Tab, Esc, F-keys...
            return False

        if ch in core.TERMINATORS:
            # hold this key back, type it ourselves, then any fix - all in one go, in order
            self.pending = type_text(ch)
            t.char(ch)
            self.flush()
            self.swallow_up.add(vk)
            return True
        t.char(ch)
        return False

    def on_mouse(self, msg):
        if msg in (WM_LBUTTONDOWN, WM_RBUTTONDOWN, WM_MBUTTONDOWN):
            self.typist.lost_track()            # a click may have moved the cursor

    # ---------- run ----------
    def run(self):
        app = self

        @HOOKPROC
        def kb_proc(n_code, w_param, l_param):
            if n_code == 0:
                k = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                try:
                    block = app.on_key(k.vkCode, k.flags, w_param in (WM_KEYDOWN, WM_SYSKEYDOWN))
                except Exception as ex:          # never break the keyboard
                    log("error:", repr(ex))
                    app.pending = []
                    block = False
                if block:
                    return 1
            return user32.CallNextHookEx(None, n_code, w_param, l_param)

        @HOOKPROC
        def mouse_proc(n_code, w_param, l_param):
            if n_code == 0:
                try:
                    app.on_mouse(w_param)
                except Exception:
                    pass
            return user32.CallNextHookEx(None, n_code, w_param, l_param)

        self._procs = (kb_proc, mouse_proc)     # keep them alive
        hmod = kernel32.GetModuleHandleW(None)
        kb = user32.SetWindowsHookExW(WH_KEYBOARD_LL, kb_proc, hmod, 0)
        ms = user32.SetWindowsHookExW(WH_MOUSE_LL, mouse_proc, hmod, 0)
        if not kb:
            log("couldn't hook the keyboard, error", ctypes.get_last_error())
            sys.exit(1)
        log("running - Ctrl+Alt+A pause, Ctrl+Alt+X skip this app, Ctrl+Alt+Q quit")
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        user32.UnhookWindowsHookEx(kb)
        if ms:
            user32.UnhookWindowsHookEx(ms)
        log("stopped")


def single_instance():
    kernel32.CreateMutexW(None, False, "Local\\PhoneAutoCorrect")
    if ctypes.get_last_error() == 183:          # ERROR_ALREADY_EXISTS
        log("already running")
        sys.exit(0)


if __name__ == "__main__":
    if os.name != "nt":
        print("This is the Windows version. On Linux use phone_autocorrect.py.")
        sys.exit(1)
    single_instance()
    try:
        with open(LOG_PATH, "w", encoding="utf-8"):
            pass                                 # fresh log each start
        WindowsAutoCorrect().run()
    except Exception as ex:
        log("crashed:", repr(ex))
        user32.MessageBoxW(None, "Phone AutoCorrect stopped:\n%r\n\nSee log.txt" % ex, "Phone AutoCorrect", 0x10)
