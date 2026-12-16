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
  running: "检测中",
  waiting: "等待轮询",
  saving: "正在保存",
  stopping: "正在停止",
  done: "已完成",
  stopped: "已停止",
  error: "需检查",
};
const states = { ready: "未测", queued: "排队中", busy: "检测中", stopped: "已停止", done: "已测" };
const busy = () => ["running", "waiting", "saving", "stopping"].includes(data.phase);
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
function toast(msg) {
  if (!msg) return;
  clearTimeout(timer);
  $("toast").textContent = msg;
  $("toast").hidden = false;
  timer = setTimeout(() => ($("toast").hidden = true), 5200);
}
function init() {
  if (cfg.unix) {
    $("traceLabel").textContent = "traceroute 逐跳";
    $("lossLabel").textContent = "mtr 延迟与丢包";
  }
  document.body.classList.toggle("off", offline);
  for (let i = 1; i <= cfg.maxWorkers; i++) $("workers").add(new Option(String(i), String(i)));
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
    .map(([k, v]) => `<label><input type="checkbox" value="${k}">${esc(v)}</label>`)
    .join("");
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
        let a = { four, quick, all: cfg.globe, none: [] }[b.dataset.preset];
        document.querySelectorAll("#sites input").forEach((c) => (c.checked = a.includes(c.value)));
        pick();
      }),
  );
  $("mode").onchange = () => {
    $("custom").hidden = $("mode").value !== "custom";
    $("bygroup").hidden = !$("custom").hidden;
    pick();
  };
  $("settings").onchange = pick;
  $("settings").onclose = () => {
    pick();
    draw();
  };
  $("configure").onclick = () => $("settings").showModal();
  $("install").onclick = async () => {
    const opts = getOpts();
    const names = [...(opts.sites.length || opts.groups.length ? ["UnlockTests"] : []), ...opts.modules];
    if (!names.length) return toast("当前项目无需额外组件。");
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
  $("onlyLocal").onclick = () => {
    $("settings").close();
    run("local");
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
  const o = getOpts();
  $("picks").textContent =
    (o.groups.length ? o.groups.length + " 组" : o.sites.length + " 站") +
    (o.modules.length ? " + " + o.modules.length + " 项" : "");
}
async function run(scope) {
  if (inFlight || busy()) return;
  const o = getOpts();
  if (!o.families.length) return toast("请至少勾选 IPv4 或 IPv6");
  if (scope === "selected" && !chosen.size) return toast("请先勾选节点");
  if (scope === "local") {
    o.routes = [];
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
  const active = data.phase === "running" || data.phase === "stopping";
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
  if (!offline && active && data.total) {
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
    ["有地区的返回", valid.length, "/ " + records.filter((x) => x.kind !== "CDN").length],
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
    (data.when ? "检测时间  " + data.when : "检测时无需切换节点。点击「检测项目」配置要查询的网站。");
  $("profile").textContent = offline
    ? data.engine
    : `订阅 ${all.filter((n) => n.id).length} 个节点　·　已过滤 ${data.skipped} 条信息　·　TUN ${data.tun ? "开" : "关"}`;
  $("lc").textContent = Object.keys(data.local).length || "";
  updateClock();
  for (const id of ["configure", "reload", "v4", "v6", "workers", "gap", "live", "subset", "export"])
    $(id).disabled = busy();
  for (const id of ["start", "stop"]) $(id).hidden = id === "start" ? busy() : !busy();
  $("stop").disabled = data.phase === "stopping";
  $("subset").textContent = chosen.size ? `检测所选 (${chosen.size})` : "检测所选";
  document
    .querySelectorAll("[data-tab]")
    .forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  const local = tab === "local";
  $("scroller").hidden = local;
  $("localPanel").hidden = !local;
  document.querySelector(".filters").hidden = local;
  $("legend").hidden = local;
  if (local) {
    $("localPanel").innerHTML =
      "<h3>本机 · 与节点结果分开保存</h3><p>由当前电脑发起，实际出口受 TUN 和系统路由影响。此处无法证明从代理服务器发起的真实回程。</p>" +
      (Object.entries(data.local)
        .map(
          ([k, v]) =>
            `<details open><summary>${esc(cfg.modules[k])}</summary><pre>${esc(v)}</pre></details>`,
        )
        .join("") || "<p>尚无记录。在「检测项目」选中本机诊断模块后运行。</p>");
    $("foot").textContent = "本机结果不归入订阅节点";
    return;
  }
  const matrix = tab === "matrix";
  $("site").hidden = !matrix;
  const cols = site && matrix ? [site] : columns;
  $("head").innerHTML =
    `<tr><th class="pin">${offline ? "" : '<input id="checkall" type="checkbox" aria-label="选择可见节点">'} 节点名称</th><th class="ip">出口回显</th>` +
    (matrix
      ? cols.length
        ? cols.map((x) => `<th>${esc(x)}</th>`).join("")
        : "<th>平台检测</th>"
      : "<th>前后核对</th><th>所有采样 · 次数</th><th>响应</th><th>上一轮</th><th>连接</th><th>备注</th>") +
    "</tr>";
  const found = [],
    rows = [];
  for (const n of all
    .slice()
    .sort((a, b) => (Number(!a.id) === Number(!b.id) ? a.id - b.id : !a.id ? -1 : 1))) {
    const real = Object.entries(n.stacks),
      pairs = real.length ? real : [["", null]];
    for (const [f, s] of pairs) {
      if (f && selectedFam && f !== selectedFam) continue;
      const entries = s?.checks || [],
        map = new Map(entries.map((x) => [x.name, x])),
        values = site && matrix ? [map.get(site)].filter(Boolean) : entries;
      const ips = uniq(s?.samples || []);
      if (
        query &&
        ![n.name, n.protocol, ...ips, ...values.flatMap((x) => [x.name, x.region])]
          .join(" ")
          .toLowerCase()
          .includes(query)
      )
        continue;
      if (
        status &&
        !(status === "dynamic"
          ? ips.length > 1
          : status === "error"
            ? n.error || s?.error || values.some((x) => level(x) === "other")
            : values.some((x) =>
                status === "region"
                  ? x.region && x.kind !== "CDN"
                  : status === "missing"
                    ? !x.region
                    : level(x) === status,
              ))
      )
        continue;
      if (n.id) found.push(n.id);
      let boxes =
        offline || !n.id
          ? ""
          : `<input type="checkbox" aria-label="选择 ${esc(n.name)}" ${chosen.has(n.id) ? "checked" : ""}>`;
      let pending =
        n.state === "queued" && n.awaitingRecovery
          ? "待补测"
          : n.state === "busy" && n.rechecked
            ? "补测中"
            : n.error || states[n.state];
      let ip =
        ips[0] ||
        (n.state === "queued"
          ? pending
          : s
            ? data.options?.echo === false
              ? "未采样"
              : "未确认"
            : pending);
      let addr = `${f ? fam(f) : ""}<span class="addr">${esc(ip)}</span>${ips.length > 1 ? ` <small>+${ips.length - 1}</small>` : ""}`;
      let content = "";
      if (matrix) {
        if (!entries.length)
          content = `<td colspan="${Math.max(1, cols.length)}" class="muted">${esc(n.state === "queued" ? pending : n.error || s?.error || (s ? "本轮未选平台" : pending))}</td>`;
        else content = cols.map((k) => `<td>${cell(map.get(k))}</td>`).join("");
      } else {
        content = [
          s?.binding || pending,
          ips.map((ip) => ip + " ×" + s.samples.filter((x) => x === ip).length).join("  /  "),
          s?.before?.ms ? s.before.ms + " ms" : "",
          uniq(n.previous?.[f] || []).join(" / "),
          s ? "域名 " + s.contacted + " · 未解析 " + s.dnsFailed : "",
          s?.error || n.error,
        ]
          .map((x) => `<td>${esc(x || "—")}</td>`)
          .join("");
      }
      rows.push(
        `<tr tabindex="0" data-id="${n.id}"><td class="pin">${boxes}<small>${n.id || "●"}</small><span class="label" title="${esc(n.name)}">${esc(n.name)}</span></td><td class="ip" title="${esc(s?.error || s?.binding || pending)}">${addr}</td>${content}</tr>`,
      );
    }
  }
  visible = uniq(found);
  $("body").innerHTML = rows.join("");
  $("empty").hidden = !!rows.length;
  $("foot").textContent = `显示 ${rows.length} 行　·　${cols.length} 个平台　·　Region 空白表示未返回`;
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
  for (const [f, s] of Object.entries(n.stacks)) {
    const ips = uniq(s.samples).join("  /  ") || "无已验证地址";
    html += `<h3>${fam(f)} ${esc(ips)}</h3><div class="route">${esc(s.binding)}　·　前 ${esc(s.before.ip || "—")}　·　后 ${esc(s.after.ip || "—")}<p>${esc(s.strict ? "按目标地址族连接" : "按现有规则分流，实际地址族可能不同")}　·　已连接 ${s.contacted} 个目标　·　解析失败 ${s.dnsFailed}　${esc(s.error)}</p></div>`;
    if (s.checks.length) {
      html +=
        "<table><thead><tr><th>平台</th><th>可用状态</th><th>Region</th><th>CDN</th><th>解锁类型</th><th>原始状态和返回信息</th></tr></thead><tbody>";
      for (const x of s.checks) {
        html += `<tr><td>${esc(x.name)}</td><td>${cell(x, true)}</td><td>${x.kind === "Region" ? esc(displayRegion(x.region) || "—") : "—"}</td><td>${x.kind === "CDN" ? esc(x.region || "—") : "—"}</td><td>${esc(x.unlock_type || "—")}</td><td>${esc([x.status, x.info, x.error, x.first_status ? "首次超时后重试" : ""].filter(Boolean).join(" · "))}</td></tr>`;
      }
      html += "</tbody></table>";
    }
  }
  for (const [tool, text] of Object.entries(n.routes))
    html += `<h3>本机到节点入口 · ${esc(tool)}</h3><pre>${esc(text)}</pre>`;
  $("detailbody").innerHTML = html
    ? html +
      "<p>回显只验证采样时的公网地址，动态出口可能随目标改变。访问状态与地区由各平台独立返回。CDN 代码不代表平台地区。</p>"
    : "<p>尚无结果。勾选此节点后点击「检测所选」。</p>";
  if (!$("detail").open) $("detail").showModal();
}
init();
