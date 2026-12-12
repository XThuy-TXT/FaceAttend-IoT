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
  /* Phiếu lương -> danh sách dòng [nhãn, giá trị]; dòng cuối là thực lĩnh. */
  function payslipRows(p, U) {
    if (!p) return [];
    return [
      ["Ngày công chuẩn", String(p.standard_days)],
      ["Ngày có mặt", String(p.days_present)],
      ["Phép có lương", String(p.paid_leave)],
      ["Nghỉ không lương", String(p.unpaid_leave)],
      ["Vắng không phép", String(p.absent)],
      ["Lương cơ bản", U.formatMoney(p.base_salary)],
      ["Phụ cấp", U.formatMoney(p.allowance)],
      ["Phạt đi muộn (" + p.late_minutes + " phút)", "-" + U.formatMoney(p.late_penalty)],
      ["Thực lĩnh", U.formatMoney(p.net_salary)],
    ];
  }
  /* Dòng lịch: "T2 14/12" + nội dung ca/nghỉ */
  function scheduleLine(d, U) {
    const wd = ["CN", "T2", "T3", "T4", "T5", "T6", "T7"][new Date(d.day + "T00:00:00").getDay()];
    const what = d.leave ? "Nghỉ: " + U.leaveTypeLabel(d.leave) : d.weekend ? "Nghỉ cuối tuần" : d.shift;
    return { label: wd + " " + U.formatDateVi(d.day).slice(0, 5), what, tone: d.leave ? "warn" : d.weekend ? "muted" : "ok" };
  }
  return { todayView, normalizeCode, payslipRows, scheduleLine };
})();
if (typeof module === "object" && module.exports) module.exports = MobileLogic;

if (typeof document !== "undefined") {
  const U = window.FAUtils, $ = (s) => document.querySelector(s);
  let TOKEN = localStorage.getItem("fa_token") || "", me = null, stream = null, timer = null;
  const api = async (p, o = {}) => {
    o.headers = Object.assign({}, o.headers || {}, TOKEN ? { Authorization: "Bearer " + TOKEN } : {});
    const r = await fetch("/api" + p, o); const j = await r.json();
    if (r.status === 401 && !p.startsWith("/auth/")) { logout(); }
    if (!r.ok) throw new Error(j.detail || r.statusText); return j;
  };
  const post = (p, d) => api(p, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(d) });
  const show = (el, tone, text) => { el.className = "msg " + tone; el.textContent = text; };

  function logout() { TOKEN = ""; localStorage.removeItem("fa_token"); $("#home").classList.add("hidden"); $("#login").classList.remove("hidden"); }
  async function login() {
    try {
      const r = await post("/auth/login", { username: MobileLogic.normalizeCode($("#code").value), password: $("#pw").value });
      TOKEN = r.token; localStorage.setItem("fa_token", TOKEN); $("#pw").value = "";
      await start();
      if (r.user.must_change) { tab("sched"); show($("#sec-msg"), "warn", "Bạn đang dùng mật khẩu mặc định, hãy đổi ngay."); }
    } catch (e) { $("#login-err").textContent = e.message; $("#login-err").classList.remove("hidden"); }
  }
  async function start() {
    const info = await api("/me");
    if (!info.employee) throw new Error("Tài khoản quản trị: hãy dùng trang Web quản trị");
    me = info;
    $("#login").classList.add("hidden"); $("#home").classList.remove("hidden");
    $("#hello").textContent = "Xin chào, " + me.employee.name;
    $("#sub").textContent = me.employee.code + " · " + (me.employee.department || "") + " · " + U.roleLabel(me.user.role);
    $("#shift-today").textContent = me.on_leave_today ? "Hôm nay: đang nghỉ phép" : "Ca hôm nay: " + me.shift_today;
    refresh();
  }
  function tab(name) {
    document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === name));
    document.querySelectorAll("[data-pane]").forEach((p) => p.classList.toggle("hidden", p.dataset.pane !== name));
    ({ today: refresh, leave: loadLeaves, pay: loadPay, sched: loadSched }[name])();
  }
  document.querySelectorAll(".tabs button").forEach((b) => (b.onclick = () => tab(b.dataset.tab)));

  async function refresh() {
    const today = U.isoDate(new Date()), from = new Date(); from.setDate(from.getDate() - 14);
    const recs = await api(`/me/attendance?day_from=${U.isoDate(from)}&limit=500`);
    const v = MobileLogic.todayView(recs, today, U);
    $("#today-in").textContent = v.big; $("#today-detail").textContent = v.detail;
    $("#today-badge").textContent = v.badge; $("#today-badge").className = "badge " + v.tone;
    $("#history").innerHTML = U.groupByDay(recs).map((g) => `<li class="row"><div><b>${U.formatDateVi(g.day)}</b><div class="muted">${U.formatTime(g.in) || "–"} → ${U.formatTime(g.out) || "–"} · ${U.workHours(g.in, g.out)} giờ</div></div>
      <span class="badge ${U.statusClass(g.status)}">${U.statusLabel(g.status)}</span></li>`).join("") || '<li class="muted">Chưa có dữ liệu</li>';
    const rep = (await api("/me/monthly")) || {};
    $("#m-days").textContent = rep.days_present ?? 0; $("#m-late").textContent = rep.late_count ?? 0; $("#m-leave").textContent = rep.leave_days ?? 0;
  }

  async function loadLeaves() {
    const sel = $("#lv-type");
    if (!sel.options.length) sel.innerHTML = U.LEAVE_TYPES.map((t) => `<option value="${t}">${U.leaveTypeLabel(t)}</option>`).join("");
    const r = await api("/me/leaves");
    $("#lv-remain").textContent = r.balance.remaining;
    $("#lv-detail").innerHTML = `Được ${r.balance.quota} ngày<br>Đã dùng ${r.balance.used} · Chờ ${r.balance.pending}`;
    $("#lv-list").innerHTML = r.items.map((l) => `<li class="row"><div><b>${U.leaveTypeLabel(l.type)}</b> · ${l.days} ngày
      <div class="muted">${U.formatDateVi(l.day_from)} → ${U.formatDateVi(l.day_to)}${l.note ? " · " + U.escapeHtml(l.note) : ""}</div></div>
      <div style="text-align:right"><span class="badge ${U.leaveStatusClass(l.status)}">${U.leaveStatusLabel(l.status)}</span>
      ${l.status === "PENDING" ? `<div><a href="#" data-cancel="${l.id}" class="muted">Huỷ đơn</a></div>` : ""}</div></li>`).join("") || '<li class="muted">Chưa có đơn</li>';
  }
  const countDays = () => { const n = U.weekdaysBetween($("#lv-from").value, $("#lv-to").value); $("#lv-count").textContent = n ? n + " ngày làm việc" : ""; };
  $("#lv-from").onchange = countDays; $("#lv-to").onchange = countDays;
  $("#btn-lv").onclick = async () => {
    const d = { type: $("#lv-type").value, day_from: $("#lv-from").value, day_to: $("#lv-to").value, reason: $("#lv-reason").value };
    const errs = U.validateLeave(d, U.isoDate(new Date()));
    if (Object.keys(errs).length) return show($("#lv-msg"), "err", Object.values(errs)[0]);
    try { await post("/me/leaves", d); show($("#lv-msg"), "ok", "Đã gửi đơn, chờ duyệt"); $("#lv-reason").value = ""; loadLeaves(); }
    catch (e) { show($("#lv-msg"), "err", e.message); }
  };
  $("#lv-list").addEventListener("click", async (e) => {
    if (!e.target.dataset.cancel) return; e.preventDefault();
    await api(`/me/leaves/${e.target.dataset.cancel}/cancel`, { method: "POST" }); loadLeaves();
  });

  async function loadPay() {
    if (!$("#pay-month").value) $("#pay-month").value = U.isoDate(new Date()).slice(0, 7);
    const rows = MobileLogic.payslipRows(await api("/me/payslip?month=" + $("#pay-month").value), U);
    $("#slip").innerHTML = rows.map(([k, v], i) => `<li class="row ${i === rows.length - 1 ? "total" : ""}"><span>${k}</span><span>${v}</span></li>`).join("") || '<li class="muted">Chưa có</li>';
  }
  $("#pay-month").onchange = loadPay;

  async function loadSched() {
    const days = await api("/me/schedule?days=14");
    $("#sched").innerHTML = days.map((d) => { const x = MobileLogic.scheduleLine(d, U);
      return `<li class="row"><b>${x.label}</b><span class="badge ${x.tone}">${U.escapeHtml(x.what)}</span></li>`; }).join("");
  }
  $("#btn-pw").onclick = async () => {
    try { await post("/auth/change-password", { old_password: $("#pw-old").value, new_password: $("#pw-new").value });
      show($("#sec-msg"), "ok", "Đã đổi mật khẩu"); $("#pw-old").value = $("#pw-new").value = ""; }
    catch (e) { show($("#sec-msg"), "err", e.message); }
  };
  $("#btn-pin").onclick = async () => {
    const pin = $("#pin").value, err = U.validatePin(pin);
    if (err) return show($("#sec-msg"), "err", err);
    try { await api(`/employees/${me.employee.id}/pin`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ pin }) });
      show($("#sec-msg"), "ok", "Đã đặt PIN mở cửa"); $("#pin").value = ""; }
    catch (e) { show($("#sec-msg"), "err", e.message); }
  };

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
      show($("#cam-msg"), m.tone, m.text);
      if (res.not_you) show($("#cam-msg"), "warn", "Khuôn mặt là " + res.employee.name + ", không phải bạn – không ghi công.");
      if (res.recognized && !res.not_you) { stop(); refresh(); }
    } catch (e) { show($("#cam-msg"), "err", e.message); }
  }
  $("#btn-login").onclick = login;
  $("#pw").addEventListener("keydown", (e) => e.key === "Enter" && login());
  $("#btn-logout").onclick = () => { stop(); logout(); };
  $("#btn-cam").onclick = async () => {
    if (stream) return stop();
    $("#cam-msg").classList.remove("hidden");
    try { stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "user" } }); }
    catch (e) { show($("#cam-msg"), "err", "Không mở được camera (điện thoại cần HTTPS hoặc localhost): " + e.message); return; }
    $("#video").srcObject = stream; $("#video").classList.remove("hidden"); $("#btn-cam").textContent = "Huỷ";
    show($("#cam-msg"), "info", "Đang nhận diện…"); timer = setInterval(tick, 1500);
  };
  if (TOKEN) start().catch(logout);
}
