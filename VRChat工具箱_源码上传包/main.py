#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
改模工作台 · VRChat Mod Workbench
pywebview + WebView2 前端，Python 后端
"""

import os
import json
import sys
import re
import html
import time
import socket
import subprocess
import urllib.parse
import urllib.request
import webbrowser

import webview
import library
import osc
import vrcdev

# ---------------- 配置 ----------------
PROJECT_ROOT = r"D:\成品模"
UNITY_EXE = r"D:\2022.3.22f1c1\Editor\Unity.exe"
BRIDGE_PORTS = list(range(17999, 18005))
MATERIAL_ROOTS = [r"D:\改模素材", r"E:\vrc-deps\assets"]
BOOTH_BASE = "https://booth.pm"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

AVATAR_KEYWORDS = {
    "New kakuya1.0": "輝夜 Kaguya",
    "New kakuya1.0_Quest": "輝夜 Kaguya",
    "Rurune": "ルルネ Rurune",
    "Mafuyu": "まふゆ Mafuyu",
    "salt": "Salt",
}

if getattr(sys, "frozen", False):
    _MEI = sys._MEIPASS
    HERE = os.path.dirname(sys.executable)
else:
    _MEI = os.path.dirname(os.path.abspath(__file__))
    HERE = _MEI

_WINDOW = None

WEB_DIR = os.path.join(HERE, "web")


def sync_web_assets():
    """把打包进去的 web 资源同步到 exe 旁边（保留 thumbs 与 data）"""
    src = os.path.join(_MEI, "web")
    if os.path.abspath(src) == os.path.abspath(WEB_DIR):
        return
    try:
        import shutil
        os.makedirs(WEB_DIR, exist_ok=True)
        for name in os.listdir(src):
            s_path = os.path.join(src, name)
            d_path = os.path.join(WEB_DIR, name)
            if os.path.isdir(s_path):
                continue
            shutil.copy2(s_path, d_path)
    except Exception:
        pass


sync_web_assets()


def bust_cache():
    """给 index.html 的 css/js 加时间戳，避免 WebView2 用旧缓存"""
    try:
        index = os.path.join(WEB_DIR, "index.html")
        if not os.path.exists(index):
            return
        with open(index, "r", encoding="utf-8") as f:
            page = f.read()
        stamp = str(int(time.time()))
        page = re.sub(r'(href="style\.css)(\?v=[^"]*)?(")', lambda m2: m2.group(1) + "?v=" + stamp + m2.group(3), page)
        page = re.sub(r'(src="app\.js)(\?v=[^"]*)?(")', lambda m2: m2.group(1) + "?v=" + stamp + m2.group(3), page)
        with open(index, "w", encoding="utf-8") as f:
            f.write(page)
    except Exception:
        pass


bust_cache()

INDEX = os.path.join(WEB_DIR, "index.html")


# ---------------- 工具 ----------------
def dir_size(path):
    total = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def last_modified(path):
    latest = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            try:
                latest = max(latest, os.path.getmtime(os.path.join(root, f)))
            except OSError:
                pass
    return latest


def unity_version(project):
    f = os.path.join(project, "ProjectSettings", "ProjectVersion.txt")
    try:
        with open(f, "r", encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                if line.startswith("m_EditorVersion:"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return "-"


def port_open(port, host="127.0.0.1", timeout=0.25):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        return s.connect_ex((host, port)) == 0


def count_files(project, ext):
    n = 0
    for root, _dirs, files in os.walk(os.path.join(project, "Assets")):
        for f in files:
            if f.lower().endswith(ext):
                n += 1
    return n


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"



# ---------------- 手机心率推送接收 ----------------
HR_BRIDGE_PORT = 8765


class HRBridge:
    """起一个极简 HTTP 服务，手机/脚本 POST 心率过来
    用法：GET /hr?bpm=75  或 POST /hr {"bpm":75}
    """

    def __init__(self, port=HR_BRIDGE_PORT):
        self.port = port
        self.bpm = 0
        self.last_ts = 0.0
        self.last_src = ""
        self.error = ""
        self._server = None
        self._thread = None

    @property
    def running(self):
        return self._server is not None

    def start(self):
        if self._server:
            return True
        try:
            import http.server
            import socketserver
            import json as _json
            import urllib.parse as _url

            bridge = self

            class Handler(http.server.BaseHTTPRequestHandler):
                def _json(self, code, payload):
                    body = _json.dumps(payload, ensure_ascii=False).encode("utf-8")
                    self.send_response(code)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

                def do_GET(self):
                    try:
                        u = _url.urlparse(self.path)
                        if u.path.rstrip("/") in ("/hr", "/heart", "/api/hr"):
                            q = _url.parse_qs(u.query)
                            bpm = int(float((q.get("bpm") or ["0"])[0]))
                            src = (q.get("src") or ["phone"])[0]
                            if bpm > 0:
                                bridge.bpm = bpm
                                bridge.last_ts = time.time()
                                bridge.last_src = src
                                return self._json(200, {"ok": True, "bpm": bpm})
                            return self._json(400, {"ok": False, "error": "bpm 无效"})
                        return self._json(404, {"ok": False})
                    except Exception as e:
                        return self._json(500, {"ok": False, "error": str(e)})

                def do_POST(self):
                    try:
                        n = int(self.headers.get("Content-Length") or 0)
                        raw = self.rfile.read(n).decode("utf-8", "ignore") if n else "{}"
                        data = _json.loads(raw or "{}")
                        bpm = int(float(data.get("bpm") or 0))
                        if bpm > 0:
                            bridge.bpm = bpm
                            bridge.last_ts = time.time()
                            bridge.last_src = str(data.get("src") or "phone")
                            return self._json(200, {"ok": True, "bpm": bpm})
                        return self._json(400, {"ok": False, "error": "bpm 无效"})
                    except Exception as e:
                        return self._json(500, {"ok": False, "error": str(e)})

                def log_message(self, *a):
                    pass

            class Server(socketserver.ThreadingTCPServer):
                allow_reuse_address = True
                daemon_threads = True

            self._server = Server(("0.0.0.0", self.port), Handler)
            import threading as _th
            self._thread = _th.Thread(target=self._server.serve_forever, daemon=True)
            self._thread.start()
            return True
        except Exception as e:
            self.error = str(e)
            self._server = None
            return False

    def stop(self):
        try:
            if self._server:
                self._server.shutdown()
                self._server.server_close()
        except Exception:
            pass
        self._server = None

    def snapshot(self):
        fresh = (time.time() - self.last_ts) < 15 if self.last_ts else False
        return {
            "running": self.running,
            "port": self.port,
            "bpm": self.bpm if fresh else 0,
            "last_bpm": self.bpm,
            "ago": int(time.time() - self.last_ts) if self.last_ts else -1,
            "src": self.last_src,
            "error": self.error,
        }


# ---------------- API ----------------
class Api:
    def __init__(self):
        self._rotator = osc.ChatboxRotator()
        self._hr = vrcdev.HeartRateMonitor()
        self._hr_bridge = HRBridge()
        try:
            osc.set_hr_provider(lambda: self._hr_bridge.snapshot().get("bpm") or 0)
        except Exception:
            pass
        self._scan_running = False
        self._scan_result = None
        self._scan_error = None
        self._proj_running = False
        self._proj_result = None
        self._proj_error = None

    def _project_path(self, name):
        p = os.path.join(PROJECT_ROOT, name)
        return p if os.path.isdir(p) else None


    # ---------- 后台任务（避免卡 UI）----------
    def scan_library_start(self, force=False):
        if getattr(self, "_scan_running", False):
            return False
        self._scan_running = True
        self._scan_result = None
        self._scan_error = None

        def work():
            try:
                self._scan_result = library.scan(MATERIAL_ROOTS, force=bool(force))
            except Exception as e:
                self._scan_error = str(e)
            finally:
                self._scan_running = False

        import threading as _th
        _th.Thread(target=work, daemon=True).start()
        return True

    def scan_library_poll(self):
        return {
            "running": getattr(self, "_scan_running", False),
            "error": getattr(self, "_scan_error", None),
            "items": getattr(self, "_scan_result", None) if not getattr(self, "_scan_running", False) else None,
        }

    def projects_start(self, force=False):
        if getattr(self, "_proj_running", False):
            return False
        self._proj_running = True
        self._proj_result = None
        self._proj_error = None

        def work():
            try:
                self._proj_result = self._collect_projects(bool(force))
            except Exception as e:
                self._proj_error = str(e)
            finally:
                self._proj_running = False

        import threading as _th
        _th.Thread(target=work, daemon=True).start()
        return True

    def projects_poll(self):
        return {
            "running": getattr(self, "_proj_running", False),
            "error": getattr(self, "_proj_error", None),
            "items": getattr(self, "_proj_result", None) if not getattr(self, "_proj_running", False) else None,
        }

    def _collect_projects(self, force=False):
        """项目列表：带 10 分钟缓存，避免每次启动都全盘统计"""
        self.debug_log("TRACE get_projects start force=%s" % force)
        cache_file = os.path.join(HERE, "data", "projects.json")
        cache = {}
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                cache = json.load(f)
        except Exception:
            cache = {}

        rows = []
        changed = False
        now = time.time()

        if not os.path.isdir(PROJECT_ROOT):
            return rows

        for name in sorted(os.listdir(PROJECT_ROOT)):
            path = os.path.join(PROJECT_ROOT, name)
            if not os.path.isdir(path) or not os.path.isdir(os.path.join(path, "Assets")):
                continue

            try:
                dir_mtime = os.path.getmtime(path)
            except OSError:
                continue

            cached = cache.get(path)
            fresh = (cached and not force
                     and now - cached.get("ts", 0) < 600
                     and cached.get("dir_mtime") == dir_mtime)
            if fresh:
                rows.append(cached["data"])
                continue

            data = {
                "name": name,
                "size": dir_size(path),
                "modified": last_modified(path),
                "library": os.path.isdir(os.path.join(path, "Library")),
                "unity": unity_version(path),
                "mats": count_files(path, ".mat"),
            }
            cache[path] = {"ts": now, "dir_mtime": dir_mtime, "data": data}
            rows.append(data)
            changed = True

        # 清理已不存在的工程缓存
        try:
            alive = {os.path.join(PROJECT_ROOT, n) for n in os.listdir(PROJECT_ROOT)}
            for k in list(cache.keys()):
                if k not in alive:
                    cache.pop(k, None)
                    changed = True
        except Exception:
            pass

        if changed:
            try:
                os.makedirs(os.path.dirname(cache_file), exist_ok=True)
                with open(cache_file, "w", encoding="utf-8") as f:
                    json.dump(cache, f, ensure_ascii=False)
            except Exception:
                pass

        self.debug_log("TRACE get_projects end rows=%d" % len(rows))
        return rows

    def get_projects(self, force=False):
        return self._collect_projects(force)

    def check_bridge(self):
        """并行探测端口，避免串行等待"""
        from concurrent.futures import ThreadPoolExecutor
        try:
            with ThreadPoolExecutor(max_workers=len(BRIDGE_PORTS) or 1) as ex:
                results = list(ex.map(port_open, BRIDGE_PORTS))
            return {str(p): r for p, r in zip(BRIDGE_PORTS, results)}
        except Exception:
            return {str(p): False for p in BRIDGE_PORTS}

    # ---------- Unity 检测 ----------
    UNITY_TARGET = "2022.3.22f1"
    UNITY_DOWNLOAD = "https://unity.com/releases/editor/archive"

    def _unity_candidates(self):
        cands = []
        configured = (self._ui_state().get("unity_path") or "").strip()
        if configured:
            cands.append(configured)
        cands.append(UNITY_EXE)

        roots = [
            os.path.join(os.environ.get("PROGRAMFILES", r"C:\Program Files"), "Unity", "Hub", "Editor"),
            os.path.join(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"), "Unity", "Hub", "Editor"),
            r"D:\Unity\Hub\Editor",
            r"D:\Unity\Editor",
            r"D:\Program Files\Unity\Hub\Editor",
        ]
        # 从 Unity Hub 的配置里再挖一遍
        try:
            hub_cfg = os.path.join(os.environ.get("APPDATA", ""), "UnityHub", "editors.json")
            if os.path.exists(hub_cfg):
                with open(hub_cfg, "r", encoding="utf-8", errors="ignore") as f:
                    data = json.load(f)
                for item in (data.get("data") or []):
                    loc = item.get("location") or ""
                    if loc:
                        roots.append(loc)
        except Exception:
            pass

        for root in roots:
            if not root or not os.path.isdir(root):
                continue
            try:
                for name in os.listdir(root):
                    if self.UNITY_TARGET in name:
                        cands.append(os.path.join(root, name, "Editor", "Unity.exe"))
            except Exception:
                continue
        return cands

    def _unity_version_of(self, exe_path):
        try:
            out = subprocess.run([exe_path, "-version"], capture_output=True, text=True, timeout=20,
                                 creationflags=0x08000000)
            txt = (out.stdout or out.stderr or "").strip()
            return txt.splitlines()[0] if txt else ""
        except Exception:
            return ""

    def unity_status(self):
        """已检测过就直接返回，不再扫盘；只有首次才需要完整检测"""
        st = self._ui_state()
        if not st.get("unity_checked"):
            return {"checked": False, "path": "", "exists": False}
        path = (st.get("unity_path") or "").strip()
        return {"checked": True, "path": path, "exists": bool(path) and os.path.exists(path)}

    def detect_unity(self):
        """找本地有没有 Unity 2022.3.22f1"""
        if os.environ.get("AF_UNITY_FAKE_MISSING"):
            return {"found": False, "path": "", "version": "", "first_run": True,
                    "download_url": self.UNITY_DOWNLOAD, "target": self.UNITY_TARGET}
        checked = bool(self._ui_state().get("unity_checked"))
        for path in self._unity_candidates():
            if path and os.path.exists(path):
                ver = self._unity_version_of(path)
                st = self._ui_state()
                st["unity_path"] = path
                st["unity_checked"] = True
                self._ui_state_save(st)
                return {"found": True, "path": path, "version": ver or self.UNITY_TARGET,
                        "first_run": not checked, "download_url": self.UNITY_DOWNLOAD}
        return {"found": False, "path": "", "version": "",
                "first_run": not checked, "download_url": self.UNITY_DOWNLOAD,
                "target": self.UNITY_TARGET}

    def choose_unity_path(self):
        """手动指定 Unity.exe"""
        try:
            res = _WINDOW.create_file_dialog(webview.OPEN_DIALOG, allow_multiple=False,
                                             file_types=("Unity.exe", "所有文件 (*.*)"))
            if not res:
                return {"error": "已取消"}
            path = res[0] if isinstance(res, (list, tuple)) else res
            if not os.path.exists(path):
                return {"error": "文件不存在"}
            ver = self._unity_version_of(path)
            st = self._ui_state()
            st["unity_path"] = path
            st["unity_checked"] = True
            self._ui_state_save(st)
            return {"ok": True, "path": path, "version": ver}
        except Exception as e:
            return {"error": str(e)}

    def skip_unity_check(self):
        st = self._ui_state()
        st["unity_checked"] = True
        self._ui_state_save(st)
        return True

    def open_unity_download(self):
        try:
            webbrowser.open(self.UNITY_DOWNLOAD)
            return True
        except Exception:
            return False

    def launch_unity(self, name):
        path = self._project_path(name)
        if not path:
            return "工程不存在"
        unity = (self._ui_state().get("unity_path") or "").strip() or UNITY_EXE
        if not os.path.exists(unity):
            return "找不到 Unity，请在设置里指定 Unity.exe 路径"
        try:
            subprocess.Popen([unity, "-projectPath", path])
            return f"已启动 Unity：{name}（首次打开要等导入）"
        except Exception as e:
            return f"启动失败：{e}"

    def open_project(self, name):
        path = self._project_path(name)
        if path:
            os.startfile(path)

    def open_path(self, path):
        try:
            target = os.path.dirname(path) if os.path.isfile(path) else path
            os.startfile(target)
        except Exception:
            pass

    def open_url(self, url):
        webbrowser.open(url)

    def run_check(self, name):
        path = self._project_path(name)
        if not path:
            return "工程不存在"

        lines = [f"工程：{name}", f"路径：{path}", ""]

        ver = unity_version(path)
        if ver.startswith("2022.3."):
            lines.append(f"  [OK]    Unity 版本 {ver}（符合 VRChat 要求）")
        else:
            lines.append(f"  [注意]  Unity 版本 {ver}（推荐 2022.3.x）")

        for sub in ("Assets", "ProjectSettings"):
            exists = os.path.isdir(os.path.join(path, sub))
            lines.append(f"  [{'OK' if exists else '问题'}]    {sub}/ {'存在' if exists else '缺失'}")

        lib = os.path.isdir(os.path.join(path, "Library"))
        lines.append(f"  [{'OK' if lib else '注意'}]    {'Library 缓存存在（打开快）' if lib else '没有 Library，首次打开会重新导入'}")

        lines.append("")
        lines.append(f"  材质 {count_files(path, '.mat')} / FBX {count_files(path, '.fbx')} / PNG {count_files(path, '.png')}")
        lines.append("")

        big = []
        for root, _d, files in os.walk(os.path.join(path, "Assets")):
            for f in files:
                fp = os.path.join(root, f)
                try:
                    if os.path.getsize(fp) > 200 * 1024 * 1024:
                        big.append((f, os.path.getsize(fp)))
                except OSError:
                    pass

        if big:
            for f, s in big[:5]:
                lines.append(f"  [注意]  大文件 {f}（{human_size(s)}）")
        else:
            lines.append("  [OK]    Assets 里没有超过 200 MB 的单文件")

        lines.append("")
        lines.append("  说明：参数预算 / 面数 / Read Write 需要打开 Unity 才能看到。")
        return "\n".join(lines)

    def export_csv(self, rows):
        """把素材清单导出成 CSV（弹保存框）"""
        try:
            import csv
            import time as _t
            default_name = "素材清单_%s.csv" % _t.strftime("%Y%m%d_%H%M")
            path = _WINDOW.create_file_dialog(
                webview.SAVE_DIALOG,
                save_filename=default_name,
                file_types=("CSV (*.csv)",),
            )
            if not path:
                return None
            if isinstance(path, (list, tuple)):
                path = path[0]
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                w.writerow(["名称", "分类", "收藏", "大小(MB)", "贴图", "材质", "Prefab", "模型", "套装", "备注", "路径"])
                for r in (rows or []):
                    st = r.get("stats") or {}
                    w.writerow([
                        r.get("name", ""), r.get("category", ""),
                        "是" if r.get("favorite") else "",
                        round((r.get("size") or 0) / 1048576, 1),
                        st.get("tex", 0), st.get("mat", 0), st.get("prefab", 0), st.get("model", 0),
                        "|".join(r.get("sets") or []), r.get("note", ""), r.get("path", ""),
                    ])
            return path
        except Exception as e:
            return {"error": str(e)}

    def import_to_project(self, package_path, project_name):
        """用 Unity 的 -importPackage 参数把素材导入指定工程"""
        project = os.path.join(PROJECT_ROOT, project_name or "")
        if not os.path.isdir(project):
            return "工程不存在"
        if not os.path.exists(package_path):
            return "素材包不存在"
        if not os.path.exists(UNITY_EXE):
            return f"找不到 Unity：{UNITY_EXE}"
        try:
            subprocess.Popen([UNITY_EXE, "-projectPath", project, "-importPackage", package_path])
            return f"已启动 Unity 导入到「{project_name}」（首次会慢，别重复点）"
        except Exception as e:
            return f"导入失败：{e}"

    def add_to_set(self, package_path, set_name):
        set_name = (set_name or "").strip()
        if not set_name:
            return None
        library.add_to_set(package_path, set_name)
        return set_name

    def remove_from_set(self, package_path, set_name):
        library.remove_from_set(package_path, set_name)
        return True

    def delete_set(self, set_name):
        library.delete_set(set_name)
        return True

    def list_sets(self):
        data = library.load_sets()
        return {k: len(v) for k, v in data.items()}

    def set_note(self, package_path, note):
        library.set_item_meta(package_path, note=note or "")
        return True

    def extract_booth(self, package_path):
        """从备注里抓 booth 链接并保存"""
        meta = library.load_meta().get(package_path, {})
        note = meta.get("note", "") or ""
        m = re.search(r"https?://(?:[\w\-]+\.)?booth\.pm/[a-z\-]*/?items/\d+", note)
        if not m:
            return None
        link = m.group(0)
        library.set_item_meta(package_path, booth=link)
        return link

    def open_booth(self, package_path):
        meta = library.load_meta().get(package_path, {})
        link = meta.get("booth")
        if link:
            webbrowser.open(link)
            return True
        return False

    def set_category(self, package_path, category):
        library.set_item_meta(package_path, category=category)
        return True

    def toggle_favorite(self, package_path, value):
        library.set_item_meta(package_path, favorite=bool(value))
        return bool(value)

    def get_categories(self):
        return library.CATEGORIES

    def choose_cover(self, package_path):
        """弹出文件选择框，把选中的图设为封面"""
        try:
            result = _WINDOW.create_file_dialog(
                webview.OPEN_DIALOG,
                allow_multiple=False,
                file_types=("图片 (*.png;*.jpg;*.jpeg;*.webp)", "所有文件 (*.*)"),
            )
            if not result:
                return None
            path = result[0] if isinstance(result, (list, tuple)) else result
            if not os.path.exists(path):
                return None
            return library.set_cover(package_path, path)
        except Exception as e:
            return {"error": str(e)}

    def reset_cover(self, package_path):
        return library.clear_cover(package_path)

    def debug_log(self, text):
        try:
            path = os.path.join(HERE, "debug.log")
            if os.path.exists(path) and os.path.getsize(path) > 512 * 1024:
                os.remove(path)
            with open(path, "a", encoding="utf-8") as f:
                f.write(str(text) + "\n")
        except Exception:
            pass
        return True

    def scan_library(self, force=False):
        """扫描 .unitypackage，返回条目（含缩略图相对路径与统计）"""
        return library.scan(MATERIAL_ROOTS, force=bool(force))
    def search_assets(self, kw):
        kw = (kw or "").strip().lower()
        idx = []
        for root_dir in MATERIAL_ROOTS:
            if not os.path.isdir(root_dir):
                continue
            for root, dirs, files in os.walk(root_dir):
                dirs[:] = [d for d in dirs if not d.startswith(".")]
                for d in dirs:
                    if not kw or kw in d.lower():
                        idx.append(os.path.join(root, d))
                for f in files:
                    if not kw or kw in f.lower():
                        idx.append(os.path.join(root, f))
                if len(idx) > 5000:
                    break
        return idx[:5000]

    def launch_overlay(self):
        """打开性能悬浮窗（独立进程）"""
        try:
            if getattr(sys, "frozen", False):
                cmd = [sys.executable, "--overlay"]
            else:
                cmd = [sys.executable, os.path.join(HERE, "overlay.py")]
            subprocess.Popen(cmd, close_fds=True)
            return "性能悬浮窗已打开（右键或双击关闭）"
        except Exception as e:
            return "打开失败：%s" % e

    # ---------- VRChat OSC ----------
    def translate_text(self, text, target="en"):
        """免费翻译（MyMemory，无需 key，日限额约 5000 字符）"""
        text = str(text or "").strip()
        if not text:
            return ""
        try:
            import urllib.parse

            # 简单判断源语言：有中文就 zh-CN，否则 en
            has_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in text)
            has_kana = any("\u3040" <= ch <= "\u30ff" for ch in text)
            src = "ja" if has_kana else ("zh-CN" if has_cjk else "en")
            dst = "zh-CN" if target == "zh" else ("ja" if target == "ja" else "en")
            if src == dst:
                return text  # 源和目标一样，直接原样返回
            langpair = src + "|" + dst
            url = "https://api.mymemory.translated.net/get?q=" + urllib.parse.quote(text[:500]) + "&langpair=" + langpair
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8", "ignore"))
            out = (data.get("responseData") or {}).get("translatedText") or ""
            if "MYMEMORY WARNING" in out.upper():
                return {"error": "今日免费额度用完了，明天再用，或者先不翻译"}
            return out
        except Exception as e:
            return {"error": str(e)}

    def osc_send_translated(self, text, target="en"):
        """翻译后发送到 VRChat 聊天框"""
        tr = self.translate_text(text, target)
        if isinstance(tr, dict) and tr.get("error"):
            return tr
        ok = osc.send_chatbox(tr)
        return {"sent": bool(ok), "translated": tr}

    def osc_send(self, text):
        ok = osc.send_chatbox(text)
        return True if ok else False

    def osc_typing(self, on):
        return osc.send_typing(bool(on))

    def osc_vars(self):
        return osc.current_vars()

    def rotator_start(self, templates, interval):
        lines = [x for x in str(templates or "").split("\n") if x.strip()]
        return self._rotator.start(lines, interval)

    def rotator_stop(self):
        self._rotator.stop()
        return True

    def rotator_status(self):
        return {"running": self._rotator.running, "index": self._rotator.index,
                "count": len(self._rotator.templates), "interval": self._rotator.interval}

    def shutdown_start(self, minutes):
        try:
            secs = max(1, int(float(minutes) * 60))
            subprocess.Popen(["shutdown", "/s", "/t", str(secs)])
            return "已设置 %d 分钟后关机（可用「取消」撤回）" % int(minutes)
        except Exception as e:
            return "设置失败：%s" % e

    def shutdown_cancel(self):
        try:
            subprocess.Popen(["shutdown", "/a"])
            return "已取消关机"
        except Exception as e:
            return "取消失败：%s" % e

    def vrchat_log_tail(self, limit=40):
        """读 VRChat 最新日志，提取玩家进出/世界切换"""
        base = os.path.join(os.environ.get("USERPROFILE", ""), "AppData", "LocalLow", "VRChat", "VRChat")
        try:
            logs = [os.path.join(base, f) for f in os.listdir(base) if f.startswith("output_log") and f.endswith(".txt")]
            if not logs:
                return {"error": "没找到 VRChat 日志（进过游戏才会有）"}
            logs.sort(key=os.path.getmtime, reverse=True)
            newest = logs[0]
            with open(newest, "r", encoding="utf-8", errors="ignore") as f:
                lines = f.readlines()[-4000:]
        except Exception as e:
            return {"error": str(e)}

        keys = ("OnPlayerJoined", "OnPlayerLeft", "Entering Room", "Entering world", "Joining world")
        hits = []
        for ln in lines:
            if any(k in ln for k in keys):
                hits.append(ln.strip()[-200:])
        return {"file": newest, "items": hits[-int(limit):]}

    # ---------- 界面设置 ----------
    def _ui_state_path(self):
        return os.path.join(HERE, "data", "ui_state.json")

    def _ui_state(self):
        try:
            with open(self._ui_state_path(), "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def _ui_state_save(self, data):
        try:
            os.makedirs(os.path.dirname(self._ui_state_path()), exist_ok=True)
            with open(self._ui_state_path(), "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            return True
        except Exception:
            return False

    def _video_duration_seconds(self, path):
        """用 Windows 外壳属性读视频时长（100ns 单位）"""
        try:
            folder = os.path.dirname(path)
            name = os.path.basename(path)
            ps = (
                "$s = (New-Object -ComObject Shell.Application).Namespace('%s');"
                "$i = $s.ParseName('%s');"
                "$i.ExtendedProperty('System.Media.Duration')"
            ) % (folder.replace("'", "''"), name.replace("'", "''"))
            out = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                                 capture_output=True, text=True, timeout=15,
                                 creationflags=0x08000000)
            raw = (out.stdout or "").strip()
            if not raw:
                return None
            return float(raw) / 10000000.0
        except Exception:
            return None

    def choose_splash_video(self):
        """选一个 ≤10 秒的视频做启动动画"""
        try:
            res = _WINDOW.create_file_dialog(
                webview.OPEN_DIALOG,
                allow_multiple=False,
                file_types=("视频 (*.mp4;*.webm;*.mov;*.gif)", "所有文件 (*.*)"),
            )
            if not res:
                return {"error": "已取消"}
            src = res[0] if isinstance(res, (list, tuple)) else res
            if not os.path.exists(src):
                return {"error": "文件不存在"}

            dur = self._video_duration_seconds(src)
            if dur is None:
                return {"error": "读不出视频时长，换个 mp4 试试"}
            if dur > 10.5:
                return {"error": "时长 %.1f 秒，超过 10 秒了" % dur}

            ext = os.path.splitext(src)[1].lower() or ".mp4"
            dst_dir = WEB_DIR
            os.makedirs(dst_dir, exist_ok=True)
            dst = os.path.join(dst_dir, "splash_video" + ext)
            for old in os.listdir(dst_dir):
                if old.startswith("splash_video."):
                    try:
                        os.remove(os.path.join(dst_dir, old))
                    except OSError:
                        pass
            import shutil
            shutil.copy2(src, dst)

            st = self._ui_state()
            splash = st.get("splash") or {}
            splash["video"] = os.path.basename(dst)
            st["splash"] = splash
            self._ui_state_save(st)
            return {"ok": True, "file": os.path.basename(dst), "duration": round(dur, 1)}
        except Exception as e:
            return {"error": str(e)}

    def clear_splash_video(self):
        st = self._ui_state()
        splash = st.get("splash") or {}
        splash.pop("video", None)
        st["splash"] = splash
        self._ui_state_save(st)
        dst_dir = WEB_DIR
        try:
            for old in os.listdir(dst_dir):
                if old.startswith("splash_video."):
                    os.remove(os.path.join(dst_dir, old))
        except Exception:
            pass
        return {"ok": True}

    def get_ui_settings(self):
        st = self._ui_state()
        splash = st.get("splash") or {}
        return {
            "splash_enabled": splash.get("enabled", True),
            "splash_title": splash.get("title", "AVATAR FORGE"),
            "splash_sub": splash.get("sub", "VRChat 工具箱"),
            "splash_ms": int(splash.get("min_ms", 1200)),
            "unity_path": st.get("unity_path", ""),
            "sponsor_url": st.get("sponsor_url", ""),
            "fx": st.get("fx", "liquid"),
            "theme": st.get("theme", "dark"),
            "splash_video": splash.get("video", ""),
            "splash_video_exists": bool(splash.get("video")) and os.path.exists(
                os.path.join(WEB_DIR, splash.get("video", ""))),
        }

    def set_ui_settings(self, data):
        st = self._ui_state()
        splash = st.get("splash") or {}
        if "splash_enabled" in data:
            splash["enabled"] = bool(data["splash_enabled"])
        if "splash_title" in data:
            splash["title"] = str(data["splash_title"])[:40]
        if "splash_sub" in data:
            splash["sub"] = str(data["splash_sub"])[:40]
        if "sponsor_url" in data:
            st["sponsor_url"] = str(data["sponsor_url"]).strip()[:300]
        if "theme" in data:
            th = str(data["theme"])
            st["theme"] = th if th in ("dark", "light") else "dark"
        if "fx" in data:
            fx = str(data["fx"])
            st["fx"] = fx if fx in ("none", "frost", "liquid") else "liquid"
        if "splash_ms" in data:
            try:
                splash["min_ms"] = max(0, min(10000, int(data["splash_ms"])))
            except Exception:
                pass
        st["splash"] = splash
        ok = self._ui_state_save(st)
        return {"ok": ok, "settings": self.get_ui_settings()}

    # ---------- 版本更新 ----------
    def _version_tuple(self, v):
        import re as _re
        nums = _re.findall(r"\d+", str(v or ""))
        return tuple(int(x) for x in nums[:3]) or (0,)

    def get_update_config(self):
        st = self._ui_state()
        up = st.get("update") or {}
        return {
            "feed": up.get("feed", ""),
            "page": up.get("page", "https://www.vrcw.net/"),
            "enabled": bool(up.get("enabled", True)),
            "repo": up.get("repo", ""),
            "current": APP_VERSION,
        }

    def set_update_config(self, feed, page, repo=""):
        st = self._ui_state()
        old = st.get("update") or {}
        st["update"] = {
            "feed": str(feed or "").strip(),
            "page": str(page or "").strip(),
            "repo": str(repo or old.get("repo", "")).strip(),
            "enabled": old.get("enabled", True),
        }
        ok = self._ui_state_save(st)
        return {"ok": ok, "config": self.get_update_config()}

    def _fetch_json_first(self, urls):
        """按顺序试多个地址，返回第一个能解析的 JSON"""
        last_err = ""
        for u in urls:
            try:
                req = urllib.request.Request(u, headers={
                    "User-Agent": "AvatarForge/" + APP_VERSION,
                    "Accept": "application/json",
                })
                with urllib.request.urlopen(req, timeout=10) as resp:
                    return json.loads(resp.read().decode("utf-8", "ignore")), u, ""
            except Exception as e:
                last_err = "%s: %s" % (u, e)
                continue
        return None, "", last_err

    def check_updates(self):
        """走 GitHub 仓库：jsDelivr 优先，raw 兜底"""
        cfg = self.get_update_config()
        repo = (cfg.get("repo") or "").strip().strip("/")
        feed = (cfg.get("feed") or "").strip()

        urls = []
        if repo and "/" in repo:
            urls.append("https://cdn.jsdelivr.net/gh/%s@main/version.json" % repo)
            urls.append("https://raw.githubusercontent.com/%s/main/version.json" % repo)
        if feed:
            urls.append(feed)
        if not urls:
            return {"error": "还没设置更新源（仓库名或 version.json 地址）", "current": APP_VERSION}

        data, used, err = self._fetch_json_first(urls)
        if data is None:
            return {"error": "连不上更新源，请检查网络或仓库名：%s" % err, "current": APP_VERSION}

        latest = str(data.get("version") or data.get("latest") or "").strip()
        if not latest:
            return {"error": "更新文件格式不对（缺 version 字段）", "current": APP_VERSION}

        cur_t = self._version_tuple(APP_VERSION)
        new_t = self._version_tuple(latest)
        kind = "none"
        if new_t > cur_t:
            if len(new_t) > 1 and len(cur_t) > 1:
                kind = "major" if new_t[0] > cur_t[0] else "minor"
            else:
                kind = "major" if new_t[0] > cur_t[0] else "minor"

        page = data.get("page") or ("https://github.com/%s/releases/latest" % repo if repo else cfg.get("page", ""))
        return {
            "current": APP_VERSION,
            "latest": latest,
            "kind": kind,
            "notes": data.get("notes") or "",
            "page": page,
            "repo": repo,
            "feed": used,
            "error": "",
        }

    def open_sponsor(self):
        url = (self._ui_state().get("sponsor_url") or "").strip()
        if not url:
            return {"error": "还没设置赞助页地址，去设置里填爱发电链接"}
        try:
            webbrowser.open(url)
            return {"ok": True, "url": url}
        except Exception as e:
            return {"error": str(e)}

    def open_asset_page(self):
        cfg = self.get_update_config()
        try:
            webbrowser.open(cfg["page"])
            return True
        except Exception:
            return False

    # ---------- B 站解析 ----------
    def _bili_get(self, url):
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
            "Referer": "https://www.bilibili.com/",
        })
        with urllib.request.urlopen(req, timeout=12) as resp:
            return json.loads(resp.read().decode("utf-8", "ignore"))

    def bili_parse(self, raw):
        """解析 B 站视频 / 直播间链接，返回标题、UP、封面、时长等"""
        import re as _re
        raw = str(raw or "").strip()
        if not raw:
            return {"error": "链接是空的"}

        # 短链先跟随跳转
        if "b23.tv" in raw:
            try:
                req = urllib.request.Request(raw, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=12) as resp:
                    raw = resp.geturl() or raw
            except Exception as e:
                return {"error": "短链解析失败：%s" % e}

        # 直播间
        live = _re.search(r"live\.bilibili\.com/(?:h5/)?(\d+)", raw)
        if live:
            room = live.group(1)
            try:
                data = self._bili_get("https://api.live.bilibili.com/room/v1/Room/get_info?room_id=" + room)
                d = (data or {}).get("data") or {}
                return {
                    "type": "直播间",
                    "title": d.get("title", ""),
                    "owner": "",
                    "cover": d.get("user_cover", "") or d.get("keyframe", ""),
                    "duration": "",
                    "desc": d.get("description", ""),
                    "url": "https://live.bilibili.com/" + room,
                    "extra": {"状态": "直播中" if d.get("live_status") == 1 else "未开播",
                              "人气": d.get("online", "")},
                }
            except Exception as e:
                return {"error": "直播信息读取失败：%s" % e}

        # 视频：BV 或 av
        bvid = _re.search(r"(BV[0-9A-Za-z]{10})", raw)
        aid = _re.search(r"av(\d+)", raw, _re.I)
        if not bvid and not aid:
            if _re.search(r"^\d+$", raw):
                return {"error": "这是 av 号吗？前面要带 av，例如 av170001"}
            return {"error": "没识别到 BV 号 / av 号 / 直播间链接"}

        q = "bvid=" + bvid.group(1) if bvid else "aid=" + aid.group(1)
        try:
            data = self._bili_get("https://api.bilibili.com/x/web-interface/view?" + q)
        except Exception as e:
            return {"error": "接口请求失败：%s" % e}

        if (data or {}).get("code") != 0:
            return {"error": "B 站返回错误：%s" % (data or {}).get("message", "未知")}

        d = data.get("data") or {}
        owner_info = d.get("owner") or {}
        owner = owner_info.get("name", "")
        owner_mid = owner_info.get("mid", 0)
        dur = int(d.get("duration") or 0)
        stat = d.get("stat") or {}
        pages = []
        for pg in (d.get("pages") or []):
            pages.append({
                "page": pg.get("page"),
                "part": pg.get("part") or ("P%d" % (pg.get("page") or 0)),
                "duration": int(pg.get("duration") or 0),
            })
        return {
            "type": "视频",
            "title": d.get("title", ""),
            "owner": owner,
            "cover": d.get("pic", ""),
            "duration": "%d:%02d" % (dur // 60, dur % 60),
            "desc": (d.get("desc") or "")[:300],
            "bvid": d.get("bvid") or "",
            "owner_mid": owner_mid,
            "owner_url": ("https://space.bilibili.com/%s" % owner_mid) if owner_mid else "",
            "pages": pages,
            "url": "https://www.bilibili.com/video/" + (d.get("bvid") or ""),
            "extra": {
                "播放": stat.get("view", 0),
                "点赞": stat.get("like", 0),
                "分P": len(pages),
            },
        }

    def copy_text(self, text):
        """复制到剪贴板（走 PowerShell，避免浏览器权限问题）"""
        try:
            p = subprocess.run(["powershell", "-NoProfile", "-Command",
                                "Set-Clipboard -Value $args[0]", "--", str(text)],
                               capture_output=True, timeout=15, creationflags=0x08000000)
            return p.returncode == 0
        except Exception:
            return False

    def changelog(self):
        """返回版本信息与是否已读"""
        import json as _json
        state_file = os.path.join(HERE, "data", "ui_state.json")
        seen = ""
        try:
            with open(state_file, "r", encoding="utf-8") as f:
                seen = _json.load(f).get("changelog_seen", "")
        except Exception:
            seen = ""
        return {
            "version": APP_VERSION,
            "date": APP_DATE,
            "seen": seen == APP_VERSION,
            "entries": CHANGELOG_FORMAL,
            "notes": APP_NOTES,
            "requirements": APP_REQUIREMENTS,
        }

    def mark_changelog_seen(self):
        import json as _json
        state_file = os.path.join(HERE, "data", "ui_state.json")
        try:
            os.makedirs(os.path.dirname(state_file), exist_ok=True)
            data = {}
            if os.path.exists(state_file):
                try:
                    with open(state_file, "r", encoding="utf-8") as f:
                        data = _json.load(f)
                except Exception:
                    data = {}
            data["changelog_seen"] = APP_VERSION
            with open(state_file, "w", encoding="utf-8") as f:
                _json.dump(data, f, ensure_ascii=False)
            return True
        except Exception:
            return False

    # ---------- 自己的 VRChat 收藏（不依赖 Axis）----------
    def _fav_file(self):
        return os.path.join(HERE, "data", "vrc_favorites.json")

    def _fav_load(self):
        try:
            with open(self._fav_file(), "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _fav_save(self, items):
        try:
            os.makedirs(os.path.dirname(self._fav_file()), exist_ok=True)
            with open(self._fav_file(), "w", encoding="utf-8") as f:
                json.dump(items, f, ensure_ascii=False, indent=1)
            return True
        except Exception:
            return False

    def vrc_fav_backfill(self):
        """给没有来源字段的老收藏补上（默认算 Axis，因为是那会儿导进来的）"""
        items = self._fav_load()
        changed = False
        for it in items:
            if not it.get("source"):
                it["source"] = "Axis"
                changed = True
        if changed:
            self._fav_save(items)
        return True

    # ---------- VR 设备：心率 / 追踪器 / 灯塔 ----------
    def hr_start(self, address=None):
        if not hasattr(self, "_hr") or self._hr is None:
            self._hr = vrcdev.HeartRateMonitor()
        ok = self._hr.start(address)
        return {"started": ok, "status": self._hr.snapshot()}

    def hr_stop(self):
        if getattr(self, "_hr", None):
            self._hr.stop()
        return True

    def hr_status(self):
        if not getattr(self, "_hr", None):
            return {"bpm": 0, "connected": False, "device": "", "status": "未启动", "error": ""}
        return self._hr.snapshot()

    def local_ip(self):
        try:
            import socket as _s
            sk = _s.socket(_s.AF_INET, _s.SOCK_DGRAM)
            sk.connect(("8.8.8.8", 80))
            ip = sk.getsockname()[0]
            sk.close()
            return ip
        except Exception:
            return "127.0.0.1"

    def hr_bridge_start(self):
        ok = self._hr_bridge.start()
        return {"ok": ok, "status": self._hr_bridge.snapshot()}

    def hr_bridge_stop(self):
        self._hr_bridge.stop()
        return True

    def hr_bridge_status(self):
        return self._hr_bridge.snapshot()

    def trackers_list(self):
        return vrcdev.list_trackers()

    def lighthouses(self):
        return vrcdev.lighthouse_info()

    def open_lighthouse_console(self):
        return vrcdev.open_lighthouse_console()

    def vrc_fav_list(self):
        self.vrc_fav_backfill()
        items = self._fav_load()
        for it in items:
            if not it.get("url"):
                vid = it.get("id", "")
                if vid.startswith("avtr_"):
                    it["url"] = "https://vrchat.com/home/avatar/" + vid
                elif vid.startswith("wrld_"):
                    it["url"] = "https://vrchat.com/home/world/" + vid
        return items

    def vrc_fav_add(self, raw):
        """支持粘贴 avtr_xxx / wrld_xxx 或完整链接"""
        import re as _re
        raw = str(raw or "").strip()
        if not raw:
            return {"error": "内容是空的"}
        m = _re.search(r"(avtr_[0-9a-fA-F-]{36}|wrld_[0-9a-fA-F-]{36})", raw)
        if not m:
            return {"error": "没识别到 avtr_ 或 wrld_ 开头的 ID"}
        vid = m.group(1)
        kind = "模型" if vid.startswith("avtr_") else "世界"
        url = ("https://vrchat.com/home/avatar/" if kind == "模型" else "https://vrchat.com/home/world/") + vid
        items = self._fav_load()
        if any(x.get("id") == vid for x in items):
            return {"error": "已经在收藏里了"}
        items.insert(0, {"type": kind, "id": vid, "url": url, "added": int(time.time()), "source": "手动"})
        self._fav_save(items)
        return {"ok": True, "item": items[0], "count": len(items)}

    def vrc_fav_remove(self, vid):
        items = [x for x in self._fav_load() if x.get("id") != vid]
        self._fav_save(items)
        return len(items)

    def vrc_fav_import_vrcx(self):
        """从 VRCX 的数据库导入收藏（只读，不改 VRCX 的东西）"""
        import sqlite3
        cands = [
            os.path.join(os.environ.get("APPDATA", ""), "VRCX", "VRCX.sqlite3"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "VRCX", "VRCX.sqlite3"),
        ]
        db = next((p for p in cands if os.path.exists(p)), None)
        if not db:
            return {"error": "没找到 VRCX 的数据库（装了 VRCX 才会有）"}
        try:
            con = sqlite3.connect("file:%s?mode=ro" % db.replace("\\", "/"), uri=True, timeout=5)
            rows = []
            for table, col, kind in (("favorite_avatar", "avatar_id", "模型"),
                                     ("favorite_world", "world_id", "世界")):
                try:
                    for (vid,) in con.execute("select %s from %s" % (col, table)):
                        rows.append((kind, str(vid or "")))
                except Exception:
                    pass
            con.close()
        except Exception as e:
            return {"error": str(e)}

        items = self._fav_load()
        have = {x.get("id") for x in items}
        added = 0
        for kind, vid in rows:
            if not (vid.startswith("avtr_") or vid.startswith("wrld_")) or vid in have:
                continue
            url = ("https://vrchat.com/home/avatar/" if kind == "模型" else "https://vrchat.com/home/world/") + vid
            items.append({"type": kind, "id": vid, "url": url, "added": int(time.time()), "source": "VRCX"})
            have.add(vid)
            added += 1
        self._fav_save(items)
        return {"ok": True, "added": added, "total": len(items)}

    def vrc_fav_import_axis(self):
        """从 Axis 一次性导入收藏（导完就可以卸载 Axis）"""
        import sqlite3
        cands = [
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Axis", "favorites.db"),
            os.path.join(os.environ.get("APPDATA", ""), "Axis", "favorites.db"),
        ]
        db = next((p for p in cands if os.path.exists(p)), None)
        if not db:
            return {"error": "没找到 Axis 的收藏库（可能已经卸了）"}
        try:
            con = sqlite3.connect(db)
            rows = con.execute("select kind, id from favorites").fetchall()
            con.close()
        except Exception as e:
            return {"error": str(e)}

        items = self._fav_load()
        have = {x.get("id") for x in items}
        added = 0
        for kind, vid in rows:
            vid = str(vid or "")
            if not (vid.startswith("avtr_") or vid.startswith("wrld_")):
                continue
            if vid in have:
                continue
            t = "模型" if vid.startswith("avtr_") else "世界"
            url = ("https://vrchat.com/home/avatar/" if t == "模型" else "https://vrchat.com/home/world/") + vid
            items.append({"type": t, "id": vid, "url": url, "added": int(time.time()), "source": "Axis"})
            have.add(vid)
            added += 1
        self._fav_save(items)
        return {"ok": True, "added": added, "total": len(items)}

    def list_axis_favorites(self):
        """读 Axis 的收藏数据库，返回 VRChat 模型/世界列表"""
        import sqlite3
        import glob
        cands = [
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Axis", "favorites.db"),
            os.path.join(os.environ.get("APPDATA", ""), "Axis", "favorites.db"),
        ]
        db = next((p for p in cands if os.path.exists(p)), None)
        if not db:
            return {"error": "没找到 Axis 的收藏数据库"}
        try:
            con = sqlite3.connect(db)
            cur = con.cursor()
            rows = cur.execute("select kind, id from favorites order by seq desc").fetchall()
            con.close()
        except Exception as e:
            return {"error": str(e)}

        items = []
        for kind, vid in rows:
            vid = str(vid or "")
            if kind == 1 and vid.startswith("avtr_"):
                items.append({"type": "模型", "id": vid, "url": "https://vrchat.com/home/avatar/" + vid})
            elif kind == 2 and vid.startswith("wrld_"):
                items.append({"type": "世界", "id": vid, "url": "https://vrchat.com/home/world/" + vid})
            else:
                items.append({"type": "未知", "id": vid, "url": ""})
        return {"db": db, "items": items}

    def booth_keyword(self, name):
        return AVATAR_KEYWORDS.get(name, name)

    def booth_search(self, kw):
        url = f"{BOOTH_BASE}/zh-cn/search/{urllib.parse.quote(kw)}"
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                page = resp.read().decode("utf-8", errors="ignore")
        except Exception as e:
            return {"error": str(e)}

        items = []
        for m in re.finditer(r'href="(https://booth\.pm/[a-z\-]+/items/\d+)"[^>]*>(.*?)</a>', page, re.S):
            title = html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
            if title and len(title) > 3:
                items.append({"title": title[:90], "link": m.group(1)})
            if len(items) >= 40:
                break
        return items



APP_VERSION = "1.1.2"
APP_DATE = "2026-12-02"

# 正式版（给别人看）
CHANGELOG_FORMAL = [
    {
        "version": "1.1.2", "date": "2026-12-03", "tag": "stable",
        "summary": "更新检查接通 GitHub。",
        "sections": {
            "新增": [
                "更新检查走 GitHub 仓库：优先 jsDelivr 加速，失败自动回退 raw",
                "设置里填「用户名/仓库名」即可，不需要自备服务器",
                "发现新版本后可直接跳 Releases 下载",
            ],
            "说明": [
                "仓库里放一个 version.json 就够，格式：{\"version\":\"1.2.0\",\"notes\":\"更新说明\"}",
            ],
        },
    },
    {
        "version": "1.1.1", "date": "2026-12-03", "tag": "stable",
        "summary": "支持作者入口。",
        "sections": {
            "新增": [
                "侧栏「支持作者」按钮，打开后在设置里填赞助页地址即可",
                "赞助页地址保存在本地设置里，不联网、不上报",
            ],
        },
    },
    {
        "version": "1.1.0", "date": "2026-12-03", "tag": "stable",
        "summary": "支持手机推送心率。",
        "sections": {
            "新增": [
                "设备页新增「手机心率推送」：本机开一个 8765 端口接收",
                "支持 GET /hr?bpm=75 与 POST /hr {\"bpm\":75} 两种推送方式",
                "收到的实时心率可直接用 {心率} 变量发到 VRChat 状态轮播",
                "界面显示本机 IP，手机端照着填即可",
            ],
            "说明": [
                "PC 端不再强依赖蓝牙直连，手机读健康数据再推过来更稳",
            ],
        },
    },
    {
        "version": "1.0.0", "date": "2026-12-03", "tag": "stable",
        "summary": "首个正式版。",
        "sections": {
            "新增": [
                "提供安装包：安装向导、桌面与开始菜单快捷方式、可从系统里正常卸载",
                "首次启动检测 Unity 2022.3.22f1，缺失时可跳官网或手动指定",
                "首页导航、日间/夜间主题、毛玻璃与液态玻璃三档显示效果",
                "B站视频解析、VRChat OSC 小工具、素材库、设备页与性能悬浮窗",
            ],
            "说明": [
                "安装包不带任何个人数据，安装后首次启动会重新生成 data 目录",
            ],
        },
    },
    {
        "version": "0.3.1", "date": "2026-12-03", "tag": "beta",
        "summary": "Unity 检测只在首次启动执行。",
        "sections": {
            "优化": [
                "已检测过（或已点过稍后）就不再现扫盘、不再弹窗，后续升级版本也不会重复检测",
            ],
        },
    },
    {
        "version": "0.3.0", "date": "2026-12-03", "tag": "beta",
        "summary": "Unity 环境检测。",
        "sections": {
            "新增": [
                "首次启动自动检测 Unity 2022.3.22f1（会翻 Unity Hub 的安装记录）",
                "没检测到会弹窗：可去官网存档下载，或手动指定 Unity.exe 路径",
                "设置里显示当前 Unity 路径，可随时重新指定",
                "启动 Unity 时优先用你指定的路径",
            ],
        },
    },
    {
        "version": "0.2.9", "date": "2026-12-03", "tag": "beta",
        "summary": "玻璃效果改为全局。",
        "sections": {
            "优化": [
                "毛玻璃/液态玻璃不再只作用于卡片，按钮、输入框、表格头、列表项、导航项全部玻璃化",
                "背景加了柔和光斑，玻璃透出来的层次更明显",
                "日间模式下全局玻璃单独适配",
            ],
        },
    },
    {
        "version": "0.2.8", "date": "2026-12-03", "tag": "beta",
        "summary": "日间/夜间主题。",
        "sections": {
            "新增": [
                "主题切换：夜间（黑）/ 日间（白），设置里可选",
                "侧栏加了「切换日间/夜间」快捷按钮，一键换",
                "日间模式下毛玻璃与液态玻璃单独适配，不会糊成一片",
            ],
        },
    },
    {
        "version": "0.2.7", "date": "2026-12-03", "tag": "beta",
        "summary": "界面效果与文案调整。",
        "sections": {
            "新增": [
                "显示效果三档可选：无效果 / 毛玻璃 / 液态玻璃（设置里切换）",
                "液态玻璃带表面颗粒、悬停光斑与泛蓝描边",
                "首页方块与各页说明文案改为口语化表达",
            ],
        },
    },
    {
        "version": "0.2.6", "date": "2026-12-03", "tag": "beta",
        "summary": "新增首页导航。",
        "sections": {
            "新增": [
                "启动后先显示首页，七个模块以方块形式排列，点一下直接进入",
                "方块有悬停动效，进入模块后可用左侧栏切换",
            ],
        },
    },
    {
        "version": "0.2.5", "date": "2026-12-03", "tag": "beta",
        "summary": "动效节奏调整。",
        "sections": {
            "优化": [
                "页面切换放慢到 0.46 秒并改用更顺的缓出曲线，加入轻微模糊过渡",
                "卡片错层延迟加大，弹窗入场同步放慢",
            ],
        },
    },
    {
        "version": "0.2.4", "date": "2026-12-03", "tag": "beta",
        "summary": "界面动效。",
        "sections": {
            "新增": [
                "切换页面时淡入并轻微上移，卡片按顺序错层出现",
                "弹窗打开时轻微缩放入场",
            ],
        },
    },
    {
        "version": "0.2.3", "date": "2026-12-03", "tag": "beta",
        "summary": "侧栏命名调整。",
        "sections": {
            "变更": [
                "侧栏「B站」改为「B站视频解析」",
                "侧栏「VRChat」改为「VRChat 小工具」，与页面标题一致",
            ],
        },
    },
    {
        "version": "0.2.2", "date": "2026-12-03", "tag": "beta",
        "summary": "B 站解析补全，更新入口文案调整。",
        "sections": {
            "新增": [
                "B 站：复制链接、打开 UP 主主页",
                "B 站：多 P 视频显示分 P 下拉，选中直接跳转对应分 P",
            ],
            "变更": [
                "更新弹窗的下载按钮改名为「获取新版本」，点击仍提示联系作者",
            ],
        },
    },
    {
        "version": "0.2.1", "date": "2026-12-02", "tag": "beta",
        "summary": "更新入口调整。",
        "sections": {
            "变更": [
                "保留「检查更新」功能，可判断小版本/大版本",
                "下载按钮暂未开放，点击会提示联系作者本人",
            ],
        },
    },
    {
        "version": "0.2.0", "date": "2026-12-02", "tag": "beta",
        "summary": "新增 B 站解析页面。",
        "sections": {
            "新增": [
                "B 站解析：支持视频链接、b23.tv 短链、BV 号、av 号与直播间",
                "解析结果展示标题、UP 主、时长、封面、播放/点赞/分P",
                "一键复制标题、打开原视频",
            ],
            "说明": [
                "仅做信息解析与复制，不提供下载；抖音、快手未实现",
            ],
        },
    },
    {
        "version": "0.1.9", "date": "2026-12-02", "tag": "beta",
        "summary": "清理状态轮播的预置文案。",
        "sections": {
            "变更": [
                "状态轮播默认只保留变量模板，去掉预置的口语句子",
            ],
        },
    },
    {
        "version": "0.1.8", "date": "2026-12-02", "tag": "beta",
        "summary": "拆分公告与更新，新增版本检查。",
        "sections": {
            "新增": [
                "「更新」功能：可配置更新源 JSON，自动判断小版本/大版本更新，并跳转到下载页",
                "更新源与下载页地址均可在弹窗内修改并保存",
            ],
            "变更": [
                "侧栏按钮拆分为「公告」（更新说明）与「更新」（检查新版本）",
                "侧栏 Logo 改为应用图标，与 exe 图标一致",
            ],
        },
    },
    {
        "version": "0.1.7", "date": "2026-12-02", "tag": "beta",
        "summary": "启动动画可自定义，程序更名为「工具箱」。",
        "sections": {
            "新增": [
                "启动动画设置：可开关、可改主标题与副标题、可设最短停留时间",
                "支持把 10 秒以内的视频当作启动动画（MP4/WebM/MOV/GIF）",
                "设置入口在左侧边栏底部",
            ],
            "变更": [
                "程序名称由「改模工作台」改为「工具箱」",
                "版本号改回 0.1.x，小更新不再动大版本",
            ],
        },
    },
    {
        "version": "0.1.6", "date": "2026-12-02", "tag": "stable",
        "summary": "新增设备页：心率、追踪器与灯塔信息。",
        "sections": {
            "新增": [
                "心率监测：连接支持标准心率服务（HRS 0x180D）的蓝牙手表/手环，实时显示 BPM",
                "追踪器列表：通过 OpenVR 读取 SteamVR 设备型号、序列号、电量与连接状态（需 SteamVR 运行）",
                "灯塔信息：读取 SteamVR 配置中的基站序列号、信道与模式（只读）",
            ],
            "说明": [
                "灯塔开关机依赖厂商 BLE 私有协议与配对密钥，本版本未实现",
                "追踪器调整（校准/角色分配）需在 SteamVR 内完成，本程序仅做状态读取",
            ],
        },
    },
    {
        "version": "0.1.5", "date": "2026-12-02", "tag": "stable",
        "summary": "收藏增加来源标记，并支持从 VRCX 导入。",
        "sections": {
            "新增": [
                "收藏条目记录来源（手动 / Axis / VRCX），列表中直接可见",
                "支持从 VRCX 数据库导入收藏（只读访问，不修改 VRCX 数据）",
            ],
            "优化": [
                "从 Axis 导入的条目自动标注来源为 Axis",
            ],
        },
    },
    {
        "version": "0.1.4", "date": "2026-12-02", "tag": "stable",
        "summary": "收藏数据本地化，去除对外部工具的依赖。",
        "sections": {
            "新增": [
                "本地收藏系统：支持粘贴 avtr_ / wrld_ 标识或 VRChat 官网链接添加，支持删除与跳转",
                "收藏迁移：可从 Axis 一次性导入历史收藏，导入后即可卸载该工具",
            ],
            "变更": [
                "收藏数据存储于 data/vrc_favorites.json，不再读取外部数据库",
            ],
        },
    },
    {
        "version": "0.1.3", "date": "2026-12-02", "tag": "stable",
        "summary": "加入 VRChat OSC 集成、消息翻译与性能监控。",
        "sections": {
            "新增": [
                "VRChat OSC 集成：聊天框消息发送、打字状态指示",
                "状态轮播：支持 {时间} {GPU使用率} {GPU温度} {CPU使用率} {内存使用率} {显存} 变量替换，按设定间隔循环发送",
                "消息翻译：中文与英文/日文互译，自动识别源语言",
                "定时关机与玩家进出日志解析",
                "性能监控悬浮窗：GPU 利用率、显存、CPU、内存，置顶可拖动",
                "素材库拼音检索与模糊匹配",
            ],
            "优化": [
                "端口探测改为并行执行，耗时由 1.56s 降至 0.28s",
            ],
        },
    },
    {
        "version": "0.1.2", "date": "2026-12-02", "tag": "stable",
        "summary": "素材库增加缩略图与元数据管理能力。",
        "sections": {
            "新增": [
                "素材缩略图：优先采用同目录封面图，缺失时回退至包内预览",
                "素材分类、收藏、套装分组与备注",
                "从备注提取 BOOTH 链接",
                "导入至 Unity 工程、导出 CSV 清单、大图预览、包内文件列表",
            ],
        },
    },
    {
        "version": "0.1.1", "date": "2026-12-02", "tag": "stable",
        "summary": "稳定性与性能问题修复。",
        "sections": {
            "修复": [
                "扫描任务阻塞界面线程导致窗口无响应，已迁移至后台线程",
                "单实例互斥体检测失效，可能启动多个实例并争用缓存",
                "动态内容未做转义，文件名含保留字符时布局异常",
                "缩略图与日志文件无上限增长",
            ],
        },
    },
]

APP_NOTES = [
    "心率要手表先开「心率广播」，不然搜不到",
    "追踪器要 SteamVR 开着才能读",
    "灯塔只能看信息，开关机没做（要私有协议）",
    "VRChat 里得开 OSC，不然发不出消息",
    "翻译一天 5000 字，用完等明天",
    "素材库第一次扫十几秒，之后快",
    "data 文件夹别删，存着你的收藏和备注",
    "导入工程会另开一个 Unity",
    "浮窗没有真 FPS，要挂钩渲染，没做",
]

APP_REQUIREMENTS = [
    "Windows 10 / 11（64 位）",
    "WebView2 运行时（Windows 11 自带，Win10 若缺失需安装）",
    "VRChat OSC 功能需在游戏内保持开启（默认开启）",
]


def ensure_single_instance():
    """同一时间只允许一个实例；已有实例时尝试把它的窗口叫到前面"""
    try:
        import ctypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.CreateMutexW(None, False, "AvatarForge_SingleInstance_v2")
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            hwnd = user32.FindWindowW(None, "Avatar Forge · VRChat 工具箱")
            if hwnd:
                user32.ShowWindow(hwnd, 9)
                user32.SetForegroundWindow(hwnd)
            else:
                user32.MessageBoxW(None,
                    "VRChat 工具箱已经在运行了。\n\n如果找不到窗口，请用任务管理器结束旧的工具箱.exe。",
                    "Avatar Forge", 0x40)
            return False
        return True
    except Exception:
        return True


def _probe(window):
    """调试用：页面加载后回读 DOM 状态"""
    import time as _t
    _t.sleep(4)
    try:
        lines = []
        lines.append("url=" + str(window.get_current_url()))
        lines.append("bootLog=" + str(window.evaluate_js("typeof bootLog")))
        lines.append("bodyLen=" + str(window.evaluate_js("document.body ? document.body.innerHTML.length : -1")))
        lines.append("navCount=" + str(window.evaluate_js("document.querySelectorAll('.nav-item').length")))
        lines.append("hasVrPage=" + str(window.evaluate_js("!!document.getElementById('page-vrchat')")))
        lines.append("splash=" + str(window.evaluate_js("!!document.getElementById('splash')")))
        with open(os.path.join(HERE, "probe.log"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
    except Exception as e:
        with open(os.path.join(HERE, "probe.log"), "w", encoding="utf-8") as f:
            f.write("PROBE ERR: %s" % e)


def _step(msg):
    try:
        print("STEP " + msg, flush=True)
    except Exception:
        pass



def run_uninstall():
    """卸载：删快捷方式、注册表，然后安排删除自身目录"""
    import winreg
    appdata = os.environ.get("APPDATA", "")
    userprofile = os.environ.get("USERPROFILE", "")
    targets = [
        os.path.join(userprofile, "Desktop", "VRChat 工具箱.lnk"),
        os.path.join(appdata, "Microsoft", "Windows", "Start Menu", "Programs", "VRChat 工具箱.lnk"),
    ]
    for p in targets:
        try:
            if os.path.exists(p):
                os.remove(p)
        except Exception:
            pass

    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER,
                         r"Software\Microsoft\Windows\CurrentVersion\Uninstall\VRChatToolbox")
    except Exception:
        pass

    here = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
    try:
        # 延迟几秒后删除自身目录（等本进程完全退出）
        ps = ("Start-Sleep -Seconds 2; "
              "Remove-Item -LiteralPath '%s' -Recurse -Force") % here.replace("'", "''")
        subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
                         creationflags=0x08000000, close_fds=True)
    except Exception:
        pass


def main():
    if not ensure_single_instance():
        return

    api = Api()

    url = INDEX
    _tab = os.environ.get("AF_TAB")
    if _tab:
        url += "?tab=" + _tab
    _sel = os.environ.get("AF_SEL")
    if _sel:
        url += "&sel=" + _sel

    window = webview.create_window(
        "Avatar Forge · VRChat 工具箱",
        url=url,
        js_api=api,
        width=1150,
        height=740,
        min_size=(900, 600),
        background_color="#0d0e12",
    )

    global _WINDOW
    _WINDOW = window

    storage = os.path.join(HERE, "data", "webview2")
    try:
        os.makedirs(storage, exist_ok=True)
    except Exception:
        storage = None

    webview.start(debug=bool(os.environ.get('AF_DEBUG')), private_mode=False, storage_path=storage)


if __name__ == "__main__":
    if "--uninstall" in sys.argv:
        run_uninstall()
        sys.exit(0)

    if "--overlay" in sys.argv:
        import overlay
        overlay.Overlay().mainloop()
    else:
        main()
