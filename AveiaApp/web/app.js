const KEY = "aveia-gateway";
const input = document.getElementById("gateway");
const status = document.getElementById("status");
input.value = localStorage.getItem(KEY) || "";
document.getElementById("save").addEventListener("click", () => {
  const v = input.value.trim().replace(/\/$/, "");
  if (v && !v.startsWith("https://")) { status.textContent = "地址必须以 https:// 开头（iPhone PWA 要求可信 HTTPS）。"; return; }
  localStorage.setItem(KEY, v);
  status.textContent = v ? "已保存网关地址：" + v : "已清除网关地址。";
});
document.getElementById("check").addEventListener("click", async () => {
  const base = (input.value.trim() || localStorage.getItem(KEY) || "").replace(/\/$/, "");
  if (!base) { status.textContent = "先填入网关 HTTPS 地址。"; return; }
  status.textContent = "检测中…";
  try {
    const r = await fetch(base + "/api/v1/health", { credentials: "omit", redirect: "error" });
    status.textContent = "网关响应 HTTP " + r.status + "（/api/v1/health）。完整登录/配对需完整版 /mobile/ 接入。";
  } catch (e) {
    status.textContent = "无法连接网关：" + e.message + "。核对地址、证书可信性与网关是否已接入 /mobile/ 路由。";
  }
});
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
