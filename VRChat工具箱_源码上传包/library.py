#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
素材库索引：扫描 .unitypackage，抽 preview.png 做缩略图，统计元数据
缓存到 data/library.json，按 (路径, 大小, 修改时间) 判断是否需要重新解析
"""

import os
import io
import json
import gzip
import tarfile
import hashlib
import difflib

from PIL import Image

try:
    from pypinyin import lazy_pinyin, Style
except Exception:
    lazy_pinyin = None


def pinyin_keys(name):
    """返回 (全拼, 首字母)，用于拼音搜索"""
    if not lazy_pinyin or not name:
        return "", ""
    try:
        full = "".join(lazy_pinyin(name)).lower()
        init = "".join(lazy_pinyin(name, style=Style.FIRST_LETTER)).lower()
        return full, init
    except Exception:
        return "", ""

import sys as _sys

# 打包成 exe 后，__file__ 在临时解包目录里；数据要放在 exe 旁边才能持久化
if getattr(_sys, "frozen", False):
    HERE = os.path.dirname(_sys.executable)
else:
    HERE = os.path.dirname(os.path.abspath(__file__))

DATA_DIR = os.path.join(HERE, "data")
WEB_DIR = os.path.join(HERE, "web")
CACHE = os.path.join(DATA_DIR, "library.json")
THUMB_DIR = os.path.join(WEB_DIR, "thumbs")
COVERS = os.path.join(DATA_DIR, "covers.json")

CACHE_VERSION = 5
META_FILE = os.path.join(DATA_DIR, "meta.json")
SETS_FILE = os.path.join(DATA_DIR, "sets.json")


def load_sets():
    """返回 {套装名: [包路径, ...]}"""
    try:
        with open(SETS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_sets(data):
    try:
        os.makedirs(os.path.dirname(SETS_FILE), exist_ok=True)
        with open(SETS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def add_to_set(package_path, set_name):
    sets = load_sets()
    bucket = sets.setdefault(set_name, [])
    if package_path not in bucket:
        bucket.append(package_path)
    save_sets(sets)
    return True


def remove_from_set(package_path, set_name):
    sets = load_sets()
    if set_name in sets:
        sets[set_name] = [p for p in sets[set_name] if p != package_path]
        if not sets[set_name]:
            sets.pop(set_name)
        save_sets(sets)
    return True


def delete_set(set_name):
    sets = load_sets()
    sets.pop(set_name, None)
    save_sets(sets)
    return True


def sets_of(package_path):
    return [name for name, paths in load_sets().items() if package_path in paths]
CATEGORIES = ["素体", "服装", "妆容", "道具", "着色球", "未分类"]

CATEGORY_RULES = [
    ("素体", ("素体", "avatar", "本体", "body", "模特")),
    ("服装", ("衣服", "服装", "cloth", "dress", "outfit", "衣", "鞋", "裙", "袜", "外套")),
    ("妆容", ("妆容", "makeup", "eye", "瞳", "眉", "脸", "texture", "皮")),
    ("道具", ("道具", "prop", "饰品", "发饰", "hair", "耳", "饰", "武器", "帽")),
    ("着色球", ("着色", "shader", "toon", "matcap", "lut")),
]


def load_meta():
    try:
        with open(META_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_meta(data):
    try:
        os.makedirs(os.path.dirname(META_FILE), exist_ok=True)
        with open(META_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def set_item_meta(package_path, **kwargs):
    meta = load_meta()
    entry = meta.setdefault(package_path, {})
    entry.update({k: v for k, v in kwargs.items() if v is not None})
    save_meta(meta)
    return entry


def guess_category(path, name):
    s = (path + " " + name).lower()
    for cat, words in CATEGORY_RULES:
        if any(w in s for w in words):
            return cat
    return "未分类"


def decorate(item, meta, sets_map=None):
    """把用户元数据合并进条目（不改缓存本体）"""
    out = dict(item)
    m = meta.get(out.get("path", ""), {})
    out["category"] = m.get("category") or guess_category(out.get("path", ""), out.get("name", ""))
    out["favorite"] = bool(m.get("favorite"))
    out["note"] = m.get("note", "") or ""
    out["booth"] = m.get("booth", "") or ""
    path = out.get("path", "")
    if sets_map is None:
        out["sets"] = sets_of(path)
    else:
        out["sets"] = [name for name, paths in sets_map.items() if path in paths]
    py_full, py_init = pinyin_keys(out.get("name", ""))
    out["py_full"] = py_full
    out["py_init"] = py_init
    return out

EXT_GROUPS = {
    "tex": (".png", ".jpg", ".jpeg", ".tga", ".psd", ".exr"),
    "mat": (".mat",),
    "prefab": (".prefab",),
    "model": (".fbx", ".obj", ".blend"),
    "anim": (".anim", ".controller"),
}


def _ensure_dirs():
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    os.makedirs(THUMB_DIR, exist_ok=True)


def _thumb_name(path, size, mtime):
    key = f"{path}|{size}|{int(mtime)}".encode("utf-8", "ignore")
    return hashlib.md5(key).hexdigest() + ".png"


PREVIEW_PRIORITY = (".prefab", ".fbx", ".obj", ".blend", ".mat", ".png", ".jpg")


def parse_unitypackage(path):
    """返回 (统计信息 dict, 预览图 bytes 或 None)

    预览图选择顺序：prefab > fbx > obj > blend > mat > 单张贴图 > 最大的那张
    """
    stats = {"tex": 0, "mat": 0, "prefab": 0, "model": 0, "anim": 0, "files": 0}

    try:
        with tarfile.open(path, "r:gz") as tar:
            pathnames = {}
            previews = {}   # guid -> (bytes, size)

            for member in tar:
                if not member.isfile():
                    continue
                name = member.name
                if name.endswith("/pathname"):
                    guid = name.rsplit("/", 1)[0]
                    try:
                        f = tar.extractfile(member)
                        if f:
                            pathnames[guid] = f.read().decode("utf-8", "ignore").strip()
                    except Exception:
                        pass
                elif name.endswith("/preview.png"):
                    guid = name.rsplit("/", 1)[0]
                    try:
                        f = tar.extractfile(member)
                        if f:
                            data = f.read()
                            if data[:4] == b"\x89PNG":
                                previews[guid] = (data, member.size)
                    except Exception:
                        pass

            stats["files"] = len(pathnames)
            try:
                sample = sorted(pathnames.values())
                stats["sample"] = [x for x in sample if "/" in x][:40]
            except Exception:
                stats["sample"] = []
            for p in pathnames.values():
                low = p.lower()
                for key, exts in EXT_GROUPS.items():
                    if low.endswith(exts):
                        stats[key] += 1
                        break

        # 按资源类型优先挑选预览图
        best = None
        for ext in PREVIEW_PRIORITY:
            candidates = [
                (size, data) for guid, (data, size) in previews.items()
                if pathnames.get(guid, "").lower().endswith(ext)
            ]
            if candidates:
                candidates.sort(key=lambda x: x[0], reverse=True)
                best = candidates[0][1]
                break

        # 兜底：整包里最大的那张
        if best is None and previews:
            best = max(previews.values(), key=lambda x: x[1])[0]

        return stats, best
    except (tarfile.TarError, OSError, EOFError):
        return None, None



# 同目录里可能是封面的图（排除法线/遮罩等）
BAD_WORDS = ("normal", "_n.", "mask", "rough", "metal", "ao.", "spec", "height", "emission", "matcap")


def find_cover_image(pkg_path, max_side=720):
    """在同目录找作者放的封面图，返回 JPEG bytes 或 None"""
    folder = os.path.dirname(pkg_path)
    try:
        names = os.listdir(folder)
    except OSError:
        return None

    base = os.path.splitext(os.path.basename(pkg_path))[0].lower()
    cands = []
    for name in names:
        low = name.lower()
        if not low.endswith((".jpg", ".jpeg", ".png", ".webp")):
            continue
        if any(b in low for b in BAD_WORDS):
            continue
        fp = os.path.join(folder, name)
        try:
            size = os.path.getsize(fp)
        except OSError:
            continue
        if size < 15_000 or size > 8_000_000:
            continue
        cands.append((fp, size, low))

    if not cands:
        return None

    def rank(item):
        fp, size, low = item
        stem = os.path.splitext(low)[0]
        sim = difflib.SequenceMatcher(None, base, stem).ratio()
        return (sim, size)

    cands.sort(key=rank, reverse=True)
    fp = cands[0][0]

    try:
        im = Image.open(fp).convert("RGB")
        im.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=88)
        return buf.getvalue()
    except Exception:
        return None


def load_covers():
    try:
        with open(COVERS, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_covers(data):
    try:
        os.makedirs(os.path.dirname(COVERS), exist_ok=True)
        with open(COVERS, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def set_cover(package_path, image_path, max_side=720):
    """把指定图片设为某个包的封面，返回相对路径 thumbs/xxx.jpg"""
    _ensure_dirs()
    im = Image.open(image_path).convert("RGB")
    im.thumbnail((max_side, max_side))
    key = hashlib.md5(("cover|" + package_path + "|" + image_path).encode("utf-8", "ignore")).hexdigest()
    name = key + ".jpg"
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)
    with open(os.path.join(THUMB_DIR, name), "wb") as f:
        f.write(buf.getvalue())

    rel = "thumbs/" + name
    covers = load_covers()
    meta = load_meta()
    covers[package_path] = rel
    save_covers(covers)
    return rel


def clear_cover(package_path):
    covers = load_covers()
    meta = load_meta()
    if package_path in covers:
        covers.pop(package_path)
        save_covers(covers)
        return True
    return False

def cleanup_thumbs(keep_names):
    """删掉不再被引用的缩略图，避免只增不减"""
    try:
        keep = set(keep_names)
        removed = 0
        for name in os.listdir(THUMB_DIR):
            if name in keep:
                continue
            try:
                os.remove(os.path.join(THUMB_DIR, name))
                removed += 1
            except OSError:
                pass
        return removed
    except Exception:
        return 0


def scan(roots, force=False, progress=None):
    """扫描 roots 下所有 .unitypackage，返回条目列表"""
    _ensure_dirs()

    cache = {}
    if os.path.exists(CACHE) and not force:
        try:
            with open(CACHE, "r", encoding="utf-8") as f:
                cache = json.load(f)
        except Exception:
            cache = {}

    if cache.get("_v") != CACHE_VERSION:
        cache = {}

    items = []
    seen = set()
    covers = load_covers()
    meta = load_meta()
    sets_map = load_sets()

    for root_dir in roots:
        if not os.path.isdir(root_dir):
            continue
        for root, dirs, files in os.walk(root_dir):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for fn in files:
                if not fn.lower().endswith(".unitypackage"):
                    continue
                full = os.path.join(root, fn)
                try:
                    st = os.stat(full)
                except OSError:
                    continue

                if fn == '' or full is None:
                    continue
                seen.add(full)
                key = full
                cached = cache.get(key)
                if key == "_v":
                    continue
                if cached and cached.get("manual") and full not in covers:
                    cached = None
                need = (cached is None or force
                        or cached.get("size") != st.st_size
                        or cached.get("mtime") != int(st.st_mtime))

                if need:
                    if progress:
                        progress(f"解析 {fn} …")
                    stats, preview = parse_unitypackage(full)
                    if stats is None:
                        continue

                    thumb = None
                    manual = covers.get(full)
                    if manual and os.path.exists(os.path.join(WEB_DIR, manual.replace("/", os.sep))):
                        cached = {
                            "path": full,
                            "name": os.path.splitext(fn)[0],
                            "size": st.st_size,
                            "mtime": int(st.st_mtime),
                            "stats": stats,
                            "thumb": manual,
                            "manual": True,
                        }
                        cache[key] = cached
                        items.append(decorate(cached, meta, sets_map))
                        continue

                    cover = find_cover_image(full)
                    if cover:
                        tname = _thumb_name(full, st.st_size, st.st_mtime).replace(".png", ".jpg")
                        with open(os.path.join(THUMB_DIR, tname), "wb") as tf:
                            tf.write(cover)
                        thumb = f"thumbs/{tname}"
                    elif preview:
                        tname = _thumb_name(full, st.st_size, st.st_mtime)
                        with open(os.path.join(THUMB_DIR, tname), "wb") as tf:
                            tf.write(preview)
                        thumb = f"thumbs/{tname}"

                    cached = {
                        "path": full,
                        "name": os.path.splitext(fn)[0],
                        "size": st.st_size,
                        "mtime": int(st.st_mtime),
                        "stats": stats,
                        "thumb": thumb,
                    }
                    cache[key] = cached

                items.append(decorate(cached, meta, sets_map))

    cache["_v"] = CACHE_VERSION

    # 清理没用到的缩略图
    try:
        used = set()
        for v in cache.values():
            if isinstance(v, dict):
                t = v.get("thumb")
                if t:
                    used.add(os.path.basename(t))
        for rel in load_covers().values():
            used.add(os.path.basename(rel))
        cleanup_thumbs(used)
    except Exception:
        pass

    # 清理已删除的缓存
    for k in list(cache.keys()):
        if k != "_v" and k not in seen:
            cache.pop(k, None)

    try:
        with open(CACHE, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False)
    except Exception:
        pass

    items.sort(key=lambda x: x.get("mtime", 0), reverse=True)
    return items
