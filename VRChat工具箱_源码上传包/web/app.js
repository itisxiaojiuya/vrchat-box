function esc(v) {
  return String(v == null ? "" : v)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

async function showChangelog(force) {
  const r = await window.pywebview.api.changelog();
  if (!r) return;
  if (!force && r.seen) return;

  $("clVersion").textContent = `v${r.version} · ${r.date}`;

  let html = (r.entries || []).map((e) => `
    <div class="cl-entry">
      <div class="cl-head">
        <span class="cl-ver">v${esc(e.version)}</span>
        <span class="cl-date">${esc(e.date)}</span>
        ${e.tag === "stable" ? '<span class="cl-badge">稳定版</span>' : ""}
      </div>
      ${e.summary ? `<div class="cl-summary">${esc(e.summary)}</div>` : ""}
      ${Object.entries(e.sections || {}).map(([label, items]) => `
        <div class="cl-sec"><span class="cl-sec-label">${esc(label)}</span>
        <ul class="cl-items">${items.map((i) => `<li>${esc(i)}</li>`).join("")}</ul></div>`).join("")}
    </div>`).join("");

  if (r.requirements && r.requirements.length) {
    html += `<div class="cl-entry cl-notes"><span class="cl-sec-label">系统要求</span>
      <ul class="cl-items">${r.requirements.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>`;
  }
  if (r.notes && r.notes.length) {
    html += `<div class="cl-entry cl-notes"><span class="cl-sec-label">注意事项</span>
      <ul class="cl-items">${r.notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul></div>`;
  }

  $("clBody").innerHTML = html;
  $("changelogModal").classList.remove("hidden");
}

async function closeChangelog() {
  $("changelogModal").classList.add("hidden");
  await window.pywebview.api.mark_changelog_seen();
}

async function pollUntil(fn, interval) {
  const gap = interval || 400;
  for (let i = 0; i < 1800; i++) {
    const r = await fn();
    if (r && !r.running) return r;
    await new Promise((res) => setTimeout(res, gap));
  }
  return { error: "超时" };
}
function bootLog(msg) {
  try { if (window.pywebview && window.pywebview.api) window.pywebview.api.debug_log('BOOT ' + msg); } catch (_) {}
}
bootLog('script loaded');

window.onerror = function (m, s, l, c, e) {
  try { if (window.pywebview && window.pywebview.api) window.pywebview.api.debug_log('JSERR ' + m + ' @' + s + ':' + l + ':' + c); } catch (_) {}
};

/* Avatar Forge · 前端逻辑 */

let projects = [];
let selected = null;
let libItems = [];
let libFilter = "全部";
let libSets = {};
let libSelected = null;
let boothItems = [];

const $ = (id) => document.getElementById(id);

function setStatus(t) { $("status").textContent = t; }

/* ---------- 页面切换 ---------- */
// 记住上次打开的页面
function rememberPage(name) {
  try { localStorage.setItem("af_page", name); } catch (_) {}
}
function lastPage() {
  try { return localStorage.getItem("af_page") || "home"; } catch (_) { return "home"; }
}

document.querySelectorAll(".tile").forEach((tile) => {
  tile.addEventListener("pointermove", (e) => {
    const r = tile.getBoundingClientRect();
    tile.style.setProperty("--mx", (e.clientX - r.left) + "px");
    tile.style.setProperty("--my", (e.clientY - r.top) + "px");
  });
  tile.onclick = () => {
    const go = tile.dataset.go;
    const nav = document.querySelector(`.nav-item[data-page="${go}"]`);
    if (nav) nav.click();
  };
});

document.querySelectorAll(".nav-item").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".nav-item").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".page").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    $("page-" + btn.dataset.page).classList.add("active");
    rememberPage(btn.dataset.page);
  });
});

/* ---------- 格式化 ---------- */
function fmtSize(n) {
  const u = ["B", "KB", "MB", "GB"];
  let i = 0;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return n.toFixed(1) + " " + u[i];
}

function fmtTime(ts) {
  if (!ts) return "-";
  const d = new Date(ts * 1000);
  const p = (x) => String(x).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

/* ---------- 项目 ---------- */
async function loadProjects(force) {
  setStatus("正在扫描工程…");
  await window.pywebview.api.projects_start(!!force);
  const r = await pollUntil(() => window.pywebview.api.projects_poll());
  projects = (r && r.items) || [];
  renderProjects();
  setStatus(r && r.error ? "扫描出错：" + r.error : `共 ${projects.length} 个工程`);
}

function renderProjects() {
  const box = $("projectList");
  box.innerHTML = "";
  if (!projects.length) {
    box.innerHTML = '<div class="empty">没找到工程（检查 D:\\成品模）</div>';
    return;
  }
  projects.forEach((p) => {
    const row = document.createElement("div");
    row.className = "row" + (selected === p.name ? " sel" : "");
    row.innerHTML = `
      <span class="name">${esc(p.name)}</span>
      <span class="dim">${fmtSize(p.size)}</span>
      <span class="dim">${fmtTime(p.modified)}</span>
      <span class="${p.library ? "tag-ok" : "tag-no"}">${p.library ? "有" : "无"}</span>
      <span class="dim">${p.unity}</span>
      <span class="dim">${p.mats}</span>`;
    row.onclick = () => { selected = p.name; renderProjects(); };
    row.ondblclick = () => launchUnity();
    box.appendChild(row);
  });
}

async function refreshPorts() {
  const box = $("ports");
  box.innerHTML = "";
  const res = await window.pywebview.api.check_bridge();
  Object.entries(res || {}).forEach(([port, on]) => {
    const el = document.createElement("div");
    el.className = "port" + (on ? " on" : "");
    el.innerHTML = `<span class="dot">${on ? "●" : "○"}</span>${port} ${on ? "监听中" : "未监听"}`;
    box.appendChild(el);
  });
}

async function launchUnity() {
  if (!selected) { setStatus("先选一个工程"); return; }
  setStatus(await window.pywebview.api.launch_unity(selected));
}

async function openProjectDir() {
  if (!selected) { setStatus("先选一个工程"); return; }
  window.pywebview.api.open_project(selected);
}

/* ---------- 自检 ---------- */
async function runCheck() {
  if (!selected) { $("checkOut").textContent = "先在「项目」页选一个工程。"; return; }
  $("checkOut").textContent = "检查中…";
  $("checkOut").textContent = await window.pywebview.api.run_check(selected);
  setStatus("自检完成");
}

/* ---------- 素材库 ---------- */
async function scanLibrary(force) {
  $("libGrid").innerHTML = '<div class="empty">扫描中…首次会慢一些（要逐个解包）</div>';
  setStatus("正在解析 .unitypackage…");
  await window.pywebview.api.scan_library_start(!!force);
  const r = await pollUntil(() => window.pywebview.api.scan_library_poll(), 500);
  if (r && r.error) {
    setStatus("扫描出错：" + r.error + "（保留上次结果）");
    return;
  }
  libItems = (r && r.items) || [];
  libSets = (await window.pywebview.api.list_sets()) || {};
  renderChips();
  renderLib();
  setStatus(`素材库共 ${libItems.length} 个`);
}

async function rescanItems() {
  await window.pywebview.api.scan_library_start(false);
  const r = await pollUntil(() => window.pywebview.api.scan_library_poll(), 500);
  libItems = (r && r.items) || [];
  libSets = (await window.pywebview.api.list_sets()) || {};
  renderChips();
  renderLib();
}

function fuzzyMatch(it, kw) {
  if (!kw) return true;
  const k = kw.toLowerCase();
  const name = (it.name || "").toLowerCase();
  if (name.includes(k)) return true;
  const py = (it.py_full || "").toLowerCase();
  const ini = (it.py_init || "").toLowerCase();
  if (py && (py.includes(k) || py.startsWith(k))) return true;
  if (ini && ini.startsWith(k)) return true;
  // 子序列模糊匹配：k 的字符按顺序出现在 name/py 里
  const seq = (hay) => {
    let i = 0;
    for (const ch of hay) { if (ch === k[i]) i++; if (i >= k.length) return true; }
    return false;
  };
  if (k.length >= 2 && (seq(name) || (py && seq(py)))) return true;
  return false;
}

function renderChips() {
  const cats = ["全部", "收藏", "素体", "服装", "妆容", "道具", "着色球", "未分类"];
  const box = $("libChips");
  box.innerHTML = "";
  cats.forEach((c) => {
    const n = c === "全部"
      ? libItems.length
      : c === "收藏"
        ? libItems.filter((i) => i.favorite).length
        : libItems.filter((i) => i.category === c).length;
    const el = document.createElement("div");
    el.className = "chip" + (libFilter === c ? " on" : "");
    el.innerHTML = `${c}<span class="n">${n}</span>`;
    el.onclick = () => { libFilter = c; renderChips(); renderLib(); };
    box.appendChild(el);
  });

  Object.keys(libSets).forEach((name) => {
    const el = document.createElement("div");
    const key = "set:" + name;
    el.className = "chip set-chip" + (libFilter === key ? " on" : "");
    el.innerHTML = `套装 · ${esc(name)}<span class="n">${libSets[name]}</span>`;
    el.onclick = () => { libFilter = key; renderChips(); renderLib(); };
    box.appendChild(el);
  });
}

function renderLib() {
  const kw = ($("libKw").value || "").trim().toLowerCase();
  const list = libItems.filter((i) => {
    if (libFilter === "收藏" && !i.favorite) return false;
    if (libFilter.indexOf("set:") === 0 && !(i.sets || []).includes(libFilter.slice(4))) return false;
    if (libFilter !== "全部" && libFilter !== "收藏" && i.category !== libFilter) return false;
    if (kw && !fuzzyMatch(i, kw)) return false;
    return true;
  });
  $("libCount").textContent = `${list.length} / ${libItems.length}`;

  const grid = $("libGrid");
  grid.innerHTML = "";
  if (!list.length) {
    grid.innerHTML = '<div class="empty">没有匹配的素材</div>';
    return;
  }

  list.forEach((it) => {
    const s = it.stats || {};
    const el = document.createElement("div");
    el.className = "asset" + (libSelected && libSelected.path === it.path ? " sel" : "");
    const thumb = it.thumb
      ? `<img src="${esc(it.thumb)}" alt="" loading="lazy">`
      : '<div class="ph">◈</div>';
    el.innerHTML = `
      <span class="fav ${it.favorite ? "on" : ""}">★</span>
      <div class="thumb">${thumb}</div>
      <div class="meta">
        <div class="name" title="${esc(it.name)}">${esc(it.name)}</div>
        <div class="sub">${esc(it.category)} · ${fmtSize(it.size)} · ${s.tex || 0} 贴图 · ${s.mat || 0} 材质</div>
      </div>`;

    el.querySelector(".fav").onclick = (ev) => {
      ev.stopPropagation();
      const next = !it.favorite;
      it.favorite = next;
      window.pywebview.api.toggle_favorite(it.path, next);
      renderChips();
      renderLib();
      setStatus(next ? "已收藏：" + it.name : "已取消收藏：" + it.name);
    };

    el.onclick = () => selectLib(it, el);
    el.ondblclick = () => window.pywebview.api.open_path(it.path);
    el.oncontextmenu = (ev) => { ev.preventDefault(); selectLib(it, el); changeCover(it, el); };
    grid.appendChild(el);
  });
}

function selectLib(it, el) {
  libSelected = it;
  document.querySelectorAll(".asset").forEach((a) => a.classList.remove("sel"));
  if (el) el.classList.add("sel");

  const s = it.stats || {};
  const box = $("libDetail");
  box.innerHTML = `
    <div class="prev">${it.thumb ? `<img src="${esc(it.thumb)}">` : '<span class="ph">◈</span>'}</div>
    <h3>${esc(it.name)}</h3>
    <div class="kv">
      <span class="k">文件体积</span><span class="v">${fmtSize(it.size)}</span>
      <span class="k">资源文件</span><span class="v">${s.files || 0} 个</span>
      <span class="k">材质</span><span class="v">${s.mat || 0}</span>
      <span class="k">贴图</span><span class="v">${s.tex || 0}</span>
      <span class="k">Prefab</span><span class="v">${s.prefab || 0}</span>
      <span class="k">模型</span><span class="v">${s.model || 0}</span>
      <span class="k">入库时间</span><span class="v">${fmtTime(it.mtime)}</span>
      <span class="k">所在目录</span><span class="v">${esc(it.path)}</span>
    </div>
    ${(s.sample && s.sample.length) ? `<details class="files"><summary>包内文件（${s.files} 个，显示前 ${s.sample.length}）</summary><div class="filelist">${s.sample.map((f) => `<div>${esc(f)}</div>`).join("")}</div></details>` : ""}
    <select class="cat-select" id="selCat">
      ${["素体", "服装", "妆容", "道具", "着色球", "未分类"].map((c) =>
        `<option value="${esc(c)}" ${it.category === c ? "selected" : ""}>分类：${esc(c)}</option>`).join("")}
    </select>
    <textarea class="note-input" id="noteInput" placeholder="备注：可粘贴 BOOTH 链接或任何说明…">${esc(it.note)}</textarea>
    <div class="set-tags">${(it.sets || []).map((s) =>
      `<span class="tag" data-set="${esc(s)}">${esc(s)} ✕</span>`).join("")}</div>
    <div class="set-row">
      <select class="cat-select" id="selSet">
        <option value="">加入套装…</option>
        ${Object.keys(libSets).map((s) => `<option value="${esc(s)}">${esc(s)}（${libSets[s]}）</option>`).join("")}
      </select>
    </div>
    <div class="set-new">
      <input id="newSetName" placeholder="新建套装名">
      <button class="btn" id="btnAddSet">加入</button>
    </div>
    <div class="set-row">
      <select class="cat-select" id="selProject">
        <option value="">导入到工程…（会用 Unity 打开）</option>
        ${(projects || []).map((p) => `<option value="${esc(p.name)}">${esc(p.name)}</option>`).join("")}
      </select>
    </div>
    <div style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap">
      <button class="btn" id="btnGrabBooth">从备注抓 BOOTH</button>
      <button class="btn primary" id="btnOpenBooth" ${it.booth ? "" : "disabled"}>打开 BOOTH</button>
    </div>
    <div style="margin-top:10px;display:flex;gap:8px;flex-wrap:wrap">
      <button class="btn" id="btnOpenAsset">打开所在目录</button>
      <button class="btn" id="btnChangeCover">更换封面</button>
      <button class="btn" id="btnResetCover">恢复默认</button>
    </div>`;
  $("btnOpenAsset").onclick = () => window.pywebview.api.open_path(it.path);
  $("btnChangeCover").onclick = () => changeCover(it, el);
  $("btnResetCover").onclick = () => resetCover(it);
  $("btnOpenBooth").onclick = () => window.pywebview.api.open_booth(it.path);
  $("btnGrabBooth").onclick = async () => {
    const link = await window.pywebview.api.extract_booth(it.path);
    if (!link) { setStatus("备注里没找到 booth 链接"); return; }
    it.booth = link;
    $("btnOpenBooth").disabled = false;
    setStatus("已抓到：" + link);
  };

  $("selProject").onchange = async (ev) => {
    const proj = ev.target.value;
    if (!proj) return;
    const msg = await window.pywebview.api.import_to_project(it.path, proj);
    setStatus(msg);
    ev.target.value = "";
  };

  $("selSet").onchange = async (ev) => {
    const name = ev.target.value;
    if (!name) return;
    await window.pywebview.api.add_to_set(it.path, name);
    await rescanItems();
    selectLib(libItems.find((i) => i.path === it.path) || it, null);
    setStatus(`已加入套装「${name}」`);
  };

  $("btnAddSet").onclick = async () => {
    const name = $("newSetName").value.trim();
    if (!name) { setStatus("先输入套装名"); return; }
    await window.pywebview.api.add_to_set(it.path, name);
    await rescanItems();
    selectLib(libItems.find((i) => i.path === it.path) || it, null);
    setStatus(`已创建并加入套装「${name}」`);
  };

  box.querySelectorAll(".tag").forEach((tag) => {
    tag.onclick = async () => {
      await window.pywebview.api.remove_from_set(it.path, tag.dataset.set);
      await rescanItems();
      selectLib(libItems.find((i) => i.path === it.path) || it, null);
      setStatus(`已移出套装「${tag.dataset.set}」`);
    };
  });
  const prevImg = box.querySelector(".prev img");
  if (prevImg) {
    prevImg.style.cursor = "zoom-in";
    prevImg.onclick = () => {
      $("lightboxImg").src = prevImg.src;
      $("lightbox").classList.remove("hidden");
    };
  }

  const noteBox = $("noteInput");
  let noteTimer = null;
  noteBox.oninput = () => {
    clearTimeout(noteTimer);
    noteTimer = setTimeout(() => {
      it.note = noteBox.value;
      window.pywebview.api.set_note(it.path, noteBox.value);
    }, 600);
  };
  $("selCat").onchange = async (ev) => {
    const cat = ev.target.value;
    it.category = cat;
    await window.pywebview.api.set_category(it.path, cat);
    renderChips();
    renderLib();
    setStatus(`已归类为「${cat}」：${it.name}`);
  };
  setStatus("右键卡片也能换封面");
}

async function changeCover(it, el) {
  const rel = await window.pywebview.api.choose_cover(it.path);
  if (!rel) { setStatus("已取消"); return; }
  if (rel.error) { setStatus("换封面失败：" + rel.error); return; }
  it.thumb = rel;
  it.manual = true;
  renderLib();
  const cards = document.querySelectorAll(".asset");
  selectLib(it, null);
  setStatus("封面已更新：" + it.name);
}

async function resetCover(it) {
  await window.pywebview.api.reset_cover(it.path);
  await scanLibrary(false);
  setStatus("已恢复默认封面：" + it.name);
}

/* ---------- Booth ---------- */
let __splashCfg = { enabled: true, title: "AVATAR FORGE", sub: "工具箱", min_ms: 1200 };
let __splashStart = 0;
let __splashVideo = null;

async function loadSplashConfig() {
  try {
    const s = await window.pywebview.api.get_ui_settings();
    if (s) __splashCfg = {
      enabled: !!s.splash_enabled,
      title: s.splash_title || "AVATAR FORGE",
      sub: s.splash_sub || "工具箱",
      min_ms: s.splash_ms || 0,
      theme: s.theme || "dark",
      fx: s.fx || "liquid",
      video: s.splash_video || "",
      video_exists: !!s.splash_video_exists,
    };
  } catch (_) {}
  applyTheme(__splashCfg.theme);
  applyFx(__splashCfg.fx);
  const t = document.querySelector(".splash-title");
  const sb = document.querySelector(".splash-sub");
  if (t) t.textContent = __splashCfg.title;
  if (sb) sb.textContent = __splashCfg.sub;
  if (__splashCfg.video_exists && __splashCfg.video) {
    const v = $("splashVideo");
    if (v) {
      v.src = __splashCfg.video + "?t=" + Date.now();
      v.style.display = "block";
      v.loop = false;
      $("splash").classList.add("has-video");
      v.play().catch(() => {});
      __splashVideo = v;
    }
  }

  __splashStart = Date.now();
  if (!__splashCfg.enabled) hideSplash();
}

function splashWait() {
  const left = Math.max(0, (__splashCfg.min_ms || 0) - (Date.now() - __splashStart));
  if (!__splashVideo) return new Promise((r) => setTimeout(r, left));

  return new Promise((resolve) => {
    let done = false;
    const fin = () => { if (!done) { done = true; resolve(); } };
    __splashVideo.addEventListener("ended", () => setTimeout(fin, 250), { once: true });
    __splashVideo.addEventListener("error", fin, { once: true });
    setTimeout(fin, Math.max(left, 11000));
  });
}

let __biliUrl = "";
let __biliUp = "";

async function doBiliParse() {
  const raw = $("biliInput").value.trim();
  if (!raw) { setStatus("先贴个链接"); return; }
  $("biliStatus").textContent = "解析中…";
  const r = await window.pywebview.api.bili_parse(raw);
  if (!r || r.error) {
    $("biliStatus").textContent = "解析失败：" + ((r && r.error) || "未知错误");
    $("biliResult").classList.add("hidden");
    return;
  }
  __biliUrl = r.url || "";
  __biliUp = r.owner_url || "";
  $("biliResult").classList.remove("hidden");

  // 分P 下拉
  const sel = $("biliPages");
  const pages = r.pages || [];
  if (pages.length > 1) {
    sel.innerHTML = pages.map((p) =>
      `<option value="${p.page}">P${p.page} · ${esc(p.part)}</option>`).join("");
    sel.classList.remove("hidden");
  } else {
    sel.innerHTML = "";
    sel.classList.add("hidden");
  }
  $("biliTitle").textContent = r.title || "(无标题)";
  $("biliOwner").textContent = r.owner || "-";
  $("biliDur").textContent = r.duration || "-";
  $("biliDesc").textContent = r.desc || "-";
  $("biliStat").textContent = Object.entries(r.extra || {}).map(([k, v]) => `${k} ${v}`).join(" · ") || "-";
  const img = $("biliCover");
  if (r.cover) { img.src = r.cover; img.style.display = ""; } else { img.style.display = "none"; }
  $("biliStatus").textContent = `解析成功（${r.type}）`;
}

async function checkUnity() {
  // 检测过就直接跳过，不再扫盘（升级版本后也一样）
  const st = await window.pywebview.api.unity_status();
  if (st && st.checked) {
    if (st.exists) setStatus("Unity 已就绪");
    return false;
  }
  const r = await window.pywebview.api.detect_unity();
  if (r && r.found) {
    setStatus("Unity " + (r.version || "") + " 已就绪");
    return false;
  }
  $("unityModal").classList.remove("hidden");
  return true;
}

async function openUpdate() {
  const c = await window.pywebview.api.get_update_config();
  $("upVersion").textContent = "当前版本 v" + (c.current || "?");
  $("upFeed").value = c.feed || "";
  $("upPage").value = c.page || "";

  // 还没接更新源，先禁用检查，提示联系作者
  const enabled = !!c.enabled;
  $("upConfig").style.display = enabled ? "" : "none";
  $("upActions").style.display = enabled ? "flex" : "none";
  $("upFeed").value = c.feed || "";
  $("upRepo").value = c.repo || "";
  $("upResult").innerHTML = enabled
    ? "点下面的「检查」看看有没有新版本"
    : '<span style="font-size:14px">更新功能暂未开放</span><br>'
      + '<span style="color:var(--muted)">需要新版本请联系作者本人</span>';
  $("updateModal").classList.remove("hidden");
}

async function doCheckUpdate() {
  $("upResult").textContent = "检查中…";
  const r = await window.pywebview.api.check_updates();
  if (r && r.error) { $("upResult").textContent = r.error; return; }
  if (r.kind === "none") {
    $("upResult").textContent = `已是最新版本（v${r.current}）`;
    return;
  }
  const label = r.kind === "major" ? "大版本更新" : "小版本更新";
  $("upResult").innerHTML = `发现${label}：v${esc(r.current)} → <b>v${esc(r.latest)}</b>`
    + (r.notes ? `<br><span style="color:var(--muted);white-space:pre-wrap">${esc(r.notes)}</span>` : "");
}

async function saveUpdateConfig() {
  const r = await window.pywebview.api.set_update_config($("upFeed").value, $("upPage").value, $("upRepo").value);
  setStatus(r && r.ok ? "更新源已保存" : "保存失败");
}

function applyTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme === "light" ? "light" : "dark");
}

function applyFx(fx) {
  const v = (fx === "none" || fx === "frost" || fx === "liquid") ? fx : "liquid";
  document.documentElement.setAttribute("data-fx", v);
}

async function openSettings() {
  const s = await window.pywebview.api.get_ui_settings();
  $("setSplashOn").checked = !!s.splash_enabled;
  $("setSplashTitle").value = s.splash_title || "";
  $("setSplashSub").value = s.splash_sub || "";
  $("setSplashMs").value = s.splash_ms || 0;
  $("setStatus").textContent = "";
  $("setUnityPath").value = s.unity_path || "未检测";
  $("setSponsor").value = s.sponsor_url || "";
  $("setTheme").value = s.theme || "dark";
  $("setFx").value = s.fx || "liquid";
  $("setVideoName").textContent = s.splash_video_exists ? ("当前： " + s.splash_video) : "没有设置启动视频";
  $("settingsModal").classList.remove("hidden");
}

async function saveSettings() {
  const payload = {
    splash_enabled: $("setSplashOn").checked,
    splash_title: $("setSplashTitle").value.trim(),
    splash_sub: $("setSplashSub").value.trim(),
    splash_ms: parseInt($("setSplashMs").value || "0", 10),
    fx: $("setFx").value,
    theme: $("setTheme").value,
    sponsor_url: $("setSponsor").value.trim(),
  };
  const r = await window.pywebview.api.set_ui_settings(payload);
  $("setStatus").textContent = r && r.ok ? "已保存，下次启动生效" : "保存失败";
}

let __hrTimer = null;

async function pollHr() {
  clearTimeout(__hrTimer);
  const s = await window.pywebview.api.hr_status();
  if (!s) return;
  $("hrBpm").textContent = s.bpm ? s.bpm : "--";
  $("hrBpm").style.color = s.connected ? "#3ddc84" : "#8b90a0";
  $("hrStatus").textContent = s.device ? `${s.device} · ${s.status}` : s.status;
  if (s.error) $("hrStatus").textContent = s.status + "（" + s.error + "）";
  if (s.connected || s.status === "扫描带心率服务的设备…" || s.status === "连接中…") {
    __hrTimer = setTimeout(pollHr, 1500);
  }
}

function renderDevices(items) {
  const box = $("devList");
  if (!items || !items.length) { box.innerHTML = '<div class="empty">没有设备</div>'; return; }
  box.innerHTML = "";
  items.forEach((d) => {
    const el = document.createElement("div");
    el.className = "item";
    const bat = (d.battery === null || d.battery === undefined) ? "-" : Math.round(d.battery) + "%";
    el.innerHTML = `<span>[${esc(d.class)}] ${esc(d.model)}</span>
      <span class="src">${esc(d.serial)}</span>
      <span class="count" style="float:right">电量 ${bat}</span>`;
    box.appendChild(el);
  });
}

let __bridgeTimer = null;

async function refreshBridgeAddr() {
  const ip = await window.pywebview.api.local_ip();
  $("bridgeAddr").textContent = `手机填这个地址： http://${ip}:8765/hr?bpm=75`;
}

async function pollBridge() {
  clearTimeout(__bridgeTimer);
  const s = await window.pywebview.api.hr_bridge_status();
  if (!s) return;
  if (!s.running) { $("bridgeStatus").textContent = "未启动"; return; }
  $("bridgeBpm").textContent = s.bpm ? s.bpm : "--";
  $("bridgeBpm").style.color = s.bpm ? "#3ddc84" : "#8b90a0";
  if (s.ago >= 0 && s.ago < 15) {
    $("bridgeStatus").textContent = `${s.ago} 秒前收到${s.src ? "（" + s.src + "）" : ""}`;
  } else {
    $("bridgeStatus").textContent = "等待手机推送…";
  }
  __bridgeTimer = setTimeout(pollBridge, 2000);
}

async function refreshTrackers() {
  $("devList").innerHTML = '<div class="empty">读取中…</div>';
  const r = await window.pywebview.api.trackers_list();
  if (r && r.error) { $("devList").innerHTML = `<div class="empty">${esc(r.error)}</div>`; return; }
  renderDevices(r.items || []);
  setStatus(`设备：${(r.items || []).length} 个`);
}

async function refreshLighthouses() {
  $("lhList").innerHTML = '<div class="empty">读取中…</div>';
  const r = await window.pywebview.api.lighthouses();
  if (r && r.error) { $("lhList").innerHTML = `<div class="empty">${esc(r.error)}</div>`; return; }
  const items = r.items || [];
  if (!items.length) {
    $("lhList").innerHTML = `<div class="empty">没有配置过基站${r.hmd ? "（当前头显： " + esc(r.hmd) + "）" : ""}</div>`;
    return;
  }
  $("lhList").innerHTML = "";
  items.forEach((x) => {
    const el = document.createElement("div");
    el.className = "item";
    el.innerHTML = `<span>${esc(x.serial)}</span><span class="src">信道 ${esc(x.channel)}</span>
      <span class="count" style="float:right">${esc(x.mode)}</span>`;
    $("lhList").appendChild(el);
  });
}

async function renderFavs() {
  const items = (await window.pywebview.api.vrc_fav_list()) || [];
  const box = $("favList");
  if (!items.length) { box.innerHTML = '<div class="empty">还没有收藏</div>'; return; }
  box.innerHTML = "";
  items.forEach((it) => {
    const el = document.createElement("div");
    el.className = "item";
    el.innerHTML = `<span>[${esc(it.type)}] ${esc(it.id)}</span>
      <span class="src">${esc(it.source || "未知")}</span>
      <span class="path" style="float:right;color:var(--bad);cursor:pointer">删除</span>`;
    el.onclick = () => window.pywebview.api.open_url(it.url);
    el.querySelector(".path").onclick = async (ev) => {
      ev.stopPropagation();
      await window.pywebview.api.vrc_fav_remove(it.id);
      renderFavs();
      setStatus("已删除");
    };
    box.appendChild(el);
  });
}

async function refreshRotStatus() {
  const st = await window.pywebview.api.rotator_status();
  $("rotStatus").textContent = st.running ? `运行中 ${st.index}/${st.count}` : "未运行";
}

async function initOscPanel() {
  const vars = await window.pywebview.api.osc_vars();
  const box = $("varChips");
  box.innerHTML = "";
  Object.keys(vars).forEach((k) => {
    const el = document.createElement("div");
    el.className = "chip";
    el.textContent = "{" + k + "}";
    el.onclick = () => {
      const ta = $("rotTpl");
      ta.value += "{" + k + "}";
    };
    box.appendChild(el);
  });
  refreshRotStatus();
  renderFavs();
}

async function loadAxisFavorites() {
  const r = await window.pywebview.api.vrc_fav_import_axis();
  if (r && r.error) { setStatus("导入失败：" + r.error); return; }
  renderFavs();
  setStatus(`从 Axis 导入了 ${r.added} 条（共 ${r.total} 条），之后可以卸载 Axis 了`);
}

async function useModelName() {
  if (!selected) { setStatus("先选一个工程"); return; }
  $("boothKw").value = await window.pywebview.api.booth_keyword(selected);
}

async function searchBooth() {
  const kw = $("boothKw").value.trim();
  if (!kw) return;
  $("boothList").innerHTML = '<div class="empty">搜索中…</div>';
  setStatus(`正在搜索 Booth：${kw}`);
  const res = await window.pywebview.api.booth_search(kw);
  if (res && res.error) {
    $("boothList").innerHTML = `<div class="empty">搜索失败：${res.error}</div>`;
    setStatus("Booth 搜索失败");
    return;
  }
  boothItems = res || [];
  renderBooth();
  setStatus(`Booth：${boothItems.length} 条结果`);
}

function renderBooth() {
  const box = $("boothList");
  box.innerHTML = "";
  if (!boothItems.length) {
    box.innerHTML = '<div class="empty">没有结果</div>';
    return;
  }
  boothItems.forEach((it, i) => {
    const el = document.createElement("div");
    el.className = "item";
    el.innerHTML = `${esc(it.title)}<span class="path">${esc(it.link)}</span>`;
    el.onclick = () => window.pywebview.api.open_url(it.link);
    box.appendChild(el);
  });

  Object.keys(libSets).forEach((name) => {
    const el = document.createElement("div");
    const key = "set:" + name;
    el.className = "chip set-chip" + (libFilter === key ? " on" : "");
    el.innerHTML = `套装 · ${esc(name)}<span class="n">${libSets[name]}</span>`;
    el.onclick = () => { libFilter = key; renderChips(); renderLib(); };
    box.appendChild(el);
  });
}

/* ---------- 启动动画 ---------- */
function splashLog(t) {
  const el = $("splashLog");
  if (el) el.textContent = t;
}

function hideSplash() {
  const s = $("splash");
  if (!s) return;
  s.classList.add("hide");
  setTimeout(() => s.remove(), 900);
}

/* ---------- 绑定 ---------- */
const __lb = document.getElementById("lightbox");
if (__lb) {
  __lb.onclick = () => {
    __lb.classList.add("hidden");
    const __img = document.getElementById("lightboxImg");
    if (__img) __img.src = "";
  };
}

document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "f") {
    e.preventDefault();
    const box = $("libKw");
    if (box) { box.focus(); box.select(); }
  }
  if (e.key === "Escape") {
    const lb = $("lightbox");
    if (lb && !lb.classList.contains("hidden")) { lb.click(); return; }
    const kw = $("libKw");
    if (kw && kw.value) { kw.value = ""; renderLib(); }
  }
});

async function boot() {
  try {
  bootLog("boot start");
  $("btnSponsor").onclick = async () => {
    const r = await window.pywebview.api.open_sponsor();
    setStatus(r && r.error ? r.error : "已打开赞助页，谢谢支持");
  };
  $("btnTheme").onclick = async () => {
    const cur = document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark";
    const next = cur === "light" ? "dark" : "light";
    applyTheme(next);
    const fxVal = document.documentElement.getAttribute("data-fx") || "liquid";
    await window.pywebview.api.set_ui_settings({ theme: next, fx: fxVal });
    setStatus(next === "light" ? "已切到日间模式" : "已切到夜间模式");
  };
  $("btnSettings").onclick = openSettings;
  $("btnCloseSet").onclick = () => $("settingsModal").classList.add("hidden");
  $("btnSaveSet").onclick = saveSettings;
  $("btnPickVideo").onclick = async () => {
    const r = await window.pywebview.api.choose_splash_video();
    if (r && r.error) { $("setStatus").textContent = r.error; return; }
    $("setVideoName").textContent = `已选：${r.file}（${r.duration} 秒）`;
    $("setStatus").textContent = "视频已保存，下次启动生效";
  };
  $("btnClearVideo").onclick = async () => {
    await window.pywebview.api.clear_splash_video();
    $("setVideoName").textContent = "已清除启动视频";
    $("setStatus").textContent = "已清除";
  };
  $("btnChangelog").onclick = () => showChangelog(true);
  $("btnUnitySkip").onclick = async () => {
    await window.pywebview.api.skip_unity_check();
    $("unityModal").classList.add("hidden");
  };
  $("btnUnityDownload").onclick = async () => {
    await window.pywebview.api.open_unity_download();
    await window.pywebview.api.skip_unity_check();
    $("unityModal").classList.add("hidden");
    setStatus("已打开 Unity 官网，下载 2022.3.22f1 即可");
  };
  $("btnUnityPick").onclick = async () => {
    const r = await window.pywebview.api.choose_unity_path();
    if (r && r.error) { setStatus("选择失败：" + r.error); return; }
    $("unityModal").classList.add("hidden");
    setStatus("已设置 Unity：" + (r.version || r.path));
  };
  $("btnUnityRepick").onclick = async () => {
    const r = await window.pywebview.api.choose_unity_path();
    if (r && r.error) { setStatus("选择失败：" + r.error); return; }
    $("setUnityPath").value = r.path;
    setStatus("已设置 Unity：" + (r.version || r.path));
  };
  $("btnBiliParse").onclick = doBiliParse;
  $("btnBiliCopy").onclick = async () => {
    const ok = await window.pywebview.api.copy_text($("biliTitle").textContent);
    setStatus(ok ? "标题已复制" : "复制失败");
  };
  $("btnBiliCopyLink").onclick = async () => {
    const ok = await window.pywebview.api.copy_text(__biliUrl || "");
    setStatus(ok ? "链接已复制" : "复制失败");
  };
  $("btnBiliOpen").onclick = () => window.pywebview.api.open_url(__biliUrl || "https://www.bilibili.com");
  $("btnBiliUp").onclick = () => {
    if (__biliUp) window.pywebview.api.open_url(__biliUp);
    else setStatus("这个没有 UP 主信息");
  };
  $("biliPages").onchange = (ev) => {
    const p = ev.target.value;
    const base = (__biliUrl || "").split("?")[0];
    if (p && base) window.pywebview.api.open_url(base + "?p=" + p);
  };
  $("btnUpdate").onclick = openUpdate;
  $("btnCloseUp").onclick = () => $("updateModal").classList.add("hidden");
  $("btnCheckUp").onclick = doCheckUpdate;
  $("btnSaveUp").onclick = saveUpdateConfig;
  $("btnGoAsset").onclick = async () => {
    const ok = await window.pywebview.api.open_asset_page();
    setStatus(ok ? "已打开下载页" : "打开失败");
  };
  $("btnCloseCl").onclick = closeChangelog;
  $("btnClOk").onclick = closeChangelog;
  $("btnRefresh").onclick = () => loadProjects(true);
  $("btnOverlay").onclick = async () => {
    setStatus(await window.pywebview.api.launch_overlay());
  };
  $("btnLaunch").onclick = launchUnity;
  $("btnOpenDir").onclick = openProjectDir;
  $("btnCheck").onclick = runCheck;
  // ---------- VRChat OSC ----------
  $("btnOscSend").onclick = async () => {
    const t = $("oscMsg").value.trim();
    if (!t) { setStatus("先写点内容"); return; }
    const lang = $("oscTrans").value;
    if (!lang) {
      const ok = await window.pywebview.api.osc_send(t);
      setStatus(ok ? "已发送到聊天框" : "发送失败（VRChat 开着吗？）");
      return;
    }
    setStatus("翻译中…");
    const r = await window.pywebview.api.osc_send_translated(t, lang);
    if (r && r.error) { setStatus("翻译失败：" + r.error); return; }
    setStatus(`已发送：${r.translated}${r.sent ? "" : "（VRChat 没开着？）"}`);
  };

  $("btnOscTyping").onclick = async () => {
    await window.pywebview.api.osc_typing(true);
    setStatus("已发打字状态，5 秒后自动关");
    setTimeout(() => window.pywebview.api.osc_typing(false), 5000);
  };

  $("btnRotStart").onclick = async () => {
    const tpl = $("rotTpl").value;
    const iv = parseInt($("rotInterval").value || "15", 10);
    const ok = await window.pywebview.api.rotator_start(tpl, iv);
    setStatus(ok ? `轮播已开始（每 ${iv} 秒）` : "模板是空的");
    refreshRotStatus();
  };

  $("btnRotStop").onclick = async () => {
    await window.pywebview.api.rotator_stop();
    setStatus("轮播已停止");
    refreshRotStatus();
  };

  // ---------- 设备 ----------
  $("btnHrStart").onclick = async () => {
    $("hrStatus").textContent = "搜索中…";
    await window.pywebview.api.hr_start("");
    pollHr();
  };
  $("btnHrStop").onclick = async () => {
    await window.pywebview.api.hr_stop();
    $("hrBpm").textContent = "--";
    $("hrStatus").textContent = "已停止";
  };
  $("btnBridgeStart").onclick = async () => {
    const r = await window.pywebview.api.hr_bridge_start();
    if (!r || !r.ok) { setStatus("启动失败：" + ((r && r.status && r.status.error) || "端口可能被占用")); return; }
    await refreshBridgeAddr();
    setStatus("手机心率接收已启动（端口 8765）");
    pollBridge();
  };
  $("btnBridgeStop").onclick = async () => {
    await window.pywebview.api.hr_bridge_stop();
    $("bridgeBpm").textContent = "--";
    $("bridgeStatus").textContent = "已停止";
    setStatus("已停止接收");
  };
  $("btnDevRefresh").onclick = refreshTrackers;
  $("btnLhRefresh").onclick = refreshLighthouses;
  $("btnLhConsole").onclick = async () => {
    const r = await window.pywebview.api.open_lighthouse_console();
    setStatus(r && r.error ? "打开失败：" + r.error : "已打开 SteamVR 灯塔控制台");
  };

  $("btnFavAdd").onclick = async () => {
    const raw = $("favInput").value.trim();
    if (!raw) { setStatus("先粘贴链接或 ID"); return; }
    const r = await window.pywebview.api.vrc_fav_add(raw);
    if (r && r.error) { setStatus("添加失败：" + r.error); return; }
    $("favInput").value = "";
    renderFavs();
    setStatus(`已收藏${r.item.type}（共 ${r.count} 条）`);
  };

  $("btnFavImportVrcx").onclick = async () => {
    const r = await window.pywebview.api.vrc_fav_import_vrcx();
    if (r && r.error) { setStatus("导入失败：" + r.error); return; }
    renderFavs();
    setStatus(`从 VRCX 导入了 ${r.added} 条（共 ${r.total} 条）`);
  };

  $("btnFavImport").onclick = async () => {
    const r = await window.pywebview.api.vrc_fav_import_axis();
    if (r && r.error) { setStatus("导入失败：" + r.error); return; }
    renderFavs();
    setStatus(`从 Axis 导入了 ${r.added} 条（共 ${r.total} 条），之后可以卸载 Axis 了`);
  };

  $("btnShutdown").onclick = async () => {
    const m = parseFloat($("shutdownMin").value || "30");
    setStatus(await window.pywebview.api.shutdown_start(m));
  };

  $("btnShutdownCancel").onclick = async () => {
    setStatus(await window.pywebview.api.shutdown_cancel());
  };

  $("btnVrLog").onclick = async () => {
    $("vrLogList").innerHTML = '<div class="empty">读取中…</div>';
    const r = await window.pywebview.api.vrchat_log_tail(60);
    if (r && r.error) { $("vrLogList").innerHTML = `<div class="empty">${esc(r.error)}</div>`; return; }
    const items = r.items || [];
    if (!items.length) { $("vrLogList").innerHTML = '<div class="empty">最近没有进出记录</div>'; return; }
    $("vrLogList").innerHTML = items.slice().reverse().map((x) => `<div class="item">${esc(x)}</div>`).join("");
    setStatus(`日志：${items.length} 条（${r.file}）`);
  };

  $("btnExport").onclick = async () => {
    const p = await window.pywebview.api.export_csv(libItems);
    if (!p) { setStatus("已取消导出"); return; }
    if (p.error) { setStatus("导出失败：" + p.error); return; }
    setStatus("已导出：" + p);
  };
  $("btnScanLib").onclick = () => scanLibrary(false);
  $("btnScanForce").onclick = () => scanLibrary(true);
  $("libKw").addEventListener("input", renderLib);
  $("btnBoothSearch").onclick = searchBooth;
  $("btnAxisFav").onclick = loadAxisFavorites;
  $("btnUseModel").onclick = useModelName;
  $("boothKw").addEventListener("keydown", (e) => { if (e.key === "Enter") searchBooth(); });

  splashLog("初始化内核…");
  await loadSplashConfig();
  await new Promise((r) => setTimeout(r, 300));
  bootLog("bindings ok");
  splashLog("扫描工程目录…");
  const __p = loadProjects();
  await Promise.race([__p, new Promise((r) => setTimeout(r, 6000))]); /* TIMEOUT_GUARD */
  bootLog("projects done");
  splashLog("检测桥接端口…");
  await refreshPorts();
  splashLog("就绪");
  initOscPanel();
  const __unityShown = await checkUnity();
  if (!__unityShown) setTimeout(() => showChangelog(false), 900);
  await splashWait();
  setTimeout(hideSplash, 350);
  } catch (err) {
    bootLog("boot error: " + err.message);
    setStatus("启动出错：" + err.message);
    hideSplash();
  }

  // 恢复上次打开的页面
  // 启动固定停在首页（首页就是启动器）


  // AF_TAB=assets 时自动打开素材库
  const __tab = new URLSearchParams(location.search).get("tab");
  if (__tab) {
    const btn = document.querySelector(`[data-page="${__tab}"]`);
    if (btn) {
      setTimeout(() => {
        btn.click();
        if (__tab === "assets") {
          scanLibrary(false).then(() => {
            const n = parseInt(new URLSearchParams(location.search).get("sel") || "-1", 10);
            if (n >= 0) {
              const card = document.querySelectorAll(".asset")[n];
              if (card) card.click();
            }
          });
        }
      }, 400);
    }
  }
}

bootLog("bridge check: " + (window.pywebview ? "ready" : "missing"));
if (window.pywebview) {
  boot();
} else {
  window.addEventListener("pywebviewready", function () { bootLog("pywebviewready"); boot(); });
}


/* watchdog：无论 boot 是否卡住，9 秒后一定关掉启动动画 */
setTimeout(function () {
  try {
    const sp = document.getElementById("splash");
    if (sp && !sp.classList.contains("hide")) {
      sp.classList.add("hide");
      setTimeout(() => sp.remove(), 800);
    }
  } catch (_) {}
}, 9000);
