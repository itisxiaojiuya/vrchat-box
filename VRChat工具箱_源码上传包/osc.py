#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Avatar Forge · VRChat OSC 模块
- 极简 OSC 编码（只用标准库）
- 聊天框发送、输入状态、轮播状态文本
- 变量取真实数据：GPU/CPU/内存/时间
"""

import socket
import struct
import time

import overlay  # 复用里面的 smi_query / mem_info / cpu_times

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9000


def _pad(b):
    """OSC 字符串要 4 字节对齐"""
    return b + b"\x00" * (4 - (len(b) % 4))


def _osc_string(s):
    return _pad(s.encode("utf-8"))


def _osc_float(f):
    return struct.pack(">f", float(f))


def _osc_int(i):
    return struct.pack(">i", int(i))


def build_message(address, *args):
    """拼一条 OSC 消息"""
    out = _osc_string(address)
    tags = ","
    payload = b""
    for a in args:
        if isinstance(a, bool):
            tags += "T" if a else "F"
        elif isinstance(a, int):
            tags += "i"
            payload += _osc_int(a)
        elif isinstance(a, float):
            tags += "f"
            payload += _osc_float(a)
        else:
            tags += "s"
            payload += _osc_string(str(a))
    out += _osc_string(tags)
    out += payload
    return out


def send(address, *args, host=DEFAULT_HOST, port=DEFAULT_PORT):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.sendto(build_message(address, *args), (host, port))
        return True
    except Exception:
        return False


def send_chatbox(text, immediate=True, sound=True, host=DEFAULT_HOST, port=DEFAULT_PORT):
    """发到 VRChat 聊天框（上限 144 字）"""
    text = str(text or "")[:144]
    if not text.strip():
        return False
    return send("/chatbox/input", text, bool(immediate), bool(sound), host=host, port=port)


def send_typing(on, host=DEFAULT_HOST, port=DEFAULT_PORT):
    return send("/chatbox/typing", bool(on), host=host, port=port)


# ---------------- 变量替换 ----------------
_prev_cpu = None


def cpu_percent():
    global _prev_cpu
    cur = overlay.cpu_times()
    if _prev_cpu is None:
        _prev_cpu = cur
        return 0.0
    li, lk, lu = _prev_cpu
    di, dk, du = cur[0] - li, cur[1] - lk, cur[2] - lu
    total = dk + du
    _prev_cpu = cur
    if total <= 0:
        return 0.0
    return max(0.0, min(100.0, (total - di) / total * 100))


_HR_PROVIDER = None


def set_hr_provider(fn):
    """由 main.py 注入：返回当前心率（整数）或 0"""
    global _HR_PROVIDER
    _HR_PROVIDER = fn


def _heart_rate():
    try:
        if _HR_PROVIDER:
            v = _HR_PROVIDER()
            if v:
                return str(int(v))
    except Exception:
        pass
    return "-"


def current_vars():
    """当前所有可用变量"""
    v = {
        "心率": _heart_rate(),
        "时间": time.strftime("%H:%M"),
        "日期": time.strftime("%Y-%m-%d"),
        "CPU使用率": "%.0f" % cpu_percent(),
        "内存使用率": "0",
        "GPU使用率": "-",
        "GPU温度": "-",
        "显存": "-",
    }
    try:
        load, total_b, avail_b = overlay.mem_info()
        v["内存使用率"] = str(load)
    except Exception:
        pass
    g = overlay.smi_query()
    if g:
        v["GPU使用率"] = "%.0f" % g["gpu"]
        v["GPU温度"] = "%.0f" % g["temp"]
        v["显存"] = "%.0f/%.0fMB" % (g["vram_used"], g["vram_total"])
    return v


def render_template(tpl, vars_map=None):
    """把 {变量} 替换成实际值"""
    v = vars_map or current_vars()
    out = str(tpl or "")
    for k, val in v.items():
        out = out.replace("{" + k + "}", str(val))
    return out


# ---------------- 轮播器 ----------------
class ChatboxRotator:
    """后台线程：每隔 N 秒把一条模板发到 VRChat 聊天框"""

    def __init__(self):
        self._thread = None
        self._stop = False
        self.templates = []
        self.interval = 10
        self.index = 0

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self, templates, interval):
        self.stop()
        self.templates = [t for t in (templates or []) if str(t).strip()]
        if not self.templates:
            return False
        self.interval = max(3, int(interval or 10))
        self.index = 0
        self._stop = False
        import threading
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return True

    def stop(self):
        self._stop = True
        self._thread = None

    def _loop(self):
        while not self._stop:
            try:
                tpl = self.templates[self.index % len(self.templates)]
                text = render_template(tpl)
                send_chatbox(text)
                self.index += 1
            except Exception:
                pass
            for _ in range(self.interval * 10):
                if self._stop:
                    return
                time.sleep(0.1)
