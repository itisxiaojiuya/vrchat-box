#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Avatar Forge · VR 设备模块
- 心率：连蓝牙手表/手环（标准 Heart Rate Service 0x180D）
- 追踪器：通过 OpenVR 读 SteamVR 里的 tracker 状态（需要 SteamVR 在跑）
- 灯塔：读 SteamVR 配置里的基站信息（不碰 BLE 私有协议）
"""

import os
import json
import time
import asyncio
import threading

# ---------------- 心率 ----------------
HR_SERVICE = "0000180d-0000-1000-8000-00805f9b34fb"
HR_MEASUREMENT = "00002a37-0000-1000-8000-00805f9b34fb"


class HeartRateMonitor:
    """后台线程里跑 asyncio，扫描 / 连接 / 订阅心率"""

    def __init__(self):
        self.bpm = 0
        self.connected = False
        self.device_name = ""
        self.error = ""
        self.status = "空闲"
        self._loop = None
        self._thread = None
        self._client = None
        self._stop = False

    # ---- 对外 ----
    def start(self, address=None):
        if self._thread and self._thread.is_alive():
            return False
        self._stop = False
        self.error = ""
        self.status = "启动中…"
        self._thread = threading.Thread(target=self._run, args=(address,), daemon=True)
        self._thread.start()
        return True

    def stop(self):
        self._stop = True
        self.status = "已停止"
        self.connected = False
        self.bpm = 0

    def snapshot(self):
        return {
            "bpm": self.bpm,
            "connected": self.connected,
            "device": self.device_name,
            "status": self.status,
            "error": self.error,
        }

    # ---- 内部 ----
    def _run(self, address):
        try:
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            self._loop.run_until_complete(self._main(address))
        except Exception as e:
            self.error = "%s: %s" % (type(e).__name__, e)
            self.status = "出错"
        finally:
            self.connected = False

    async def _main(self, address):
        from bleak import BleakScanner, BleakClient

        target = address
        if not target:
            self.status = "扫描带心率服务的设备…"
            devices = await BleakScanner.discover(timeout=10.0)
            best = None
            for d in devices:
                adv = getattr(d, "metadata", {}) or {}
                uuids = " ".join(str(x).lower() for x in (adv.get("uuids") or []))
                name = (d.name or "").lower()
                if HR_SERVICE in uuids or "heart" in name or "hr" == name or "polar" in name or "band" in name:
                    best = d
                    break
            if not best:
                self.status = "没找到心率设备（手表要先开启心率广播）"
                self.error = "未发现心率设备"
                return
            target = best
            self.device_name = best.name or best.address

        self.status = "连接中…"
        async with BleakClient(target, timeout=20) as client:
            self._client = client
            self.connected = True
            self.status = "已连接，等待数据"
            if not self.device_name:
                try:
                    self.device_name = client.address
                except Exception:
                    self.device_name = str(target)

            def on_data(_sender, data: bytearray):
                try:
                    flags = data[0]
                    if flags & 0x01:
                        bpm = int.from_bytes(data[1:3], "little")
                    else:
                        bpm = data[1]
                    self.bpm = bpm
                    self.status = "接收中"
                except Exception:
                    pass

            await client.start_notify(HR_MEASUREMENT, on_data)
            while not self._stop and client.is_connected:
                await asyncio.sleep(0.5)
            try:
                await client.stop_notify(HR_MEASUREMENT)
            except Exception:
                pass
        self.connected = False
        self.status = "已断开"


# ---------------- 追踪器 ----------------
def list_trackers():
    """通过 OpenVR 读已连接设备（SteamVR 必须在运行）"""
    try:
        import openvr
    except Exception as e:
        return {"error": "没装 openvr：%s" % e}

    try:
        if not openvr.VR_IsRuntimeInstalled():
            return {"error": "没检测到 SteamVR 运行时"}
    except Exception:
        pass

    try:
        vr = openvr.init(openvr.VRApplication_Background)
    except Exception as e:
        return {"error": "SteamVR 没在运行，先启动 SteamVR 再刷新"}

    out = []
    try:
        classes = {
            openvr.TrackedDeviceRole_HMD: "头显",
            openvr.TrackedDeviceRole_LeftHand: "左手柄",
            openvr.TrackedDeviceRole_RightHand: "右手柄",
            getattr(openvr, "TrackedDeviceRole_OptOut", -1): "其他",
        }
        generic = {0: "无效", 1: "HMD", 2: "手柄", 3: "追踪器", 4: "基站", 5: "显示器"}

        for i in range(openvr.k_unMaxTrackedDeviceCount):
            cls = vr.getTrackedDeviceClass(i)
            if cls == openvr.TrackedDeviceClass_Invalid:
                continue
            model = ""
            serial = ""
            battery = None
            role = ""
            connected = False
            try:
                if cls == openvr.TrackedDeviceClass_GenericTracker and not vr.getBoolTrackedDeviceProperty(i, openvr.Prop_DeviceIsWireless_Bool):
                    pass
            except Exception:
                pass
            try:
                model = vr.getStringTrackedDeviceProperty(i, openvr.Prop_ModelNumber_String)
            except Exception:
                pass
            try:
                serial = vr.getStringTrackedDeviceProperty(i, openvr.Prop_SerialNumber_String)
            except Exception:
                pass
            try:
                battery = float(vr.getFloatTrackedDeviceProperty(i, openvr.Prop_DeviceBatteryPercentage_Float)) * 100
            except Exception:
                battery = None
            try:
                role = generic.get(cls, str(cls))
            except Exception:
                role = str(cls)
            try:
                connected = vr.getBoolTrackedDeviceProperty(i, openvr.Prop_DeviceIsConnected_Bool)
            except Exception:
                connected = True

            out.append({
                "index": i,
                "class": role,
                "model": model or "-",
                "serial": serial or "-",
                "battery": None if battery is None else round(battery, 0),
                "connected": bool(connected),
            })
    finally:
        try:
            openvr.shutdown()
        except Exception:
            pass

    return {"items": out}


# ---------------- 灯塔 ----------------
def _vrsettings_paths():
    """按 openvrpaths.vrpath 找配置目录，再退回常见路径"""
    paths = []
    try:
        p = os.path.join(os.environ.get("LOCALAPPDATA", ""), "openvr", "openvrpaths.vrpath")
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8", errors="ignore") as f:
                data = json.load(f)
            for d in (data.get("config") or []):
                paths.append(os.path.join(d, "steamvr.vrsettings"))
            for d in (data.get("runtime") or []):
                paths.append(os.path.join(d, "..", "..", "..", "config", "steamvr.vrsettings"))
    except Exception:
        pass
    for d in (r"D:\Steam\config", r"C:\Program Files (x86)\Steam\config",
              os.path.join(os.environ.get("PROGRAMFILES(X86)", ""), "Steam", "config")):
        paths.append(os.path.join(d, "steamvr.vrsettings"))
    return paths


def lighthouse_info():
    """读 SteamVR 配置里的基站信息（不碰 BLE 私有协议）"""
    path = next((p for p in _vrsettings_paths() if p and os.path.exists(p)), None)
    if not path:
        return {"error": "没找到 SteamVR 配置文件（可能没装或没启动过）"}

    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            cfg = json.load(f)
    except Exception as e:
        return {"error": "读配置失败：%s" % e}

    lighthouses = cfg.get("lighthouse") or {}
    items = []
    if isinstance(lighthouses, dict):
        for serial, info in lighthouses.items():
            if not isinstance(info, dict):
                continue
            items.append({
                "serial": serial,
                "channel": info.get("channel", "-"),
                "mode": info.get("mode", "-"),
                "has_key": bool(info.get("key")),
                "firmware": info.get("firmwareVersion", "-"),
            })

    hmd = (cfg.get("LastKnown") or {}).get("HMDModel", "")

    vr_root = None
    for base in (r"D:\Steam\steamapps\common\SteamVR",
                 r"C:\Program Files (x86)\Steam\steamapps\common\SteamVR"):
        if os.path.isdir(base):
            vr_root = base
            break
    console = None
    if vr_root:
        for rel in (r"tools\lighthouse\bin\win64\lighthouse_console.exe",
                    r"tools\lighthouse\bin\win32\lighthouse_console.exe"):
            cp = os.path.join(vr_root, rel)
            if os.path.exists(cp):
                console = cp
                break

    return {"path": path, "items": items, "console": console, "hmd": hmd}


def open_lighthouse_console():
    info = lighthouse_info()
    console = info.get("console")
    if not console:
        return {"error": "没找到 lighthouse_console.exe（SteamVR 可能没装）"}
    try:
        import subprocess
        subprocess.Popen(["cmd", "/c", "start", "", console], cwd=os.path.dirname(console))
        return {"ok": True, "path": console}
    except Exception as e:
        return {"error": str(e)}
