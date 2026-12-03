#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Avatar Forge · 性能悬浮窗
- 无边框、置顶、可拖动
- 显示 GPU 利用率/显存/温度（nvidia-smi）、CPU、内存、当前前台进程
- 右键关闭
"""

import os
import ctypes
import ctypes.wintypes as wt
import subprocess
import threading
import time
import tkinter as tk

BG = "#12141a"
FG = "#e8eaf0"
MUTED = "#8b90a0"
GOOD = "#3ddc84"
WARN = "#ffb020"
BAD = "#ff5c6c"


def smi_query():
    """一次 nvidia-smi 拿多项指标"""
    try:
        out = subprocess.run(
            ["nvidia-smi",
             "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=4,
            creationflags=0x08000000,
        )
        if out.returncode != 0:
            return None
        vals = [v.strip() for v in out.stdout.strip().split(",")]
        return {
            "gpu": float(vals[0]), "vram_used": float(vals[1]),
            "vram_total": float(vals[2]), "temp": float(vals[3]),
        }
    except Exception:
        return None


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", wt.DWORD), ("dwMemoryLoad", wt.DWORD),
        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def mem_info():
    try:
        m = MEMORYSTATUSEX()
        m.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return m.dwMemoryLoad, m.ullTotalPhys, m.ullAvailPhys
    except Exception:
        return 0, 0, 0


class _FILETIME(ctypes.Structure):
    _fields_ = [("lo", wt.DWORD), ("hi", wt.DWORD)]

    def value(self):
        return (self.hi << 32) | self.lo


def cpu_times():
    idle, kern, user = _FILETIME(), _FILETIME(), _FILETIME()
    try:
        ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user))
        return idle.value(), kern.value(), user.value()
    except Exception:
        return 0, 0, 0


def foreground_title():
    try:
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        n = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        ctypes.windll.user32.GetWindowTextW(hwnd, buf, n + 1)
        return buf.value or "-"
    except Exception:
        return "-"


class Overlay(tk.Tk):
    def __init__(self):
        super().__init__()
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg=BG)
        try:
            self.attributes("-alpha", 0.93)
        except Exception:
            pass

        self._drag = (0, 0)
        self._gpu = None
        self._gpu_busy = False
        self._last_cpu = cpu_times()
        self._cpu_pct = 0.0

        wrap = tk.Frame(self, bg=BG, padx=12, pady=8)
        wrap.pack(fill="both", expand=True)

        self.lbl_title = tk.Label(wrap, text="AVATAR FORGE", bg=BG, fg=MUTED,
                                  font=("Consolas", 8, "bold"))
        self.lbl_title.pack(anchor="w")

        self.lbl_gpu = tk.Label(wrap, text="GPU  --", bg=BG, fg=FG, font=("Consolas", 11, "bold"))
        self.lbl_gpu.pack(anchor="w")

        self.lbl_vram = tk.Label(wrap, text="VRAM --", bg=BG, fg=MUTED, font=("Consolas", 9))
        self.lbl_vram.pack(anchor="w")

        self.lbl_cpu = tk.Label(wrap, text="CPU  --", bg=BG, fg=MUTED, font=("Consolas", 9))
        self.lbl_cpu.pack(anchor="w")

        self.lbl_mem = tk.Label(wrap, text="MEM  --", bg=BG, fg=MUTED, font=("Consolas", 9))
        self.lbl_mem.pack(anchor="w")

        self.lbl_win = tk.Label(wrap, text="-", bg=BG, fg=MUTED, font=("Consolas", 8),
                                wraplength=190, justify="left")
        self.lbl_win.pack(anchor="w", pady=(4, 0))

        for w in (self, wrap, self.lbl_title, self.lbl_gpu, self.lbl_vram,
                  self.lbl_cpu, self.lbl_mem, self.lbl_win):
            w.bind("<ButtonPress-1>", self._start_drag)
            w.bind("<B1-Motion>", self._do_drag)
            w.bind("<Button-3>", lambda e: self.destroy())
            w.bind("<Double-Button-1>", lambda e: self.destroy())

        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        self.geometry(f"220x150+{sw - 250}+{sh - 260}")

        self.after(300, self._tick)

    # 拖动
    def _start_drag(self, e):
        self._drag = (e.x_root - self.winfo_x(), e.y_root - self.winfo_y())

    def _do_drag(self, e):
        x = e.x_root - self._drag[0]
        y = e.y_root - self._drag[1]
        self.geometry(f"+{x}+{y}")

    # GPU 在后台线程查，避免卡界面
    def _poll_gpu(self):
        self._gpu_busy = True
        try:
            self._gpu = smi_query()
        finally:
            self._gpu_busy = False

    def _tick(self):
        # CPU
        idle, kern, user = cpu_times()
        li, lk, lu = self._last_cpu
        di, dk, du = idle - li, kern - lk, user - lu
        total = dk + du
        if total > 0:
            self._cpu_pct = max(0.0, min(100.0, (total - di) / total * 100))
        self._last_cpu = (idle, kern, user)

        # 内存
        load, total_b, avail_b = mem_info()
        self.lbl_cpu.config(text="CPU  %3.0f%%" % self._cpu_pct,
                            fg=WARN if self._cpu_pct > 85 else FG)
        if total_b:
            used_gb = (total_b - avail_b) / 1073741824
            tot_gb = total_b / 1073741824
            self.lbl_mem.config(text="MEM  %.1f/%.0f GB  %d%%" % (used_gb, tot_gb, load),
                                fg=WARN if load > 88 else MUTED)

        # GPU
        if not self._gpu_busy:
            threading.Thread(target=self._poll_gpu, daemon=True).start()
        g = self._gpu
        if g:
            self.lbl_gpu.config(text="GPU  %3.0f%%  %2.0f°C" % (g["gpu"], g["temp"]),
                                fg=BAD if g["temp"] > 85 else (WARN if g["gpu"] > 90 else GOOD))
            pct = g["vram_used"] / g["vram_total"] * 100 if g["vram_total"] else 0
            self.lbl_vram.config(text="VRAM %.0f/%.0f MB  %.0f%%" % (
                g["vram_used"], g["vram_total"], pct),
                fg=WARN if pct > 90 else MUTED)
        else:
            self.lbl_gpu.config(text="GPU  n/a", fg=MUTED)

        self.lbl_win.config(text=foreground_title()[:40])
        self.after(1000, self._tick)


if __name__ == "__main__":
    Overlay().mainloop()
