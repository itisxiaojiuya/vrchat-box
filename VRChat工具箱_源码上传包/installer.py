#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VRChat 工具箱 · 安装程序
- 自带安装向导（tkinter）
- 默认装到 %LOCALAPPDATA%\\VRChatToolbox，不需要管理员权限
- 创建桌面 + 开始菜单快捷方式
- 写入 HKCU 卸载项，提供卸载脚本
- 支持 /S 静默安装（测试用）
"""

import os
import sys
import shutil
import subprocess
import tkinter as tk
from tkinter import ttk, messagebox

APP_NAME = "VRChat 工具箱"
APP_EXE = "AvatarForge.exe"
APP_VERSION = "1.1.0"
PUBLISHER = "Avatar Forge"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\VRChatToolbox"


def app_dir():
    if getattr(sys, "frozen", False):
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))


def payload_path():
    for p in (os.path.join(app_dir(), "payload", APP_EXE),
              os.path.join(app_dir(), APP_EXE)):
        if os.path.exists(p):
            return p
    return None


def default_install_dir():
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "VRChatToolbox")


def create_shortcut(link_path, target, workdir, icon):
    ps = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');"
        "$s.TargetPath='%s';$s.WorkingDirectory='%s';$s.IconLocation='%s,0';$s.Save()"
    ) % (link_path.replace("'", "''"), target.replace("'", "''"),
         workdir.replace("'", "''"), icon.replace("'", "''"))
    subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                   capture_output=True, timeout=30, creationflags=0x08000000)


def desktop_path():
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "[Environment]::GetFolderPath('Desktop')"],
                             capture_output=True, text=True, timeout=20,
                             creationflags=0x08000000)
        p = (out.stdout or "").strip()
        if p and os.path.isdir(p):
            return p
    except Exception:
        pass
    return os.path.join(os.path.expanduser("~"), "Desktop")


def start_menu_path():
    base = os.environ.get("APPDATA", "")
    p = os.path.join(base, "Microsoft", "Windows", "Start Menu", "Programs")
    return p if os.path.isdir(p) else base


def write_uninstall(install_dir, exe_path):
    """不再生成批处理：卸载由程序自己的 --uninstall 参数完成"""
    return exe_path


def register_uninstall(install_dir, exe_path, uninstall_bat):
    try:
        import winreg
        key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
        winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
        winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, PUBLISHER)
        winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, install_dir)
        winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, exe_path)
        winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, '"%s" --uninstall' % exe_path)
        winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)
        winreg.CloseKey(key)
        return True
    except Exception:
        return False


def do_install(target_dir, make_desktop=True, make_start=True, launch=False):
    src = payload_path()
    if not src:
        return False, "安装包里的程序文件找不到"

    try:
        os.makedirs(target_dir, exist_ok=True)
        dst = os.path.join(target_dir, APP_EXE)
        if os.path.abspath(src) != os.path.abspath(dst):
            shutil.copy2(src, dst)
    except Exception as e:
        return False, "复制文件失败：%s" % e

    # 卸载脚本 + 注册表
    bat = write_uninstall(target_dir, dst)
    register_uninstall(target_dir, dst, bat)

    # 快捷方式
    if make_desktop:
        create_shortcut(os.path.join(desktop_path(), APP_NAME + ".lnk"), dst, target_dir, dst)
    if make_start:
        sm = start_menu_path()
        try:
            os.makedirs(sm, exist_ok=True)
            create_shortcut(os.path.join(sm, APP_NAME + ".lnk"), dst, target_dir, dst)
        except Exception:
            pass

    if launch:
        try:
            subprocess.Popen([dst], cwd=target_dir)
        except Exception:
            pass
    return True, dst


class Installer(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("%s 安装程序 v%s" % (APP_NAME, APP_VERSION))
        self.geometry("560x330")
        self.resizable(False, False)
        self.configure(bg="#15161a")

        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        tk.Label(self, text="%s  %s" % (APP_NAME, APP_VERSION), bg="#15161a", fg="#e8eaf0",
                 font=("Microsoft YaHei UI", 16, "bold")).pack(anchor="w", padx=24, pady=(22, 2))
        tk.Label(self, text="VRChat 改模和日常小工具，装完桌面会有快捷方式。",
                 bg="#15161a", fg="#8b90a0", font=("Microsoft YaHei UI", 10)).pack(anchor="w", padx=24)

        row = tk.Frame(self, bg="#15161a")
        row.pack(fill="x", padx=24, pady=(18, 6))
        tk.Label(row, text="安装位置", bg="#15161a", fg="#8b90a0",
                 font=("Microsoft YaHei UI", 10)).pack(side="left")
        self.dir_var = tk.StringVar(value=default_install_dir())
        entry = tk.Entry(row, textvariable=self.dir_var, bg="#1e2027", fg="#e8eaf0",
                         insertbackground="#e8eaf0", relief="flat", font=("Microsoft YaHei UI", 10))
        entry.pack(side="left", fill="x", expand=True, padx=10, ipady=5)
        tk.Button(row, text="浏览", bg="#24272f", fg="#e8eaf0", relief="flat", bd=0,
                  padx=10, command=self.pick_dir).pack(side="left")

        opts = tk.Frame(self, bg="#15161a")
        opts.pack(fill="x", padx=24, pady=(8, 0))
        self.chk_desktop = tk.BooleanVar(value=True)
        self.chk_start = tk.BooleanVar(value=True)
        self.chk_launch = tk.BooleanVar(value=True)
        for text, var in (("创建桌面快捷方式", self.chk_desktop),
                          ("创建开始菜单项", self.chk_start),
                          ("安装完成后启动", self.chk_launch)):
            cb = tk.Checkbutton(opts, text=text, variable=var, bg="#15161a", fg="#c9cede",
                                selectcolor="#1e2027", activebackground="#15161a",
                                activeforeground="#ffffff", font=("Microsoft YaHei UI", 10))
            cb.pack(anchor="w")

        bottom = tk.Frame(self, bg="#15161a")
        bottom.pack(fill="x", side="bottom", padx=24, pady=18)
        self.status = tk.Label(bottom, text="", bg="#15161a", fg="#8b90a0",
                               font=("Microsoft YaHei UI", 9))
        self.status.pack(side="left")
        tk.Button(bottom, text="卸载", bg="#24272f", fg="#c9cede", relief="flat", bd=0,
                  padx=14, pady=6, command=self.uninstall).pack(side="right", padx=(8, 0))
        tk.Button(bottom, text="安装", bg="#4c8dff", fg="#ffffff", relief="flat", bd=0,
                  padx=22, pady=6, command=self.install).pack(side="right")

    def pick_dir(self):
        from tkinter import filedialog
        d = filedialog.askdirectory(initialdir=self.dir_var.get() or default_install_dir())
        if d:
            self.dir_var.set(os.path.join(d, "VRChatToolbox"))

    def install(self):
        target = self.dir_var.get().strip() or default_install_dir()
        ok, msg = do_install(target, self.chk_desktop.get(), self.chk_start.get(), self.chk_launch.get())
        if ok:
            messagebox.showinfo("安装完成", "装好了：\n%s\n\n桌面快捷方式已创建。" % msg)
            self.destroy()
        else:
            self.status.config(text=msg, fg="#ff5c6c")

    def uninstall(self):
        target = self.dir_var.get().strip() or default_install_dir()
        bat = os.path.join(target, "卸载.bat")
        if os.path.exists(bat):
            subprocess.Popen(["cmd", "/c", "start", "", bat])
            self.destroy()
        else:
            messagebox.showinfo("提示", "这个目录里没找到卸载脚本，可能没装在这里。")


def silent_install():
    ok, msg = do_install(default_install_dir(), True, True, False)
    print("SILENT", "OK" if ok else "FAIL", msg)
    return 0 if ok else 1


if __name__ == "__main__":
    if "/S" in sys.argv or "--silent" in sys.argv:
        sys.exit(silent_install())
    Installer().mainloop()
