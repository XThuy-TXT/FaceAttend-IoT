/* Web quản trị FaceAttend-IoT (vanilla JS, không cần build). */
const U = window.FAUtils;
const API = (window.FA_API_BASE || "") + "/api";
const $ = (s) => document.querySelector(s);

/* ---------- đăng nhập ---------- */
let TOKEN = localStorage.getItem("fa_token") || "", ME = null;
async function api(path, opts = {}) {
  opts.headers = Object.assign({}, opts.headers || {}, TOKEN ? { Authorization: "Bearer " + TOKEN } : {});
  const r = await fetch(API + path, opts);
  if (r.status === 401 && !path.startsWith("/auth/")) { showLogin(); throw new Error("Phiên đăng nhập hết hạn"); }
  const isJson = (r.headers.get("content-type") || "").includes("json");
  const body = isJson ? await r.json() : await r.text();
  if (!r.ok) throw new Error((body && body.detail) || r.statusText);
  return body;
}
function toast(msg) {
  const t = $("#toast"); t.textContent = msg; t.classList.add("show");
  clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove("show"), 2600);
}
const jsonOpts = (method, data) => ({ method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
async function download(path, filename) {
  const r = await fetch(API + path, { headers: { Authorization: "Bearer " + TOKEN } });
  if (!r.ok) return toast("Lỗi tải file");
  const a = document.createElement("a"); a.href = URL.createObjectURL(await r.blob()); a.download = filename; a.click();
}
const badge = (s) => `<span class="badge ${U.statusClass(s)}">${U.statusLabel(s)}</span>`;

/* ---------- điều hướng ---------- */
const loaders = {};
function go(view) {
  document.querySelectorAll("aside button[data-view]").forEach((x) => x.classList.toggle("active", x.dataset.view === view));
  document.querySelectorAll("main > section").forEach((s) => s.classList.add("hidden"));
  $("#view-" + view).classList.remove("hidden");
  if (view !== "kiosk") stopKiosk();
  Promise.resolve((loaders[view] || (() => {}))()).catch((e) => toast("Lỗi: " + e.message));
}
document.querySelectorAll("aside button[data-view]").forEach((b) => b.addEventListener("click", () => go(b.dataset.view)));

function showLogin() {
  TOKEN = ""; localStorage.removeItem("fa_token");
  if (!$("#login-dialog").open) $("#login-dialog").showModal();
}
$("#login-dialog").addEventListener("cancel", (e) => e.preventDefault()); // không cho đóng bằng Esc
async function doLogin() {
  const f = $("#login-form");
  try {
    const r = await api("/auth/login", jsonOpts("POST", { username: f.username.value.trim(), password: f.password.value }));
    TOKEN = r.token; localStorage.setItem("fa_token", TOKEN); f.password.value = "";
    $("#login-dialog").close(); $("#login-err").classList.add("hidden");
    await afterLogin();
    if (r.user.must_change) toast("Bạn đang dùng mật khẩu mặc định – hãy đổi ở 'Trang của tôi'");
  } catch (e) { $("#login-err").textContent = e.message; $("#login-err").classList.remove("hidden"); }
}
$("#login-btn").onclick = doLogin;
$("#login-form").addEventListener("keydown", (e) => { if (e.key === "Enter") doLogin(); });
$("#btn-logout").onclick = () => { ME = null; $("#ai-panel").classList.add("hidden"); $("#ai-fab").classList.add("hidden"); showLogin(); };

async function afterLogin() {
  const me = await api("/me");
  ME = me;
  const role = me.user.role;
  document.body.className = "role-" + role;
  document.querySelectorAll("aside button[data-view]").forEach((b) => b.classList.toggle("hidden", !U.canSee(role, b.dataset.view)));
  $("#whoami").innerHTML = `<strong style="color:#fff">${U.escapeHtml(me.user.employee_name || me.user.username)}</strong><br>${U.roleLabel(role)}` +
    (me.user.department ? " · " + U.escapeHtml(me.user.department) : "");
  go(U.viewsFor(role)[0]);
  if (role !== "EMPLOYEE") refreshLeaveCount();
  aiReset();
}
async function refreshLeaveCount() {
  const n = (await api("/leaves?status=PENDING")).length;
  $("#leave-count").textContent = n; $("#leave-count").style.display = n ? "" : "none";
}

/* ---------- tổng quan ---------- */
loaders.dashboard = async () => {
  const today = U.isoDate(new Date());
  $("#today-label").textContent = "Ngày " + U.formatDateVi(today);
  try {
    const s = await api("/reports/daily?day=" + today);
    $("#st-total").textContent = s.total_employees; $("#st-present").textContent = s.present;
    $("#st-late").textContent = s.late; $("#st-absent").textContent = s.absent; $("#st-leave").textContent = s.on_leave || 0;
    const recs = await api("/attendance?limit=12");
    $("#recent-body").innerHTML = recs.map((r) => `<tr><td>${U.formatDateVi(r.day)} ${U.formatTime(r.ts)}</td>
      <td>${U.escapeHtml(r.name)} <span class="pill">${U.escapeHtml(r.code)}</span></td><td>${U.kindLabel(r.kind)}</td>
      <td>${badge(r.status)}</td><td class="mono">${U.escapeHtml(r.device_id)}</td><td class="num">${(+r.score).toFixed(2)}</td></tr>`).join("")
      || `<tr><td colspan="6" class="sub">Chưa có dữ liệu</td></tr>`;
  } catch (e) { toast("Lỗi: " + e.message); }
};
$("#btn-refresh").onclick = loaders.dashboard;

/* ---------- nhân viên ---------- */
let employees = [];
let shifts = [];
const shiftName = (id) => { const x = shifts.find((s) => s.id === id); return x ? x.name : "Mặc định"; };
async function loadShifts() { shifts = await api("/shifts"); return shifts; }
loaders.employees = async () => {
  await loadShifts();
  employees = await api("/employees?q=" + encodeURIComponent($("#emp-search").value || ""));
  $("#emp-body").innerHTML = employees.map((e) => `<tr>
    <td class="mono">${U.escapeHtml(e.code)}</td><td>${U.escapeHtml(e.name)}</td><td>${U.escapeHtml(e.department)}</td>
    <td>${U.escapeHtml(e.position)}</td><td>${U.contractLabel(e.contract_type)}</td><td>${U.escapeHtml(shiftName(e.shift_id))}</td>
    <td class="mono">${U.escapeHtml(e.rfid_uid || "–")}</td><td class="num">${e.faces ? e.faces : '<span class="badge warn">0</span>'}</td>
    <td>${e.active ? '<span class="badge ok">Đang làm</span>' : '<span class="badge muted">Nghỉ</span>'}</td>
    <td style="text-align:right;white-space:nowrap"><button class="btn sm" data-face="${e.id}">Khuôn mặt</button>
      <button class="btn sm admin-only" data-edit="${e.id}">Sửa</button> <button class="btn sm danger admin-only" data-del="${e.id}">Xoá</button></td></tr>`).join("")
    || `<tr><td colspan="10" class="sub">Chưa có nhân viên</td></tr>`;
};
$("#emp-search").addEventListener("input", () => { clearTimeout(loaders._s); loaders._s = setTimeout(loaders.employees, 250); });

let editingId = null;
const EMP_KEYS = ["code", "name", "department", "position", "email", "phone", "active", "hire_date", "contract_type",
  "shift_id", "base_salary", "allowance", "annual_leave_days", "rfid_uid"];
const EMP_DEFAULT = { active: "1", contract_type: "OFFICIAL", base_salary: 0, allowance: 0, annual_leave_days: 12, shift_id: "" };
async function openEmpDialog(emp) {
  editingId = emp ? emp.id : null;
  $("#emp-dialog-title").textContent = emp ? "Sửa nhân viên" : "Thêm nhân viên";
  const f = $("#emp-form");
  f.contract_type.innerHTML = U.CONTRACT_TYPES.map((c) => `<option value="${c}">${U.contractLabel(c)}</option>`).join("");
  f.shift_id.innerHTML = '<option value="">Mặc định công ty</option>' + shifts.map((s) => `<option value="${s.id}">${U.escapeHtml(s.name)} (${s.start}–${s.end})</option>`).join("");
  for (const k of EMP_KEYS) f[k].value = emp ? (emp[k] == null ? "" : emp[k]) : (EMP_DEFAULT[k] != null ? EMP_DEFAULT[k] : "");
  document.querySelectorAll("[data-err]").forEach((x) => (x.textContent = ""));
  $("#emp-account").classList.toggle("hidden", !emp || ME.user.role !== "ADMIN");
  if (emp && ME.user.role === "ADMIN") {
    const full = await api("/employees/" + emp.id);
    const acc = full.account || {};
    $("#emp-account-info").textContent = `Tài khoản: ${acc.username || "–"} · ${U.roleLabel(acc.role)} · PIN: ${full.has_pin ? "đã đặt" : "chưa"} · Phép còn ${full.leave_balance.remaining}`;
    $("#emp-role").value = acc.role || "EMPLOYEE";
  }
  $("#emp-dialog").showModal();
}
$("#emp-role-save").onclick = async () => { await api(`/employees/${editingId}/role`, jsonOpts("PUT", { role: $("#emp-role").value })); toast("Đã đổi quyền"); };
$("#emp-resetpw").onclick = async () => { if (!confirm("Đặt lại mật khẩu về 123456?")) return; await api(`/employees/${editingId}/reset-password`, { method: "POST" }); toast("Mật khẩu mới: 123456"); };
async function askPin(empId) {
  const pin = prompt("PIN mở cửa mới (4–8 chữ số):"); if (pin == null) return;
  const err = U.validatePin(pin); if (err) return toast(err);
  await api(`/employees/${empId}/pin`, jsonOpts("PUT", { pin })); toast("Đã đặt PIN");
}
$("#emp-pin").onclick = () => askPin(editingId);
$("#btn-add-emp").onclick = () => openEmpDialog(null);
$("#emp-cancel").onclick = () => $("#emp-dialog").close();
$("#emp-save").onclick = async () => {
  const f = $("#emp-form");
  const data = Object.fromEntries(new FormData(f).entries());
  data.active = +data.active;
  for (const k of ["base_salary", "allowance"]) data[k] = +data[k] || 0;
  data.annual_leave_days = data.annual_leave_days === "" ? 12 : +data.annual_leave_days;
  data.shift_id = data.shift_id ? +data.shift_id : null;
  const errs = U.validateEmployee(data);
  if (data.rfid_uid) data.rfid_uid = U.normalizeUid(data.rfid_uid);
  document.querySelectorAll("[data-err]").forEach((x) => (x.textContent = errs[x.dataset.err] || ""));
  if (Object.keys(errs).length) return;
  try {
    await api(editingId ? "/employees/" + editingId : "/employees", jsonOpts(editingId ? "PUT" : "POST", data));
    $("#emp-dialog").close(); toast("Đã lưu nhân viên"); loaders.employees();
  } catch (e) { toast("Lỗi: " + e.message); }
};
$("#emp-body").addEventListener("click", async (ev) => {
  const t = ev.target;
  if (t.dataset.edit) openEmpDialog(employees.find((e) => e.id == t.dataset.edit));
  if (t.dataset.del && confirm("Xoá nhân viên này và toàn bộ dữ liệu chấm công?")) {
    await api("/employees/" + t.dataset.del, { method: "DELETE" }); toast("Đã xoá"); loaders.employees();
  }
  if (t.dataset.face) openFaceDialog(employees.find((e) => e.id == t.dataset.face));
});

/* ---------- đăng ký khuôn mặt ---------- */
let faceEmp = null, faceStream = null;
async function startCam(video) {
  const s = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480 }, audio: false });
  video.srcObject = s; return s;
}
function grab(video) {
  const c = document.createElement("canvas");
  c.width = video.videoWidth || 640; c.height = video.videoHeight || 480;
  c.getContext("2d").drawImage(video, 0, 0, c.width, c.height);
  return new Promise((res) => c.toBlob(res, "image/jpeg", 0.85));
}
async function uploadFace(blob) {
  const fd = new FormData(); fd.append("image", blob, "face.jpg");
  try {
    const r = await api(`/employees/${faceEmp.id}/faces`, { method: "POST", body: fd });
    $("#face-result").className = "result ok";
    $("#face-result").textContent = `Đã đăng ký ảnh thứ ${r.faces} (độ sáng ${r.quality.brightness}, mặt ${r.quality.face_px}px)`;
  } catch (e) { $("#face-result").className = "result err"; $("#face-result").textContent = e.message; }
}
async function openFaceDialog(emp) {
  faceEmp = emp; $("#face-emp-name").textContent = emp.name; $("#face-dialog").showModal();
  try { faceStream = await startCam($("#face-video")); } catch (e) { $("#face-result").textContent = "Không mở được camera: " + e.message + " (vẫn có thể tải ảnh lên)"; }
}
$("#face-capture").onclick = async () => uploadFace(await grab($("#face-video")));
$("#face-file").onchange = async (e) => { for (const f of e.target.files) await uploadFace(f); e.target.value = ""; };
$("#face-clear").onclick = async () => { if (!confirm("Xoá mọi ảnh mặt đã đăng ký?")) return; await api(`/employees/${faceEmp.id}/faces`, { method: "DELETE" }); $("#face-result").textContent = "Đã xoá ảnh mặt"; };
$("#face-close").onclick = () => { $("#face-dialog").close(); };
$("#face-dialog").addEventListener("close", () => { if (faceStream) faceStream.getTracks().forEach((t) => t.stop()); faceStream = null; loaders.employees(); });

/* ---------- bảng chấm công ---------- */
loaders.attendance = async () => {
  if (!$("#att-from").value) {
    const d = new Date(); $("#att-to").value = U.isoDate(d); d.setDate(d.getDate() - 14); $("#att-from").value = U.isoDate(d);
  }
  const emps = await api("/employees");
  const sel = $("#att-emp"), cur = sel.value;
  sel.innerHTML = '<option value="">Tất cả</option>' + emps.map((e) => `<option value="${e.id}">${U.escapeHtml(e.code + " – " + e.name)}</option>`).join("");
  sel.value = cur;
  const q = `day_from=${$("#att-from").value}&day_to=${$("#att-to").value}` + (sel.value ? "&employee_id=" + sel.value : "");
  $("#btn-export").onclick = (ev) => { ev.preventDefault(); download("/attendance/export.csv?" + q, "chamcong.csv"); };
  const rows = U.groupByDay(await api("/attendance?limit=5000&" + q));
  $("#att-body").innerHTML = rows.map((g) => `<tr><td>${U.formatDateVi(g.day)}</td><td class="mono">${U.escapeHtml(g.code)}</td>
    <td>${U.escapeHtml(g.name)}</td><td>${U.formatTime(g.in) || "–"}</td><td>${U.formatTime(g.out) || "–"}</td>
    <td class="num">${U.workHours(g.in, g.out) || "–"}</td><td>${g.status ? badge(g.status) + (g.minutes_late ? ` <span class="sub">${g.minutes_late} phút</span>` : "") : ""}</td></tr>`).join("")
    || `<tr><td colspan="7" class="sub">Không có dữ liệu</td></tr>`;
};
$("#btn-att-filter").onclick = loaders.attendance;

/* ---------- báo cáo tháng ---------- */
loaders.report = async () => {
  if (!$("#rep-month").value) $("#rep-month").value = U.isoDate(new Date()).slice(0, 7);
  const rows = await api("/reports/monthly?month=" + $("#rep-month").value);
  $("#rep-body").innerHTML = rows.map((r) => `<tr><td class="mono">${U.escapeHtml(r.code)}</td><td>${U.escapeHtml(r.name)}</td><td>${U.escapeHtml(r.department)}</td>
    <td class="num">${r.days_present}</td><td class="num">${r.leave_days || 0}</td><td class="num">${r.late_count}</td><td class="num">${r.late_minutes}</td><td class="num">${r.early_leave_count}</td></tr>`).join("");
};
$("#btn-rep").onclick = loaders.report;

/* ---------- kiosk webcam ---------- */
let kioskStream = null, kioskTimer = null, busy = false;
async function kioskTick() {
  if (busy) return; busy = true;
  try {
    const fd = new FormData(); fd.append("image", await grab($("#kiosk-video")), "frame.jpg");
    const res = await api(`/recognize?device_id=web-kiosk&record=${$("#kiosk-record").checked}`, { method: "POST", body: fd });
    const m = U.recognitionMessage(res);
    $("#kiosk-result").className = "result " + m.tone; $("#kiosk-result").textContent = m.text;
    $("#kiosk-raw").textContent = JSON.stringify(res, null, 2);
  } catch (e) { $("#kiosk-result").className = "result err"; $("#kiosk-result").textContent = e.message; }
  busy = false;
}
function stopKiosk() {
  clearInterval(kioskTimer); kioskTimer = null;
  if (kioskStream) kioskStream.getTracks().forEach((t) => t.stop()); kioskStream = null;
  $("#btn-kiosk").textContent = "Bật camera";
}
$("#btn-kiosk").onclick = async () => {
  if (kioskStream) return stopKiosk();
  try { kioskStream = await startCam($("#kiosk-video")); } catch (e) { $("#kiosk-result").textContent = "Không mở được camera: " + e.message; return; }
  $("#btn-kiosk").textContent = "Tắt camera"; kioskTimer = setInterval(kioskTick, 2000);
};

/* ---------- IoT ---------- */
loaders.iot = async () => {
  const s = await api("/iot/status");
  $("#iot-status").innerHTML = `<p><span class="pill ${s.mode === "connected" ? "on" : ""}">${s.mode}</span></p>
    <table><tr><td>Broker</td><td class="mono">${s.host || "(chưa cấu hình – chế độ offline)"}:${s.port}</td></tr>
    <tr><td>Topic</td><td class="mono">${s.topic}</td></tr><tr><td>Đã gửi</td><td>${s.sent}</td></tr><tr><td>Đang chờ gửi</td><td>${s.pending}</td></tr></table>`;
  const devs = await api("/devices");
  $("#dev-body").innerHTML = devs.map((d) => `<tr><td class="mono">${U.escapeHtml(d.id)}</td><td>${U.formatDateVi(d.last_seen)} ${U.formatTime(d.last_seen)}</td><td class="num">${d.frames}</td></tr>`).join("")
    || `<tr><td colspan="3" class="sub">Chưa có thiết bị gửi ảnh</td></tr>`;
  const ev = await api("/iot/events?limit=30");
  $("#iot-body").innerHTML = ev.map((e) => `<tr><td>${new Date(e.ts).toLocaleTimeString("vi-VN")}</td><td>${U.escapeHtml(e.type)}</td><td class="mono">${U.escapeHtml(JSON.stringify(e.data))}</td></tr>`).join("")
    || `<tr><td colspan="3" class="sub">Chưa có sự kiện</td></tr>`;
};

/* ---------- khởi động ---------- */
api("/health").then((h) => {
  $("#sysinfo").innerHTML = `Server v${h.version}<br>Mã máy att_codec: ${h.attcodec}<br>Mẫu mặt: ${h.faces_loaded}<br>IoT: ${h.iot}`;
}).catch(() => ($("#sysinfo").textContent = "Mất kết nối server"));
if (TOKEN) afterLogin().catch(() => showLogin()); else showLogin();

/* ======================= v2: QUẢN LÝ NHÂN VIÊN ======================= */
/* ---------- ca làm việc + lịch ---------- */
let editingShift = null;
loaders.shifts = async () => {
  await loadShifts();
  $("#shift-body").innerHTML = shifts.map((s) => `<tr><td>${U.escapeHtml(s.name)}</td><td class="mono">${s.start}–${s.end}</td><td class="num">${s.grace}'</td>
    <td style="text-align:right">${ME.user.role === "ADMIN" ? `<button class="btn sm" data-sedit="${s.id}">Sửa</button> <button class="btn sm danger" data-sdel="${s.id}">Xoá</button>` : ""}</td></tr>`).join("");
  if (!$("#sch-from").value) {
    const d = new Date(); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); $("#sch-from").value = U.isoDate(d); // thứ Hai
  }
  const rows = await api(`/schedule?day_from=${$("#sch-from").value}&days=7`);
  const days = rows.length ? rows[0].days.map((d) => d.day) : [];
  const wd = ["CN", "T2", "T3", "T4", "T5", "T6", "T7"];
  $("#sch-table").className = "sched";
  $("#sch-table").innerHTML = `<thead><tr><th>Nhân viên</th>${days.map((d) => `<th>${wd[new Date(d + "T00:00").getDay()]} ${U.formatDateVi(d).slice(0, 5)}</th>`).join("")}</tr></thead><tbody>` +
    rows.map((r) => `<tr><td>${U.escapeHtml(r.name)} <span class="pill">${U.escapeHtml(r.code)}</span></td>` + r.days.map((d) => {
      const cls = d.leave ? "leave" : d.weekend ? "off" : "";
      const txt = d.leave ? U.leaveTypeLabel(d.leave) : d.weekend ? "Nghỉ" : U.escapeHtml(d.shift);
      return `<td class="cell ${cls}" data-emp="${r.employee_id}" data-day="${d.day}" title="${d.override ? "Đã đổi ca" : ""}">${txt}${d.override ? " ✱" : ""}</td>`;
    }).join("") + "</tr>").join("") + "</tbody>";
};
$("#btn-sch").onclick = loaders.shifts;
$("#sch-table").addEventListener("click", async (ev) => {
  const td = ev.target.closest("td.cell"); if (!td) return;
  const opts = shifts.map((s, i) => `${i + 1}. ${s.name} (${s.start}–${s.end})`).join("\n");
  const ans = prompt(`Đổi ca ngày ${U.formatDateVi(td.dataset.day)}:\n${opts}\n0. Bỏ đổi ca (về ca mặc định)`, "1");
  if (ans == null) return;
  const i = parseInt(ans, 10);
  if (isNaN(i) || i < 0 || i > shifts.length) return toast("Số không hợp lệ");
  await api("/schedule/override", jsonOpts("PUT", { employee_id: +td.dataset.emp, day: td.dataset.day, shift_id: i ? shifts[i - 1].id : null }));
  toast("Đã cập nhật lịch"); loaders.shifts();
});
function openShift(s) {
  editingShift = s ? s.id : null; const f = $("#shift-form");
  f.name.value = s ? s.name : ""; f.start.value = s ? s.start : "08:00"; f.end.value = s ? s.end : "17:00"; f.grace.value = s ? s.grace : 10;
  $("#shift-dialog").showModal();
}
$("#btn-add-shift").onclick = () => openShift(null);
$("#shift-body").addEventListener("click", async (ev) => {
  const t = ev.target;
  if (t.dataset.sedit) openShift(shifts.find((s) => s.id == t.dataset.sedit));
  if (t.dataset.sdel && confirm("Xoá ca này? Nhân viên đang dùng sẽ về ca mặc định.")) {
    await api("/shifts/" + t.dataset.sdel, { method: "DELETE" }); loaders.shifts();
  }
});
$("#shift-save").onclick = async () => {
  const f = $("#shift-form");
  const d = { name: f.name.value.trim(), start: f.start.value, end: f.end.value, grace: +f.grace.value || 0 };
  try {
    await api(editingShift ? "/shifts/" + editingShift : "/shifts", jsonOpts(editingShift ? "PUT" : "POST", d));
    $("#shift-dialog").close(); toast("Đã lưu ca"); loaders.shifts();
  } catch (e) { toast("Lỗi: " + e.message); }
};

/* ---------- duyệt nghỉ phép ---------- */
loaders.leaves = async () => {
  const st = $("#lv-status").value;
  const rows = await api("/leaves" + (st ? "?status=" + st : ""));
  $("#lv-body").innerHTML = rows.map((l) => `<tr><td>${U.escapeHtml(l.name)} <span class="pill">${U.escapeHtml(l.code)}</span></td>
    <td>${U.leaveTypeLabel(l.type)}</td><td>${U.formatDateVi(l.day_from)}</td><td>${U.formatDateVi(l.day_to)}</td><td class="num">${l.days}</td>
    <td>${U.escapeHtml(l.reason)}</td><td><span class="badge ${U.leaveStatusClass(l.status)}">${U.leaveStatusLabel(l.status)}</span>
    ${l.note ? `<div class="sub" style="margin:0">${U.escapeHtml(l.note)}</div>` : ""}</td>
    <td style="text-align:right;white-space:nowrap">${l.status === "PENDING" ? `<button class="btn sm primary" data-ok="${l.id}">Duyệt</button> <button class="btn sm danger" data-no="${l.id}">Từ chối</button>` : ""}</td></tr>`).join("")
    || `<tr><td colspan="8" class="sub">Không có đơn</td></tr>`;
  refreshLeaveCount();
};
$("#lv-status").onchange = loaders.leaves;
$("#lv-body").addEventListener("click", async (ev) => {
  const id = ev.target.dataset.ok || ev.target.dataset.no; if (!id) return;
  const approve = !!ev.target.dataset.ok;
  const note = approve ? "" : prompt("Lý do từ chối:", "") ;
  if (!approve && note == null) return;
  try { await api(`/leaves/${id}/decide`, jsonOpts("POST", { approve, note: note || "" })); toast(approve ? "Đã duyệt" : "Đã từ chối"); loaders.leaves(); }
  catch (e) { toast("Lỗi: " + e.message); }
});

/* ---------- bảng lương ---------- */
loaders.payroll = async () => {
  if (!$("#pay-month").value) $("#pay-month").value = U.isoDate(new Date()).slice(0, 7);
  const rows = await api("/payroll?month=" + $("#pay-month").value);
  const M = U.formatMoney;
  $("#pay-body").innerHTML = rows.map((r) => `<tr><td class="mono">${U.escapeHtml(r.code)}</td><td>${U.escapeHtml(r.name)}</td><td>${U.escapeHtml(r.department)}</td>
    <td class="num">${r.standard_days}</td><td class="num">${r.days_present}</td><td class="num">${r.paid_leave}</td><td class="num">${r.unpaid_leave}</td>
    <td class="num">${r.absent}</td><td class="num">${r.late_minutes}</td><td class="num">${M(r.base_salary)}</td><td class="num">${M(r.allowance)}</td>
    <td class="num">${r.late_penalty ? "-" + M(r.late_penalty) : "0 ₫"}</td><td class="num"><strong>${M(r.net_salary)}</strong></td></tr>`).join("")
    || `<tr><td colspan="13" class="sub">Không có dữ liệu</td></tr>`;
  $("#pay-total").textContent = M(rows.reduce((a, r) => a + r.net_salary, 0));
};
$("#btn-pay").onclick = loaders.payroll;
$("#btn-pay-csv").onclick = () => download("/payroll/export.csv?month=" + $("#pay-month").value, `bangluong-${$("#pay-month").value}.csv`);

/* ---------- khu vực + nhật ký ra vào ---------- */
let zones = [], editingZone = null;
loaders.access = async () => {
  zones = await api("/zones");
  const emps = await api("/employees");
  const nameOf = (id) => (emps.find((e) => e.id === id) || {}).code || "#" + id;
  $("#zone-body").innerHTML = zones.map((z) => {
    const req = ["RFID", z.require_pin && "PIN", z.require_face && "Khuôn mặt", z.only_in_shift && "trong ca"].filter(Boolean).join(" + ");
    return `<tr><td>${U.escapeHtml(z.name)} ${z.is_entrance ? '<span class="badge ok">chấm công</span>' : ""}</td><td class="mono">${U.escapeHtml(z.device_id)}</td>
      <td class="mono">${U.escapeHtml(z.camera_id || "–")}</td><td>${req}</td><td>${z.all_staff ? "Tất cả" : z.employee_ids.map(nameOf).join(", ") || "<span class='sub'>chưa ai</span>"}</td>
      <td style="text-align:right">${ME.user.role === "ADMIN" ? `<button class="btn sm" data-zedit="${z.id}">Sửa</button> <button class="btn sm danger" data-zdel="${z.id}">Xoá</button>` : ""}</td></tr>`;
  }).join("");
  $("#zone-emps").innerHTML = emps.map((e) => `<option value="${e.id}">${U.escapeHtml(e.code + " – " + e.name)}</option>`).join("");
  await loadLogs();
};
async function loadLogs() {
  const logs = await api("/access/logs?limit=100");
  $("#log-body").innerHTML = logs.map((l) => `<tr><td>${U.formatDateVi(l.ts)} ${l.ts.slice(11, 19)}</td><td>${U.escapeHtml(l.zone || l.device_id)}</td>
    <td>${l.name ? U.escapeHtml(l.name) + ` <span class="pill">${U.escapeHtml(l.code)}</span>` : '<span class="sub">?</span>'}</td>
    <td class="mono">${U.escapeHtml(l.uid || "–")}</td><td>${U.escapeHtml(l.method || "")}</td>
    <td><span class="badge ${U.accessClass(l.result)}">${U.accessLabel(l.result)}</span></td><td class="sub" style="margin:0">${U.escapeHtml(l.reason || "")}</td></tr>`).join("")
    || `<tr><td colspan="7" class="sub">Chưa có lượt quẹt thẻ</td></tr>`;
}
$("#btn-logs").onclick = loadLogs;
function openZone(z) {
  editingZone = z ? z.id : null; const f = $("#zone-form");
  for (const k of ["name", "device_id", "camera_id"]) f[k].value = z ? z[k] || "" : "";
  for (const k of ["is_entrance", "all_staff", "require_pin", "require_face", "only_in_shift"]) f[k].checked = z ? !!z[k] : false;
  [...$("#zone-emps").options].forEach((o) => (o.selected = !!z && z.employee_ids.includes(+o.value)));
  $("#zone-dialog").showModal();
}
$("#btn-add-zone").onclick = () => openZone(null);
$("#zone-body").addEventListener("click", async (ev) => {
  const t = ev.target;
  if (t.dataset.zedit) openZone(zones.find((z) => z.id == t.dataset.zedit));
  if (t.dataset.zdel && confirm("Xoá khu vực này?")) { await api("/zones/" + t.dataset.zdel, { method: "DELETE" }); loaders.access(); }
});
$("#zone-save").onclick = async () => {
  const f = $("#zone-form"), d = {};
  for (const k of ["name", "device_id", "camera_id"]) d[k] = f[k].value.trim();
  for (const k of ["is_entrance", "all_staff", "require_pin", "require_face", "only_in_shift"]) d[k] = f[k].checked ? 1 : 0;
  d.employee_ids = [...$("#zone-emps").selectedOptions].map((o) => +o.value);
  try { await api(editingZone ? "/zones/" + editingZone : "/zones", jsonOpts(editingZone ? "PUT" : "POST", d)); $("#zone-dialog").close(); loaders.access(); }
  catch (e) { toast("Lỗi: " + e.message); }
};

/* ---------- trang của tôi ---------- */
loaders.me = async () => {
  const me = (ME = await api("/me"));
  if (!me.employee) {
    $("#me-sub").textContent = "Tài khoản quản trị không gắn với nhân viên – chỉ đổi mật khẩu ở đây.";
    ["#me-shift", "#me-leave", "#me-days", "#me-late"].forEach((x) => ($(x).textContent = "–"));
    return;
  }
  const e = me.employee;
  $("#me-sub").textContent = `${e.name} · ${e.code} · ${e.department || ""} · ${U.contractLabel(e.contract_type)}` + (me.on_leave_today ? " · Hôm nay đang nghỉ phép" : "");
  $("#me-shift").textContent = me.shift_today; $("#me-leave").textContent = me.leave_balance.remaining;
  const mon = await api("/me/monthly");
  $("#me-days").textContent = mon ? mon.days_present : 0; $("#me-late").textContent = mon ? mon.late_minutes : 0;
  const f = $("#leave-form");
  if (!f.type.options.length) f.type.innerHTML = U.LEAVE_TYPES.map((t) => `<option value="${t}">${U.leaveTypeLabel(t)}</option>`).join("");
  const lv = await api("/me/leaves");
  $("#my-leaves").innerHTML = lv.items.map((l) => `<tr><td>${U.leaveTypeLabel(l.type)}</td><td>${U.formatDateVi(l.day_from)}</td><td>${U.formatDateVi(l.day_to)}</td>
    <td class="num">${l.days}</td><td><span class="badge ${U.leaveStatusClass(l.status)}">${U.leaveStatusLabel(l.status)}</span></td>
    <td>${l.status === "PENDING" ? `<button class="btn sm" data-cancel="${l.id}">Huỷ</button>` : ""}</td></tr>`).join("")
    || `<tr><td colspan="6" class="sub">Chưa có đơn</td></tr>`;
  if (!$("#slip-month").value) $("#slip-month").value = U.isoDate(new Date()).slice(0, 7);
  await loadSlip();
  const sch = await api("/me/schedule?days=7");
  $("#my-sched").innerHTML = sch.map((d) => `${U.formatDateVi(d.day).slice(0, 5)}: <strong>${d.leave ? U.leaveTypeLabel(d.leave) : d.weekend ? "Nghỉ" : U.escapeHtml(d.shift)}</strong>`).join(" · ");
};
async function loadSlip() {
  const p = await api("/me/payslip?month=" + $("#slip-month").value);
  const M = U.formatMoney;
  $("#slip").innerHTML = p ? [
    ["Ngày công chuẩn", p.standard_days], ["Ngày có mặt", p.days_present], ["Phép có lương", p.paid_leave],
    ["Nghỉ không lương", p.unpaid_leave], ["Vắng", p.absent], ["Lương cơ bản", M(p.base_salary)], ["Lương 1 ngày", M(p.daily_rate)],
    ["Phụ cấp", M(p.allowance)], [`Phạt đi muộn (${p.late_minutes} phút)`, "-" + M(p.late_penalty)],
  ].map(([k, v]) => `<tr><td>${k}</td><td>${v}</td></tr>`).join("") + `<tr class="total"><td>Thực lĩnh</td><td>${M(p.net_salary)}</td></tr>` : "<tr><td class='sub'>Chưa có</td></tr>";
}
$("#slip-month").onchange = loadSlip;
$("#leave-form").addEventListener("change", () => {
  const f = $("#leave-form"); const n = U.weekdaysBetween(f.day_from.value, f.day_to.value);
  $("#leave-days").textContent = n ? `${n} ngày làm việc` : "";
});
$("#btn-leave").onclick = async () => {
  const d = Object.fromEntries(new FormData($("#leave-form")).entries());
  const errs = U.validateLeave(d, U.isoDate(new Date()));
  document.querySelectorAll("[data-lerr]").forEach((x) => (x.textContent = errs[x.dataset.lerr] || ""));
  if (Object.keys(errs).length) return;
  try { await api("/me/leaves", jsonOpts("POST", d)); toast("Đã gửi đơn, chờ trưởng phòng duyệt"); $("#leave-form").reset(); loaders.me(); }
  catch (e) { toast("Lỗi: " + e.message); }
};
$("#my-leaves").addEventListener("click", async (ev) => {
  if (!ev.target.dataset.cancel) return;
  await api(`/me/leaves/${ev.target.dataset.cancel}/cancel`, { method: "POST" }); loaders.me();
});
$("#btn-chpw").onclick = async () => {
  const old = prompt("Mật khẩu hiện tại:"); if (old == null) return;
  const nw = prompt("Mật khẩu mới (ít nhất 6 ký tự):"); if (nw == null) return;
  try { await api("/auth/change-password", jsonOpts("POST", { old_password: old, new_password: nw })); toast("Đã đổi mật khẩu"); }
  catch (e) { toast("Lỗi: " + e.message); }
};
$("#btn-mypin").onclick = () => { if (ME && ME.employee) askPin(ME.employee.id); else toast("Tài khoản không gắn nhân viên"); };

/* ---------- trợ lý AI ---------- */
const AI = window.FAAssistant;
let aiState = null, aiCards = [], aiBusy = false;
function aiReset() {
  aiState = null; aiCards = []; $("#ai-log").innerHTML = ""; $("#ai-chips").innerHTML = "";
  $("#ai-fab").classList.remove("hidden");
}
function aiAppend(cls, html) {
  const d = document.createElement("div"); d.className = "ai-msg " + cls; d.innerHTML = html;
  $("#ai-log").appendChild(d); $("#ai-log").scrollTop = $("#ai-log").scrollHeight; return d;
}
async function aiSay(text) {
  text = (text || "").trim(); if (!text || aiBusy) return;
  aiBusy = true; $("#ai-input").value = ""; $("#ai-chips").innerHTML = "";
  aiAppend("me", AI.esc(text));
  const wait = aiAppend("bot", "<span class='sub' style='margin:0'>Đang suy nghĩ…</span>");
  try {
    const res = await api("/assistant/chat", jsonOpts("POST", { message: text, state: aiState }));
    aiState = res.state || null;
    wait.innerHTML = AI.replyHtml(res, aiCards.length);
    aiCards.push(...(res.cards || []));
    $("#ai-chips").innerHTML = AI.suggestionsHtml(res.suggestions);
  } catch (e) { wait.innerHTML = "Lỗi: " + AI.esc(e.message); }
  aiBusy = false; $("#ai-log").scrollTop = $("#ai-log").scrollHeight; $("#ai-input").focus();
}
$("#ai-fab").onclick = () => {
  $("#ai-panel").classList.remove("hidden"); $("#ai-fab").classList.add("hidden"); $("#ai-input").focus();
  if (!$("#ai-log").children.length) aiSay("Xin chào");
};
$("#ai-close").onclick = () => { $("#ai-panel").classList.add("hidden"); $("#ai-fab").classList.remove("hidden"); };
$("#ai-send").onclick = () => aiSay($("#ai-input").value);
$("#ai-input").addEventListener("keydown", (e) => { if (e.key === "Enter") aiSay($("#ai-input").value); });
$("#ai-panel").addEventListener("click", async (ev) => {
  const t = ev.target;
  if (t.dataset.aiSay) return aiSay(t.dataset.aiSay);
  if (t.dataset.aiCopy) {
    try { await navigator.clipboard.writeText(aiCards[+t.dataset.aiCopy].letter); toast("Đã sao chép đơn"); }
    catch (e) { toast("Trình duyệt không cho sao chép – hãy bôi đen và Ctrl+C"); }
    return;
  }
  if (t.dataset.aiSubmit) {
    const card = aiCards[+t.dataset.aiSubmit];
    t.disabled = true;
    try {
      await api("/me/leaves", jsonOpts("POST", AI.leaveRequestFromCard(card)));
      t.textContent = "Đã gửi"; aiState = null; toast("Đã gửi đơn, chờ trưởng phòng duyệt");
      aiAppend("bot", "Đã gửi đơn " + AI.esc(card.leave_type_label.toLowerCase()) + " " + card.days + " ngày. Bạn theo dõi ở \"Trang của tôi\" hoặc hỏi mình \"đơn của tôi duyệt chưa?\".");
      if (loaders.me && !$("#view-me").classList.contains("hidden")) loaders.me();
    } catch (e) { t.disabled = false; toast("Không gửi được: " + e.message); }
  }
});
