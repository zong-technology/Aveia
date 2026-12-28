// Dedicated input and endpoint. There is deliberately no fallback to model chat.
export function createLocalChecks({api, element, conversation, settings, refreshAudit, notice}) {
  const $ = (query) => document.querySelector(query);
  const permission = "tools/local-plans/permission";
  const toggle = $("#toggle-checks");
  const dialog = $("#check-dialog");
  const input = $("#check-input");
  const rows = $("#check-steps");
  const submit = $("#check-submit");
  const close = $("#check-close");
  const feedback = $("#check-feedback");
  const manage = $("#check-settings");
  let policy, revision, pending, busy = false;

  async function loadPermission(enabled) {
    toggle.disabled = true;
    try {
      policy = enabled === undefined ? await api(permission) : await api(permission, "PUT", {enabled});
      $("#check-directory").textContent = "核验目录 · " + policy.directory;
      $("#check-permission").textContent = policy.enabled
        ? "本次运行已开启 · 待确认 " + policy.pending_count + " 份" : "权限已关闭";
      toggle.textContent = policy.enabled ? "关闭并撤销核验计划" : "开启本机核验";
      toggle.className = policy.enabled ? "quiet" : "primary";
    } catch (error) {
      policy = null;
      $("#check-permission").textContent = error.message;
      toggle.textContent = "重新读取权限";
    } finally {
      toggle.disabled = false;
    }
  }
  toggle.onclick = async () => {
    await loadPermission(policy ? !policy.enabled : undefined);
    await refreshAudit();
  };

  function message(text, error = false) {
    feedback.textContent = text;
    feedback.toggleAttribute("data-error", error);
  }

  function controls() {
    close.disabled = input.disabled = busy;
    close.textContent = pending ? "拒绝计划" : "关闭";
    submit.textContent = pending ? "确认并核验" : "预览计划";
    submit.disabled = busy || Boolean(pending && rows.querySelector("input:not(:checked)"));
  }
  rows.onchange = controls;

  async function run(operation) {
    if (busy) return;
    busy = true;
    controls();
    try {
      await operation();
    } catch (error) {
      message(error.message, true);
    } finally {
      busy = false;
      controls();
    }
  }

  function open() {
    $("#check-draft").hidden = submit.hidden = manage.hidden = true;
    message("正在检查权限…");
    dialog.showModal();
    void run(async () => {
      await loadPermission();
      if (!policy?.enabled) {
        manage.hidden = false;
        message(policy ? "请先在系统设置开启本机核验。" : "无法读取权限，请在系统设置重试。");
        return;
      }
      revision = policy.revision;
      $("#check-draft").hidden = submit.hidden = false;
      message("核验目录 · " + policy.directory);
    }).then(() => (manage.hidden ? input : manage).focus());
  }

  function describe(expect) {
    if (expect.same_as) return "与上一步的完整文本一致";
    if (expect.sha256) return "SHA-256 为 " + expect.sha256;
    return (expect.contains ? "包含 " : "全文等于 ") + JSON.stringify(expect.contains ?? expect.equals);
  }

  function render(plan, receipt) {
    const states = {
      verified:"已核验", skipped:"未执行", failed:"读取失败", verify_failed:"不符合条件",
      denied:"授权无效或已过期", revoked:"已撤销", blocked_credential:"凭证检查未通过",
    };
    rows.replaceChildren(...plan.steps.map((step, index) => {
      const row = element(receipt ? "div" : "label", undefined, "record");
      const details = element("div");
      const title = `${index + 1}. 读取 ${step.args.path}`;
      details.append(element("strong", title), element("p", describe(step.expect)));
      if (receipt) {
        const result = receipt.steps[index];
        details.append(element("small", states[result?.state] || "未能核实"));
        if (receipt.verified && result?.evidence) details.append(element("code", "SHA-256 " + result.evidence.sha256));
      } else {
        const grant = element("input");
        grant.type = "checkbox";
        grant.value = step.name;
        row.append(grant);
      }
      row.append(details);
      return row;
    }));
  }

  async function preview() {
    const path = "conversations/" + await conversation() + "/local-plans";
    const plan = await api(path, "POST", {text:input.value, revision});
    pending = {plan, path:path + "/" + plan.plan_id};
    input.readOnly = true;
    render(plan);
    message(`尚未读取文件。请逐项勾选授权，计划在 ${plan.expires_in / 60} 分钟后失效。`);
  }

  async function decide(action) {
    const {plan, path} = pending;
    const steps = action === "approve" ? [...rows.querySelectorAll("input:checked")].map(node => node.value) : [];
    try {
      const receipt = await api(path, "PUT", {action, steps});
      pending = null;
      submit.hidden = true;
      if (action === "reject") {
        dialog.close();
        notice("已拒绝计划，未读取文件。");
        return;
      }
      render(plan, receipt);
      message(receipt.verified ? "全部核验通过" : "计划未通过，未交付核验证据。", !receipt.verified);
    } catch (error) {
      if (error.status !== 400) {
        pending = null;
        submit.hidden = true;
        rows.replaceChildren();
      }
      if (!error.status) throw new Error("连接中断，结果未知。请先在系统设置查看操作记录和待确认数量。");
      throw error;
    }
  }

  $("#check-form").onsubmit = event => {
    event.preventDefault();
    void run(pending ? () => decide("approve") : preview);
  };
  close.onclick = () => pending ? run(() => decide("reject")) : dialog.close();
  dialog.oncancel = event => { event.preventDefault(); close.click(); };
  dialog.onclose = () => {
    input.value = "";
    input.readOnly = false;
    rows.replaceChildren();
    message("");
  };
  manage.onclick = () => { dialog.close(); settings(); };
  return {open, loadPermission};
}
