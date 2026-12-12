/* App nhân viên (PWA). Logic thuần nằm trong MobileLogic để unit test bằng Node. */
const MobileLogic = (function () {
  function todayView(records, today, U) {
    const mine = records.filter((r) => r.day === today);
    const firstIn = mine.filter((r) => r.kind === "IN").sort((a, b) => (a.ts < b.ts ? -1 : 1))[0];
    const lastOut = mine.filter((r) => r.kind === "OUT").sort((a, b) => (a.ts > b.ts ? -1 : 1))[0];
    if (!firstIn) return { big: "–", detail: "Chưa chấm công", badge: "", tone: "muted" };
    return {
      big: U.formatTime(firstIn.ts),
      detail: lastOut ? "Ra lúc " + U.formatTime(lastOut.ts) : "Đã vào ca",
      badge: U.statusLabel(firstIn.status) + (firstIn.minutes_off ? " " + firstIn.minutes_off + "′" : ""),
      tone: U.statusClass(firstIn.status),
    };
  }
  function normalizeCode(s) {
    return String(s || "").trim().toUpperCase();
  }
  return { todayView, normalizeCode };
})();
if (typeof module === "object" && module.exports) module.exports = MobileLogic;

if (typeof document !== "undefined") {
  const U = window.FAUtils, $ = (s) => document.querySelector(s);
  const api = async (p, o) => { const r = await fetch("/api" + p, o); const j = await r.json(); if (!r.ok) throw new Error(j.detail || r.statusText); return j; };
  let me = null, stream = null, timer = null;

  async function login(code) {
    try {
      me = await api("/employees/by-code/" + encodeURIComponent(MobileLogic.normalizeCode(code)));
      localStorage.setItem("fa_code", me.code);
      $("#login").classList.add("hidden"); $("#home").classList.remove("hidden");
      $("#hello").textContent = "Xin chào, " + me.name; $("#sub").textContent = me.code + " · " + (me.department || "");
      refresh();
    } catch (e) { $("#login-err").textContent = e.message; $("#login-err").classList.remove("hidden"); }
  }
  async function refresh() {
    const today = U.isoDate(new Date()), from = new Date(); from.setDate(from.getDate() - 14);
    const recs = await api(`/attendance?employee_id=${me.id}&day_from=${U.isoDate(from)}&limit=500`);
    const v = MobileLogic.todayView(recs, today, U);
    $("#today-in").textContent = v.big; $("#today-detail").textContent = v.detail;
    $("#today-badge").textContent = v.badge; $("#today-badge").className = "badge " + v.tone;
    $("#history").innerHTML = U.groupByDay(recs).map((g) => `<li class="row"><div><b>${U.formatDateVi(g.day)}</b><div class="muted">${U.formatTime(g.in) || "–"} → ${U.formatTime(g.out) || "–"} · ${U.workHours(g.in, g.out)} giờ</div></div>
      <span class="badge ${U.statusClass(g.status)}">${U.statusLabel(g.status)}</span></li>`).join("") || '<li class="muted">Chưa có dữ liệu</li>';
    const rep = (await api("/reports/monthly?month=" + today.slice(0, 7))).find((r) => r.employee_id === me.id) || {};
    $("#m-days").textContent = rep.days_present ?? 0; $("#m-late").textContent = rep.late_count ?? 0; $("#m-early").textContent = rep.early_leave_count ?? 0;
  }
  function stop() { clearInterval(timer); if (stream) stream.getTracks().forEach((t) => t.stop()); stream = null; $("#video").classList.add("hidden"); $("#btn-cam").textContent = "Chấm công bằng khuôn mặt"; }
  async function tick() {
    const v = $("#video"), c = document.createElement("canvas");
    c.width = v.videoWidth; c.height = v.videoHeight; if (!c.width) return;
    c.getContext("2d").drawImage(v, 0, 0);
    const blob = await new Promise((r) => c.toBlob(r, "image/jpeg", 0.85));
    const fd = new FormData(); fd.append("image", blob, "m.jpg");
    try {
      const res = await api("/recognize?device_id=mobile-app", { method: "POST", body: fd });
      const m = U.recognitionMessage(res);
      $("#cam-msg").className = "msg " + m.tone; $("#cam-msg").textContent = m.text;
      if (res.recognized && res.employee.id !== me.id) { $("#cam-msg").className = "msg warn"; $("#cam-msg").textContent = "Khuôn mặt là " + res.employee.name + ", không phải bạn."; }
      if (res.recognized) { stop(); refresh(); }
    } catch (e) { $("#cam-msg").className = "msg err"; $("#cam-msg").textContent = e.message; }
  }
  $("#btn-login").onclick = () => login($("#code").value);
  $("#code").addEventListener("keydown", (e) => e.key === "Enter" && login($("#code").value));
  $("#btn-logout").onclick = () => { localStorage.removeItem("fa_code"); location.reload(); };
  $("#btn-cam").onclick = async () => {
    if (stream) return stop();
    $("#cam-msg").classList.remove("hidden");
    try { stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "user" } }); }
    catch (e) { $("#cam-msg").className = "msg err"; $("#cam-msg").textContent = "Không mở được camera (điện thoại cần HTTPS hoặc localhost): " + e.message; return; }
    $("#video").srcObject = stream; $("#video").classList.remove("hidden"); $("#btn-cam").textContent = "Huỷ";
    $("#cam-msg").className = "msg info"; $("#cam-msg").textContent = "Đang nhận diện…"; timer = setInterval(tick, 1500);
  };
  const saved = localStorage.getItem("fa_code"); if (saved) login(saved);
}
