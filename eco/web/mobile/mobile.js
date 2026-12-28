const $ = id => document.getElementById(id);
const review = $("review");
let session = null;
let pending = null;
let active = null;
let timer;
let delay = 2000;
let online = false;

function notice(text, error = false) {
  $("notice").textContent = text;
  $("notice").toggleAttribute("data-error", error);
  $("notice").hidden = !text;
}

function closeReview() {
  pending = null;
  if (review.open) review.close();
  $("target").textContent = "";
}

function disconnected(label, title, message, retry = true) {
  online = false;
  closeReview();
  $("password").value = $("code").value = "";
  $("login").hidden = $("controls").hidden = true;
  $("session").hidden = !session;
  $("account").textContent = session?.user.username || "";
  $("devices").replaceChildren();
  $("summary").textContent = "管理配对与家庭节点连接";
  $("connection").removeAttribute("data-online");
  $("connection").textContent = label;
  $("unavailable").hidden = false;
  $("reason").textContent = title;
  $("detail").textContent = message;
  $("retry").hidden = !retry;
}

function forget() {
  session = null;
  $("username").value = "";
  disconnected("未登录", "已退出当前页面", "请重新连接网关。");
}

function connected() {
  online = true;
  delay = 2000;
  $("connection").textContent = "网关在线";
  $("connection").setAttribute("data-online", "");
  $("unavailable").hidden = true;
  $("login").hidden = !!session;
  $("controls").hidden = $("session").hidden = !session;
  $("account").textContent = session?.user.username || "";
}

class GatewayError extends Error {
  constructor(status, code) {
    super(code);
    this.status = status;
  }
}

async function api(path, method = "GET", body) {
  const headers = {Accept: "application/json"};
  if (session) headers.Authorization = "Bearer " + session.access_token;
  if (body) headers["Content-Type"] = "application/json";
  const request = active;
  const response = await fetch("/api/v1/" + path, {
    method, headers, body: JSON.stringify(body), signal: request.signal,
    credentials: "omit", mode: "same-origin", cache: "no-store", redirect: "error",
  });
  const data = await response.json().catch(() => null);
  if (request !== active || request.signal.aborted) throw new Error("Request cancelled");
  if (!response.ok) throw new GatewayError(response.status, data?.code);
  if (!data) throw new Error("Invalid response");
  return data;
}

function checkDevice(device) {
  if (!/^[a-f0-9]{32}$/.test(device?.id) || device.owner_id !== session.user.id ||
      !["node", "device"].includes(device.kind) || typeof device.name !== "string" ||
      typeof device.revoked !== "boolean") throw new Error("Invalid device");
}

function deviceLabel(device) {
  return device.kind === "node" ? "家庭节点" : "交互设备";
}

function renderDevices(items, node) {
  const remote = node.mode === "remote";
  const linked = remote && node.online && items.some(d => d.kind === "node" && !d.revoked && d.id === node.node_id);
  $("summary").textContent = !remote ? "网关使用本地存储，家庭节点未启用" :
    linked ? "家庭节点在线" : "家庭节点未连接";
  $("empty").hidden = items.length > 0;
  $("devices").replaceChildren(...items.map(device => {
    const li = document.createElement("li");
    const info = document.createElement("div");
    const name = document.createElement("bdi");
    name.textContent = device.name;
    const status = document.createElement("small");
    const state = device.revoked ? "已吊销" : linked && node.node_id === device.id ? "在线" : "已配对";
    status.textContent = deviceLabel(device) + " · " + state + " · " + device.id.slice(-8);
    info.append(name, status);
    li.append(info);
    if (!device.revoked) {
      const revoke = document.createElement("button");
      revoke.type = "button";
      revoke.className = "text danger";
      revoke.textContent = "吊销";
      revoke.addEventListener("click", () => confirmAction({device}));
      li.append(revoke);
    }
    return li;
  }));
}

async function refresh() {
  if (session) {
    const {items} = await api("devices");
    const node = await api("home-node/status");
    items.forEach(checkDevice);
    if (!["local", "remote"].includes(node.mode) || typeof node.online !== "boolean") throw new Error("Invalid status");
    renderDevices(items, node);
  } else {
    const health = await api("health");
    if (health.status !== "ok" || health.protocol !== "1.0") throw new Error("Incompatible gateway");
  }
  connected();
}

function schedule() {
  clearTimeout(timer);
  if (document.hidden || review.open || !navigator.onLine) return;
  timer = setTimeout(sync, online ? 30000 : delay);
  if (!online) delay = Math.min(30000, delay * 2);
}

// Serialize requests. Only read operations are ever scheduled or retried.
async function run(operation, kind) {
  if (active || review.open) return;
  clearTimeout(timer);
  const request = new AbortController();
  active = request;
  const timeout = setTimeout(() => request.abort(), 15000);
  for (const button of document.querySelectorAll("button")) button.disabled = true;
  let acknowledged = false;
  try {
    if (operation) {
      notice("");
      await operation();
      acknowledged = true;
    }
    await refresh();
  } catch (error) {
    if (request !== active) return;
    if (kind === "logout" && !acknowledged) {
      forget();
      notice("本页凭据已清除，服务端注销结果待核对。", true);
    } else if (error.status === 401 && (kind === "login" || session)) {
      if (session) {
        forget();
        notice("会话已失效，请重新登录。", true);
      } else {
        notice("登录失败，请核对用户名和密码。", true);
      }
    } else if (error.message === "PAIR_EXPIRED") {
      notice("配对码错误、已使用或已过期。请核对或重新生成。", true);
    } else if (error.message === "DEVICE_MISSING") {
      notice("设备已吊销或不存在，请刷新状态。", true);
    } else {
      if (kind === "authorization" && !acknowledged) {
        notice("授权操作结果未确认，请先核对设备列表。不会自动重发。", true);
      }
      if (error.status === 429) delay = 30000;
      disconnected("连接中断", navigator.onLine ? "暂时无法连接网关" : "当前离线",
        error.status === 429 ? "请求过于频繁，稍后自动重试。" :
          "请检查网络和同源 Aveia Cloud 服务。恢复后会自动查询状态，离线期间无法授权。");
    }
  } finally {
    clearTimeout(timeout);
    if (request === active) {
      active = null;
      for (const button of document.querySelectorAll("button")) button.disabled = false;
      schedule();
    }
  }
}

function sync() {
  if (navigator.onLine && !document.hidden) return run();
  if (!navigator.onLine) disconnected("离线", "当前离线", "联网后自动重新连接。离线期间无法登录或授权。");
}

function confirmAction(action) {
  if (active || !online || !session) return;
  clearTimeout(timer);
  pending = action;
  const {device, code} = action;
  $("title").textContent = device ? "吊销此设备？" : "授权设备配对？";
  $("target").textContent = session.user.username + " · " + location.host + "\n" +
    (device ? device.name + "\n" + device.id : "配对码 " + code);
  $("scope").textContent = device ? "吊销将使设备凭据失效。恢复使用需要重新配对。" :
    "仅批准自己设备上显示的码。网关在批准后才返回设备名称和类型。家庭节点可处理账户数据，请勿使用他人发来的码。";
  $("confirm").textContent = device ? "确认吊销" : "批准配对";
  $("confirm").classList.toggle("danger", !!device);
  review.showModal();
}

function start() {
  $("host").textContent = location.host;
  if (!window.isSecureContext || location.protocol !== "https:" || location.pathname !== "/mobile/") {
    disconnected("未连接", "需要安全的网关地址",
      "本机预览不能登录。请在 iPhone 上打开管理员提供的 HTTPS 地址，使用 /mobile/ 路径。", false);
    $("guide").open = true;
    return;
  }
  if (!review.showModal || !window.AbortController) {
    disconnected("不兼容", "需要更新浏览器", "此版本缺少安全确认或请求取消功能，请更新 Safari。", false);
    return;
  }
  if ("serviceWorker" in navigator) {
    const unavailable = () => { $("shell").textContent = "离线界面不可用，请保持联网。"; };
    navigator.serviceWorker.register("/mobile/sw.js", {scope: "/mobile/", updateViaCache: "none"})
      .then(registration => {
        const worker = registration.installing;
        if (!registration.active && worker) worker.onstatechange = () => {
          if (worker.state === "redundant") unavailable();
        };
        return navigator.serviceWorker.ready;
      })
      .then(registration => {
        if (registration.scope === location.origin + "/mobile/") $("shell").textContent = "离线仅保留界面与使用说明。";
      }).catch(unavailable);
  } else {
    $("shell").textContent = "浏览器不支持离线界面，请保持联网。";
  }

  $("login").onsubmit = event => {
    event.preventDefault();
    if (!online || session || active || document.hidden) return;
    const username = $("username").value.trim();
    const password = $("password").value;
    $("password").value = "";
    run(async () => {
      const result = await api("auth", "POST", {username, password});
      if (!result.access_token || !result.user?.id || result.user.username !== username) throw new Error("Invalid login");
      session = {access_token: result.access_token, user: result.user};
    }, "login");
  };
  $("pair").onsubmit = event => {
    event.preventDefault();
    const code = $("code").value.toUpperCase();
    if (/^[0-9A-F]{8}$/.test(code)) confirmAction({code});
  };
  $("cancel").onclick = closeReview;
  review.onclose = () => {
    if (review.open) return;
    closeReview();
    if (!active) schedule();
  };
  $("confirm").onclick = () => {
    if (!pending || !online || !session || active || !review.open || document.hidden) return;
    const {code, device} = pending;
    closeReview();
    $("code").value = "";
    run(async () => {
      if (device) {
        const result = await api("devices/" + device.id, "DELETE");
        if (result.revoked !== true) throw new Error("Invalid receipt");
        notice("已吊销 " + device.name);
      } else {
        const result = await api("devices/pair/approve", "POST", {code});
        checkDevice(result);
        if (result.revoked) throw new Error("Invalid receipt");
        notice("已配对" + deviceLabel(result) + "「" + result.name + "」· " + result.id.slice(-8));
      }
    }, "authorization");
  };
  $("logout").onclick = () => run(async () => {
    const result = await api("auth/logout", "POST");
    if (result.revoked !== true) throw new Error("Invalid receipt");
    forget();
    notice("已退出登录。");
  }, "logout");
  $("retry").onclick = () => run();
  $("refresh").onclick = sync;
  window.addEventListener("online", sync);
  window.addEventListener("offline", () => {
    active?.abort();
    sync();
  });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      clearTimeout(timer);
      closeReview();
      $("code").value = $("password").value = "";
    } else sync();
  });
  window.addEventListener("pagehide", () => {
    clearTimeout(timer);
    active?.abort();
    active = null;
    forget();
    notice("");
  });
  window.addEventListener("pageshow", event => { if (event.persisted) sync(); });
  sync();
}

start();
