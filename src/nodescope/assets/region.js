"use strict";
const $ = (id) => document.getElementById(id);
const cfg = JSON.parse($("model").textContent),
  offline = !!cfg.snapshot;
const statuses = {
  Yes: "可用",
  No: "受限",
  Banned: "拒绝",
  Blocked: "阻止",
  Restricted: "限制",
  Timeout: "超时",
  NetworkError: "网络错误",
  NoIPv6Support: "未确认 IPv6",
  NoIPv4Support: "未确认 IPv4",
  Error: "异常",
  Unknown: "未知",
  RateLimited: "限流",
  Failed: "失败",
  Unsupported: "不支持",
  NotSupported: "不支持",
  Partial: "部分可用",
};
const phases = {
  idle: "就绪",
  preparing: "准备组件",
  running: "检测中",
  waiting: "等待轮询",
  saving: "正在保存",
  stopping: "正在停止",
  done: "已完成",
  stopped: "已停止",
  error: "需检查",
};
const states = { ready: "未测", queued: "排队中", busy: "检测中", stopped: "已停止", done: "已测" };
const busy = () => ["preparing", "running", "waiting", "saving", "stopping"].includes(data.phase);
const four = ["Gemini", "OpenAI", "Netflix", "NetflixCDN"];
const quick = [
  ...four,
  "Apple",
  "Bing",
  "OneTrust",
  "TikTok",
  "Youtube",
  "YoutubeCDN",
  "Steam",
  "GooglePlayStore",
];
const priority = [
  "Gemini",
  "ChatGPT",
  "Netflix",
  "Netflix CDN",
  "YouTube Region",
  "BingSearch",
  "TikTok",
  "Apple",
  "OneTrust",
  "Google Play Store",
  "Steam Store",
  "Disney+",
  "YouTube CDN",
  "GoogleSearch",
];
let data = { version: -1, rows: [], options: {}, local: {}, phase: "idle" },
  tab = "matrix",
  chosen = new Set(),
  visible = [],
  lastNames = "",
  inFlight = false,
  opened = null,
  timer,
  refreshing = false;
function browserApi() {
  const sessionKey = "nodescope:" + location.port;
  const token = location.hash.slice(1) || sessionStorage.getItem(sessionKey) || "";
  history.replaceState(null, "", location.pathname);
  if (token) sessionStorage.setItem(sessionKey, token);
  async function post(name, args) {
    const r = await fetch("/api/" + name, {
      method: "POST",
      cache: "no-store",
      credentials: "omit",
      redirect: "error",
      headers: { "Content-Type": "application/json", "X-NodeScope-Token": token },
      body: JSON.stringify(args),
    });
    if (!r.ok) throw new Error("本机连接已失效");
    if (name !== "export") return r.json();
    if (r.status === 204) return "尚无本次检测数据。";
    const link = document.createElement("a");
    link.href = URL.createObjectURL(await r.blob());
    link.download = "NodeScope-" + Date.now() + "." + args[0];
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    return "已开始下载报告";
  }
  const client = {};
  for (const key of [
    "start",
    "stop",
    "state",
    "refresh",
    "reports",
    "export",
    "install_selected",
    "quit",
  ]) {
    client[key] = (...args) => post(key, args);
  }
  $("endSession").hidden = false;
  $("endSession").onclick = async () => {
    if (busy() && !confirm("退出将停止本轮检测和后续轮询，继续吗？")) return;
    try {
      await client.quit();
    } finally {
      sessionStorage.removeItem(sessionKey);
      location.replace("about:blank");
    }
  };
  return client;
}
const localClient = cfg.browser && !offline ? browserApi() : null;
const api = () => localClient || window.pywebview.api;
const label = (s) => cfg.labels[s] || s;
const esc = (x) =>
  String(x ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
const uniq = (x) => [...new Set(x.filter(Boolean))];
const checks = (id) => Array.from($(id).querySelectorAll("input:checked"), (el) => el.value);
const level = (x) =>
  x?.status === "Yes"
    ? "ok"
    : ["No", "Banned", "Restricted", "Blocked"].includes(x?.status)
      ? "bad"
      : "other";
const displayRegion = (s) => (/^[a-z]{2,3}$/i.test(s || "") ? s.toUpperCase() : s);
const fam = (f) => `<span class="fam ${f === "6" ? "six" : ""}">v${f}</span>`;
const riskState = { observed: "已返回", unverified: "出口待核对", unavailable: "未取得" };
function toast(msg) {
  if (!msg) return;
  clearTimeout(timer);
  $("toast").textContent = msg;
  $("toast").hidden = false;
  timer = setTimeout(() => ($("toast").hidden = true), 5200);
}
const moduleHelp = {
  securityCheck: "查看本机出口 IP 的风险和黑名单记录",
  speedtest: "测上传和下载速度，会消耗较多流量",
  basics: "查看系统、处理器和 IP 信息",
  portchecker: "检查能否连接常见邮件服务器",
  backtrace: "查看通往电信、联通、移动的线路",
  nt3: "查看到指定城市经过的路由和延迟",
};
let pane = "nodes",
  settingsBackup,
  savedWeb = {};
const webList = () => $("mode").value === "custom" ? "sites" : "groups";
function setWeb(enabled) {
  const list = webList(), current = checks(list);
  if (!enabled && current.length) savedWeb[list] = current;
  const targets = enabled ? (savedWeb[list] || (list === "sites" ? cfg.defaults : ["0"])) : [];
  $(list).querySelectorAll("input").forEach((input) => (input.checked = targets.includes(input.value)));
}
function filterSites() {
  const search = $("siteSearch").value.trim().toLowerCase();
  let hits = 0;
  $("sites").querySelectorAll("label").forEach((item) => {
    item.hidden = !item.textContent.toLowerCase().includes(search);
    if (!item.hidden) hits++;
  });
  $("noSites").hidden = !!hits;
}
function showPane(name) {
  pane = name;
  document.querySelectorAll("[data-pane]").forEach((btn) => {
    const active = btn.dataset.pane === name;
    btn.setAttribute("aria-pressed", String(active));
    $(btn.getAttribute("aria-controls")).hidden = !active;
  });
  document.querySelector(".settingsBody").scrollTop = 0;
  $("onlyLocal").hidden = name !== "local";
  pick();
}
function openSettings(name = "nodes") {
  if (busy() || offline || $("settings").open) return;
  settingsBackup = {
    web: { ...savedWeb },
    fields: Array.from($("settings").querySelectorAll('input[type="checkbox"],select'), (el) => {
      const key = el.type === "checkbox" ? "checked" : "value";
      return [el, key, el[key]];
    }),
  };
  $("settings").returnValue = "";
  $("siteSearch").value = "";
  filterSites();
  showPane(name);
  $("settings").showModal();
  document.querySelector('[data-pane="' + name + '"]').focus({ preventScroll: true });
}
function initSettings() {
  $("securitySettings").hidden = $("securityTab").hidden = $("quickSecurityLabel").hidden = !cfg.hasSecurity;
  $("install").hidden = !!cfg.offlineTools;
  $("quickSecurity").onchange = () => {
    $("nodeSecurity").checked = $("quickSecurity").checked;
    pick();
    if ($("quickSecurity").checked) toast("将向第三方查询节点出口 IP 的风险记录。");
    draw();
  };
  $("quickWeb").onchange = () => {
    setWeb($("quickWeb").checked);
    pick();
    draw();
  };
  $("webEnabled").onchange = () => setWeb($("webEnabled").checked);
  $("securityOnly").onclick = () => {
    setWeb(false);
    document.querySelectorAll("#modules input,#tracert,#pathping").forEach((x) => (x.checked = false));
    $("nodeSecurity").checked = true;
    pick();
  };
  $("configure").onclick = () => openSettings();
  $("chooseSites").onclick = () => showPane("web");
  document.querySelectorAll("[data-pane]").forEach((btn) => (btn.onclick = () => showPane(btn.dataset.pane)));
  $("siteSearch").oninput = filterSites;
  $("siteSearch").onkeydown = (e) => {
    if (e.key === "Enter") e.preventDefault();
  };
  $("settings").onchange = pick;
  // WebView2 can defer the native close event while the window is hidden.
  // Commit or restore immediately so a subsequent scan always sees the right choices.
  function finish(action) {
    if (!settingsBackup) return;
    if (action === "cancel") {
      for (const [el, key, value] of settingsBackup.fields) el[key] = value;
      savedWeb = settingsBackup.web;
    }
    settingsBackup = null;
    if ($("settings").open) $("settings").close(action);
    pick();
    draw();
    if (action === "local") run("local");
  }
  $("cancelSettings").onclick = $("dismissSettings").onclick = () => finish("cancel");
  $("settings").oncancel = (e) => {
    e.preventDefault();
    finish("cancel");
  };
  $("settings").querySelector("form").onsubmit = (e) => {
    e.preventDefault();
    if (!$("applySettings").disabled) finish("apply");
  };
  $("settings").onclose = () => {
    if (!$("settings").open) finish("cancel");
  };
  $("onlyLocal").onclick = () => finish("local");
}
function init() {
  document.body.classList.toggle("off", offline);
  for (let i = 1; i <= cfg.maxWorkers; i++) $("workers").add(new Option(i + " 个节点", String(i)));
  $("workers").value = String(cfg.defaultWorkers);
  $("workers").onchange = () => {
    if (+$("workers").value > 4) toast("较高并发可能触发限流。若超时增多，可调回 2–4 个节点。");
  };
  $("sites").innerHTML = cfg.globe
    .map(
      (k) =>
        `<label><input type="checkbox" value="${k}" ${cfg.defaults.includes(k) ? "checked" : ""}>${esc(label(k))}</label>`,
    )
    .join("");
  $("groups").innerHTML = Object.entries(cfg.groups)
    .map(
      ([k, v]) =>
        `<label><input type="checkbox" value="${k}" ${k === "0" ? "checked" : ""}>${esc(v)}</label>`,
    )
    .join("");
  $("modules").innerHTML = Object.entries(cfg.modules)
    .map(([k, v]) => `<label><input type="checkbox" value="${k}"><span><b>${esc(v)}</b><small>${esc(moduleHelp[k])}</small></span></label>`)
    .join("");
  initSettings();
  document.querySelectorAll("[data-tab]").forEach(
    (b) =>
      (b.onclick = () => {
        tab = b.dataset.tab;
        draw();
      }),
  );
  document.querySelectorAll("[data-preset]").forEach(
    (b) =>
      (b.onclick = () => {
        const a = { four, quick, all: cfg.globe, none: [] }[b.dataset.preset];
        $("siteSearch").value = "";
        filterSites();
        document.querySelectorAll("#sites input").forEach((c) => (c.checked = a.includes(c.value)));
        pick();
      }),
  );

  $("install").onclick = async () => {
    const opts = getOpts();
    if (cfg.offlineTools) return;
    const names = [...(opts.sites.length || opts.groups.length ? ["UnlockTests"] : []), ...opts.modules];
    if (!names.length) return toast("当前项目无需手动安装，直接开始检测即可。");
    if (
      !confirm(
        "从 GitHub 下载缺失的组件并校验 SHA-256？\n" + names.join("、") + "\n已有的文件不会被覆盖。",
      )
    )
      return;
    const btn = $("install");
    btn.disabled = true;
    btn.textContent = "正在校验…";
    try {
      const msg = await api().install_selected(names);
      alert(msg);
    } catch {
      alert("组件安装失败，请检查目录权限和网络。");
    } finally {
      btn.disabled = false;
      btn.textContent = "安装所选组件";
    }
  };

  $("detail").onclose = () => {
    opened = null;
  };
  $("live").onclick = () => run("live");
  $("start").onclick = () => run("all");
  $("subset").onclick = () => run("selected");
  $("stop").onclick = async () => {
    await api().stop();
    await poll();
  };
  $("folder").onclick = async () => toast(await api().reports());
  $("reload").onclick = load;
  $("export").onclick = () => $("download").showModal();
  for (const f of ["HTML", "CSV", "TXT", "JSON"]) {
    const b = document.createElement("button");
    b.textContent = f;
    b.onclick = async () => {
      toast(await api().export(f.toLowerCase()));
    };
    $("formats").append(b);
  }
  for (const field of ["search", "status", "family", "site"]) $(field).oninput = () => draw();
  $("body").onclick = (e) => {
    const tr = e.target.closest("tr[data-id]");
    if (!tr) return;
    let id = +tr.dataset.id;
    if (e.target.matches("input")) {
      if (e.target.checked) chosen.add(id);
      else chosen.delete(id);
      draw();
      return;
    }
    detail(id);
  };
  $("body").onkeydown = (e) => {
    if (e.key === "Enter" && e.target.matches("tr")) detail(+e.target.dataset.id);
  };
  pick();
  if (offline) {
    data = cfg.snapshot;
    if (data.options?.nodeSecurity && !data.options.sites?.length && !data.options.groups?.length)
      tab = "security";
    $("modeline").textContent = "离线报告  /  " + data.when;
    if (!data.rows.length) tab = "local";
    draw();
  } else if (localClient || window.pywebview?.api) connect();
  else window.addEventListener("pywebviewready", connect, { once: true });
}
function getOpts() {
  const mode = $("mode").value;
  return {
    families: [4, 6].filter((k) => $("v" + k).checked),
    echo: $("echo").checked,
    nodeSecurity: cfg.hasSecurity && $("nodeSecurity").checked,
    retry: $("retry").checked,
    sites: mode === "custom" ? checks("sites") : [],
    groups: mode === "groups" ? checks("groups").map(Number) : [],
    modules: checks("modules"),
    samples: +$("samples").value,
    workers: +$("workers").value,
    interval: +$("gap").value,
    recover: $("recover").checked,
    routes: ["tracert", "pathping"].filter((k) => $(k).checked),
    location: $("location").value,
    nearby: $("nearby").checked,
  };
}
function pick() {
  const checkingRisk = cfg.hasSecurity && $("nodeSecurity").checked;
  $("echo").disabled = checkingRisk;
  if (checkingRisk) $("echo").checked = true;
  $("echoHint").textContent = checkingRisk
    ? "检测纯净度时需要核对出口 IP，已自动开启。"
    : "显示节点的公网 IP 和响应时间。";
  const o = getOpts(), n = o.sites.length + o.groups.length;
  const grouped = $("mode").value === "groups";
  $("quickSecurity").checked = checkingRisk;
  $("quickWeb").checked = $("webEnabled").checked = !!n;
  $("riskHint").hidden = !checkingRisk;
  $("custom").hidden = grouped;
  $("bygroup").hidden = !grouped;
  $("webCount").textContent = grouped ? n + " 组" : String(n);
  $("siteCount").textContent = n ? "(" + $("webCount").textContent + ")" : "";
  $("localCount").textContent = String(o.modules.length);
  $("localCount").hidden = $("localHint").hidden = !o.modules.length;
  $("localHint").textContent = "另选了 " + o.modules.length + " 项本机检测，每轮只测一次。";
  $("localRisk").hidden = !o.modules.includes("securityCheck");
  if (!cfg.offlineTools)
    $("localRisk").textContent = "首次检测会从 GitHub 安装本机纯净度工具，并向第三方查询当前公网 IP。";
  $("install").hidden = cfg.offlineTools || !(n || o.modules.some((key) => key !== "securityCheck"));
  $("destOption").hidden = !o.modules.includes("nt3");
  $("nearbyOption").hidden = !o.modules.includes("speedtest");
  $("onlyLocal").disabled = !o.modules.length;
  $("samples").disabled = !o.echo;
  $("recover").disabled = !o.echo || o.samples !== 1;
  $("retry").disabled = !n || grouped;
  $("websiteSummary").textContent = !n ? "勾选网站或分组后，会自动开启网站检测。"
    : grouped ? "已选 " + n + " 组，将检测组内所有网站。"
    : "已选 " + n + " / " + cfg.globe.length + " 项。清空后会关闭网站检测。";
  const selected = [
    o.echo && "出口 IP",
    o.nodeSecurity && "IP 纯净度",
    n && (grouped ? n + " 组网站" : n + " 个网站"),
    o.routes.length && "节点线路",
    o.modules.length && "本机 " + o.modules.length + " 项",
  ].filter(Boolean);
  const summary = selected.join("  ·  ") || "请至少选择一项检测";
  if ($("picks") && !$("settings").open) $("picks").textContent = summary;
  $("choiceSummary").textContent = summary;
  $("choiceSummary").title = summary;
  $("applySettings").disabled = !selected.length;
}
async function run(scope) {
  if (inFlight || busy()) return;
  const o = getOpts();
  if (!o.families.length) return toast("请至少勾选 IPv4 或 IPv6");
  if (scope !== "local" && !o.echo && !o.sites.length && !o.groups.length && !o.routes.length && !o.modules.length)
    return openSettings();
  if (scope !== "local" && o.routes.length && (scope !== "selected" || chosen.size !== 1))
    return toast("检查沿途线路时，请只勾选一个节点，再点「检测所选」。");
  if (scope === "live" && o.nodeSecurity)
    return toast("检测 IP 纯净度请点「检测所选」或「检测全部」。");
  if (scope === "selected" && !chosen.size) return toast("请先勾选节点");
  if (scope === "local") {
    o.sites = [];
    o.groups = [];
    o.echo = false;
    o.routes = [];
    o.nodeSecurity = false;
    o.interval = 0;
  }
  if (
    o.modules.includes("speedtest") &&
    !confirm("将从本机运行上传与下载测速，可能消耗较多流量。继续吗？")
  )
    return;
  inFlight = true;
  try {
    const e = await api().start(scope, [...chosen], o);
    if (e) return toast(e);
    if (scope === "local" || (!o.sites.length && !o.groups.length && !o.echo && !o.routes.length))
      tab = "local";
    else if (o.nodeSecurity) tab = "security";
    else if (!o.sites.length && !o.groups.length) tab = "ips";
    else tab = "matrix";
    $("search").value = $("status").value = $("site").value = $("family").value = "";
    if (scope === "all" || scope === "live") chosen.clear();
    const state = await api().state(-1);
    if (state) {
      data = state;
      draw();
    }
  } catch (e) {
    toast("提交失败，请重新读取订阅。");
  } finally {
    inFlight = false;
  }
}
async function load() {
  if (refreshing) return;
  refreshing = true;
  try {
    const st = await api().refresh();
    if (data.version === -1) $("workers").value = String(st.suggestedWorkers || cfg.defaultWorkers);
    data = st;
    chosen.clear();
    draw();
  } catch (e) {
    toast("读取失败，请重新打开应用。");
  } finally {
    refreshing = false;
  }
}
async function poll() {
  if (refreshing || inFlight) return;
  refreshing = true;
  try {
    const st = await api().state(data.version);
    if (st && st.version > data.version) {
      data = st;
      draw();
      if (opened !== null) detail(opened);
    }
  } catch (e) {
    toast("更新状态失败，将自动重试。");
  } finally {
    refreshing = false;
  }
}
let latestVersion = -2,
  lastTick = 0;
const duration = (sec) => {
  const s = Math.max(0, Math.round(sec));
  return [Math.floor(s / 3600), Math.floor((s % 3600) / 60), s % 60]
    .slice(s >= 3600 ? 0 : 1)
    .map((x) => String(x).padStart(2, "0"))
    .join(":");
};
function updateClock() {
  const active = ["preparing", "running", "stopping"].includes(data.phase);
  if (data.version !== latestVersion) {
    latestVersion = data.version;
    lastTick = performance.now();
  }
  const elapsed = (data.elapsed || 0) + (active && !offline ? (performance.now() - lastTick) / 1000 : 0);
  const time = data.elapsed == null ? "" : " · " + duration(elapsed);
  const doing = data.rows.filter((n) => n.state === "busy").length;
  const online = active && doing ? " · " + doing + " 个并行" : "";
  $("phase").textContent =
    (offline ? "离线 · " : "") +
    (phases[data.phase] || "") +
    (data.round > 1 ? " · 第 " + data.round + " 轮" : "") +
    online +
    time;
  if (!offline && active && data.total && data.phase !== "preparing") {
    const queue = Math.max(0, data.total - data.count - doing),
      workers = data.options.workers || 1;
    const estimate =
      queue && data.count >= Math.min(workers * 2, 8) && !data.options.modules?.length
        ? "　·　预计剩余约 " + duration((elapsed * (data.total - data.count)) / data.count)
        : "";
    const awaiting = data.rows.filter((n) => n.state === "queued" && n.awaitingRecovery).length;
    $("msg").textContent =
      "已完成 " +
      data.count +
      " / " +
      data.total +
      "　·　" +
      doing +
      " 个检测中　·　" +
      queue +
      " 个排队" +
      (awaiting ? "（含 " + awaiting + " 个待补测）" : "") +
      estimate;
  }
}
async function connect() {
  await load();
  setInterval(poll, 1150);
  setInterval(() => {
    if (busy()) updateClock();
  }, 1000);
}
function cell(x, full = false) {
  if (!x) return '<span class="dim">—</span>';
  const z = level(x),
    s = statuses[x.status] || x.status || "待确认",
    v = displayRegion(x.region);
  const tip = [
    x.name,
    x.status,
    x.region,
    x.info,
    x.error,
    x.unlock_type,
    x.first_status ? "首次超时后重试" : "",
  ]
    .filter(Boolean)
    .join(" · ");
  return `<span class="pill ${z} ${x.kind === "CDN" ? "cdn" : ""}" title="${esc(tip)}">${esc(full ? s : v || s)}</span>${!full && v ? `<small>${esc(s)}</small>` : ""}`;
}
function stackViews(node, family = "") {
  const stacks = Object.entries(node.stacks);
  if (!stacks.length) stacks.push(["", null]);
  return stacks
    .filter(([f]) => !f || !family || family === f)
    .map(([f, s]) => {
      const checks = s?.checks || [];
      return {
        f, s, checks,
        ips: uniq(s?.samples || []),
        sites: new Map(checks.map((item) => [item.name, item])),
      };
    });
}
function addresses(views, pending) {
  return views.map(({ f, s, ips }) => {
    const ip = ips[0] || (s ? (data.options?.echo === false ? "未采样" : "未确认") : pending);
    const tip = [f && "IPv" + f, ...ips, s?.binding, s?.error].filter(Boolean).join(" · ");
    const extra = ips.length > 1 ? `<small>+${ips.length - 1}</small>` : "";
    return `<span class="address" data-family="${f}" title="${esc(tip || pending)}">${f ? fam(f) : ""}<span class="addr">${esc(ip)}</span>${extra}</span>`;
  }).join("");
}
function pair(views, render) {
  const values = views.map(render);
  if (values.length === 1) return values[0];
  if (values[0] === values[1])
    return `<span class="same" title="IPv4 和 IPv6 结果相同">${values[0]}</span>`;
  return values.map((value, i) =>
    `<span class="byFamily" data-family="${views[i].f}">${fam(views[i].f)}${value}</span>`
  ).join("");
}
function plain(value) {
  if (value === null || value === undefined || value === "") return '<span class="dim">—</span>';
  return `<span class="brief" title="${esc(value)}">${esc(value)}</span>`;
}
function riskLabel(sec) {
  if (sec.status === "observed") {
    if (sec.basis === "first") return "已测 · 首个 IP";
    if (sec.basis === "single") return "已测 · 单次回显";
  }
  return riskState[sec.status] || "待核对";
}
function riskCell({ s }, pending) {
  const sec = s?.security;
  if (!sec) return plain(s ? "未选" : pending);
  const verified = sec.status === "observed";
  const changed = verified && ["first", "single"].includes(sec.basis);
  const tip = [changed && sec.referenceIP, sec.note].filter(Boolean).join(" · ");
  return `<span class="pill ${changed ? "sampled" : verified ? "reportReady" : "other"}" title="${esc(tip)}">${esc(riskLabel(sec))}</span>`;
}
function columnsForNode(views, n, cols, pending) {
  const field = (render) => `<td>${pair(views, render)}</td>`;
  const value = (get) => field((view) => plain(get(view)));
  if (tab === "security") {
    return field((v) => riskCell(v, pending))
      + ["fraud", "abuse", "proxy", "usage"].map((key) => value(({ s }) => s?.security?.fields?.[key])).join("")
      + value(({ s }) => s?.security?.contacted)
      + value(({ s }) => s?.error || s?.binding || n.error);
  }
  if (tab === "ips") {
    return value(({ s }) => s?.binding || pending)
      + value(({ s, ips }) => ips.map((ip) => ip + " ×" + s.samples.filter((x) => x === ip).length).join(" / "))
      + value(({ s }) => {
        const ms = s?.before?.ms ?? s?.firstSample?.ms ?? s?.after?.ms;
        return ms == null ? "" : ms + " ms";
      })
      + value(({ f }) => uniq(n.previous?.[f] || []).join(" / "))
      + value(({ s }) => s ? "域名 " + s.contacted + " · 未解析 " + s.dnsFailed : "")
      + value(({ s }) => s?.error || n.error);
  }
  if (!views.some((v) => v.checks.length)) {
    const message = pair(views, ({ s }) =>
      plain(n.state === "queued" ? pending : n.error || s?.error || (s ? "本轮未选平台" : pending)));
    return `<td colspan="${Math.max(1, cols.length)}" class="muted">${message}</td>`;
  }
  return cols.map((name) => field(({ sites, s }) => {
    const check = sites.get(name);
    if (!check && s?.error) return `<span class="dim" title="${esc(s.error)}">—</span>`;
    return cell(check);
  })).join("");
}
function draw() {
  const all = data.rows,
    done = all.filter((r) => r.state === "done");
  const stacks = done.flatMap((n) => Object.values(n.stacks));
  const records = stacks.flatMap((s) => s.checks);
  const valid = records.filter((x) => x.kind !== "CDN" && x.region);
  const selectedFam = $("family").value,
    status = $("status").value,
    query = $("search").value.toLowerCase().trim();
  const columns = uniq([
    ...records.map((x) => x.name),
    ...(data.options?.sites?.length && !records.length ? data.options.sites.map(label) : []),
  ]);
  if (!columns.length && !offline && tab === "matrix") columns.push(...getOpts().sites.map(label));
  columns.sort((a, b) => {
    const order = (s) => (priority.indexOf(s) < 0 ? 100 : priority.indexOf(s));
    return order(a) - order(b) || a.localeCompare(b);
  });
  let site = $("site").value;
  if (lastNames !== columns.join("|")) {
    lastNames = columns.join("|");
    $("site").innerHTML =
      '<option value="">全部平台</option>' + columns.map((n) => `<option>${esc(n)}</option>`).join("");
    $("site").value = site = columns.includes(site) ? site : "";
  }
  $("bar").style.width = (data.total ? (100 * data.count) / data.total : 0) + "%";
  let note = data.error || data.notices?.join(" ") || "";
  if (!note && data.scope === "live")
    note =
      "当前 Clash 模式沿用现有分流规则。v4 / v6 为组件请求模式，实际目标地址族与出口可能随网站变化。";
  $("warning").hidden = !note;
  $("warning").textContent = note;
  const ipv = (f) =>
    uniq(stacks.flatMap((s) => s.samples).filter((ip) => ip.includes(":") === (f === 6))).length;
  $("stats").innerHTML = [
    ["本轮已测节点", data.count, "/ " + (data.total || all.length)],
    ["IPv4 出口", ipv(4), "个地址"],
    ["IPv6 出口", ipv(6), "个地址"],
    ["返回地区的结果", valid.length, "/ " + records.filter((x) => x.kind !== "CDN").length],
    [
      "多出口节点",
      done.filter((n) => Object.values(n.stacks).some((s) => uniq(s.samples).length > 1)).length,
      "个",
    ],
  ]
    .map(([k, v, t]) => `<div class="stat"><span>${k}</span><strong>${v}</strong><em>${t}</em></div>`)
    .join("");
  $("msg").textContent =
    data.message ||
    (data.when ? "检测时间  " + data.when : "点击右上角「检测设置」选择要测的内容，再点「检测所选」或「检测全部」。");
  $("profile").textContent = offline
    ? data.engine
    : `订阅 ${all.filter((n) => n.id).length} 个节点　·　已过滤 ${data.skipped} 条信息　·　TUN ${data.tun ? "开" : "关"}`;
  $("lc").textContent = Object.keys(data.local).length || "";
  updateClock();
  for (const id of ["configure", "quickSecurity", "quickWeb", "reload", "v4", "v6", "workers", "gap", "live", "subset", "export"])
    $(id).disabled = busy();
  for (const id of ["start", "stop"]) $(id).hidden = id === "start" ? busy() : !busy();
  $("stop").disabled = data.phase === "stopping";
  $("subset").textContent = chosen.size ? `检测所选 (${chosen.size})` : "检测所选";
  document
    .querySelectorAll("[data-tab]")
    .forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  const local = tab === "local", security = tab === "security";
  $("status").hidden = security;
  $("scroller").hidden = local;
  $("localPanel").hidden = !local;
  document.querySelector(".filters").hidden = local;
  $("legend").hidden = local || security || tab === "ips";
  if (local) {
    $("localPanel").innerHTML =
      "<h3>这台电脑的检测结果</h3><p>每轮只检测一次，结果取决于电脑当前的网络。</p>" +
      (Object.entries(data.local)
        .map(
          ([k, v]) =>
            `<details open><summary>${esc(cfg.modules[k])}</summary><pre>${esc(v)}</pre></details>`,
        )
        .join("") || (offline || busy() ? "<p>暂无本机检测结果。</p>" :
          '<button class="sub" id="openLocal">选择本机检测项目</button>'));
    if ($("openLocal")) $("openLocal").onclick = () => openSettings("local");
    $("foot").textContent = "本机检测不会切换订阅节点";
    return;
  }
  const matrix = tab === "matrix";
  $("site").hidden = !matrix;
  const cols = site && matrix ? [site] : columns;
  $("head").innerHTML =
    `<tr><th class="pin">${offline ? "" : '<input id="checkall" type="checkbox" aria-label="选择可见节点">'} 节点名称</th><th class="ip">出口 IP</th>` +
    (security
      ? "<th>纯净度报告</th><th>欺诈得分</th><th>滥用得分</th><th>代理标记</th><th>使用类型</th><th>连接域名</th><th>出口核对</th>"
      : matrix
      ? cols.length
        ? cols.map((x) => `<th>${esc(x)}</th>`).join("")
        : "<th>平台检测</th>"
      : "<th>前后核对</th><th>所有采样 · 次数</th><th>响应</th><th>上一轮</th><th>连接</th><th>备注</th>") +
    "</tr>";
  const found = [], rows = [];
  for (const n of all.slice().sort((a, b) => a.id - b.id)) {
    const views = stackViews(n, selectedFam);
    // Search within a family, but keep the other result beside a match for comparison.
    if (!views.some(({ s, sites, ips, checks }) => {
      const values = site && matrix ? [sites.get(site)].filter(Boolean) : checks;
      if (query && ![
        n.name, n.protocol, ...ips, ...(security ? [s?.security?.report] : []),
        ...values.flatMap((x) => [x.name, x.region]),
      ].join(" ").toLowerCase().includes(query)) return false;
      if (security || !status) return true;
      if (status === "dynamic") return ips.length > 1;
      if (status === "error") return n.error || s?.error || values.some((x) => level(x) === "other");
      return values.some((x) =>
        status === "region" ? x.region && x.kind !== "CDN" :
        status === "missing" ? !x.region : level(x) === status);
    })) continue;
    if (n.id) found.push(n.id);
    const boxes = offline || !n.id ? "" :
      `<input type="checkbox" aria-label="选择 ${esc(n.name)}" ${chosen.has(n.id) ? "checked" : ""}>`;
    const pending =
      n.state === "queued" && n.awaitingRecovery ? "待补测" :
      n.state === "busy" && n.rechecked ? "补测中" :
      n.error ? "异常" : states[n.state];
    rows.push(
      `<tr tabindex="0" data-id="${n.id}"><td class="pin">${boxes}<small>${n.id || "●"}</small><span class="label" title="${esc(n.name)}">${esc(n.name)}</span></td>` +
      `<td class="ip" title="${esc(n.error || "")}">${addresses(views, pending)}</td>` +
      columnsForNode(views, n, cols, pending) + "</tr>",
    );
  }
  visible = uniq(found);
  $("body").innerHTML = rows.join("");
  $("empty").hidden = !!rows.length;
  const countLabel = `显示 ${rows.length} 个节点`;
  $("foot").textContent = matrix
    ? countLabel + `　·　${cols.length} 个平台　·　相同结果合并显示`
    : countLabel + "　·　点击节点查看详情";
  if (security)
    $("foot").textContent = countLabel + "　·　按首次有效回显检测，空白表示没有数据。不含 DNS 黑名单。";
  if (!offline) {
    const c = $("checkall");
    c.checked = !!visible.length && visible.every((i) => chosen.has(i));
    c.indeterminate = !c.checked && visible.some((i) => chosen.has(i));
    c.onchange = () => {
      for (const i of visible) c.checked ? chosen.add(i) : chosen.delete(i);
      draw();
    };
  }
}
function platformDetails(views) {
  const names = uniq(views.flatMap(({ checks }) => checks.map((x) => x.name)));
  if (!names.length) return "";
  const rows = names.map((name) => {
    const field = (render) => "<td>" + pair(views, ({ sites }) => {
      const x = sites.get(name);
      return x ? render(x) : '<span class="dim">—</span>';
    }) + "</td>";
    return "<tr><td>" + esc(name) + "</td>"
      + field((x) => cell(x, true))
      + field((x) => esc(x.kind === "Region" ? displayRegion(x.region) || "—" : "—"))
      + field((x) => esc(x.kind === "CDN" ? x.region || "—" : "—"))
      + field((x) => esc(x.unlock_type || "—"))
      + field((x) => esc([x.status, x.info, x.error, x.first_status ? "首次超时后重试" : ""].filter(Boolean).join(" · ")))
      + "</tr>";
  });
  return "<h3>网站解锁</h3><table><thead><tr><th>平台</th><th>可用状态</th><th>Region</th><th>CDN</th><th>解锁类型</th><th>原始状态和返回信息</th></tr></thead><tbody>"
    + rows.join("") + "</tbody></table>";
}
function detail(id) {
  const n = data.rows.find((v) => v.id === id);
  if (!n) return;
  opened = id;
  $("title").textContent = n.name;
  $("subtitle").textContent = [
    n.protocol,
    n.source,
    n.time || states[n.state],
    n.seconds != null ? "用时 " + duration(n.seconds) : "",
    n.rechecked ? "已换连接补测" : "",
  ]
    .filter(Boolean)
    .join("   /   ");
  let html = n.error ? `<p>${esc(n.error)}</p>` : "";
  const views = stackViews(n);
  if (Object.keys(n.stacks).length)
    html += `<div class="detailAddresses">${addresses(views, "未确认")}</div>`;
  for (const [f, s] of Object.entries(n.stacks)) {
    const samples = uniq(s.samples).join(" / ");
    html += `<h3>${fam(f)} 出口记录</h3><div class="route">${samples ? "全部采样　" + esc(samples) + "<br>" : ""}` +
      `${esc(s.binding)}　·　前 ${esc(s.before.ip || "—")}　·　后 ${esc(s.after.ip || "—")}<p>${esc(s.strict ? "按目标地址族连接" : "按现有规则分流，实际地址族可能不同")}　·　已连接 ${s.contacted} 个目标　·　解析失败 ${s.dnsFailed}　${esc(s.error)}</p></div>`;
    if (s.security) {
      const q = s.security;
      html += `<h3>${fam(f)} IP 纯净度 · ${esc(riskLabel(q))}</h3>`;
      if (q.referenceIP) html += `<div>查询 IP　<span class="addr">${esc(q.referenceIP)}</span></div>`;
      html += `<p>${esc(q.note)}</p>`;
      if (q.report) html += `<pre class="riskText">${esc(q.report)}</pre>`;
    }
  }
  html += platformDetails(views);
  for (const [tool, text] of Object.entries(n.routes))
    html += `<h3>本机到节点入口 · ${esc(tool)}</h3><pre>${esc(text)}</pre>`;
  $("detailbody").innerHTML = html
    ? html +
      "<p>回显只验证采样时的公网地址，动态出口可能随目标改变。访问状态与地区由各平台独立返回。CDN 代码不代表平台地区。</p>"
    : "<p>尚无结果。勾选此节点后点击「检测所选」。</p>";
  if (!$("detail").open) $("detail").showModal();
}
init();
