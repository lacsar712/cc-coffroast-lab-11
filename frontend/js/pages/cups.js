/* 咖啡烘焙曲线台 · 色泽杯测 */
(function () {
  const api = "/api/cups";
  const title = "色泽杯测";
  function renderGate(box, gate) {
    if (!box) return;
    if (!gate || !gate.blocked) { box.textContent = "门灯数据缺失"; return; }
    if (!gate.blocked.length) {
      box.innerHTML = '<span class="chip ok">可测轨：已入档生豆衍生批</span>';
      return;
    }
    box.innerHTML = '<p class="muted">草稿生豆关联批禁开杯，写口已拦：</p>' +
      gate.blocked.map(r =>
        `<div><span class="chip warn">拦阻</span> 批号 ${r.batch_no} · 生豆 ${r.bean_lot} · 生豆态 ${r.bean_status || "查无"}</div>`
      ).join("");
  }
  async function refreshGate() {
    const out = await CF.get("/api/gate/snapshot");
    renderGate(document.getElementById("gate-box"), out.cup_gate);
  }
  async function refresh() {
    const rows = await CF.get(api);
    CF.renderTable(document.getElementById("data-table"), rows.items || [], ["id", "status", "note"]);
    const sum = await CF.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
    await refreshGate();
  }
  function bind() {
    CF.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => CF.flash(e, true));
    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        await CF.post(api, body);
        CF.flash(title + "已写入", false);
        e.target.reset();
        await refresh();
      } catch (ex) { CF.flash(ex, true); }
    };
    document.getElementById("btn-cross").onclick = async () => {
      try {
        const ref = document.getElementById("cross-ref").value.trim();
        const out = await CF.get("/api/gate/snapshot?ref=" + encodeURIComponent(ref));
        document.getElementById("cross-out").textContent = JSON.stringify(out, null, 2);
        CF.renderReadiness(document.getElementById("readiness-box"), out.readiness);
      } catch (ex) { CF.flash(ex, true); }
    };
  }
  function start() {
    bind();
    setTimeout(async () => {
      try { await CF.boot(title); await refresh(); }
      catch (e) { CF.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
