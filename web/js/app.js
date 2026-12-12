/* Web quản trị FaceAttend-IoT (vanilla JS, không cần build). */
const U = window.FAUtils;
const API = (window.FA_API_BASE || "") + "/api";
const $ = (s) => document.querySelector(s);

async function api(path, opts = {}) {
  const r = await fetch(API + path, opts);
  const isJson = (r.headers.get("content-type") || "").includes("json");
  const body = isJson ? await r.json() : await r.text();
  if (!r.ok) throw new Error((body && body.detail) || r.statusText);
  return body;
}
function toast(msg) {
  const t = $("#toast"); t.textContent = msg; t.classList.add("show");
  clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove("show"), 2600);
}
const badge = (s) => `<span class="badge ${U.statusClass(s)}">${U.statusLabel(s)}</span>`;

/* ---------- điều hướng ---------- */
const loaders = {};
document.querySelectorAll("aside button[data-view]").forEach((b) =>
  b.addEventListener("click", () => {
    document.querySelectorAll("aside button").forEach((x) => x.classList.toggle("active", x === b));
    document.querySelectorAll("main > section").forEach((s) => s.classList.add("hidden"));
    $("#view-" + b.dataset.view).classList.remove("hidden");
    if (b.dataset.view !== "kiosk") stopKiosk();
    (loaders[b.dataset.view] || (() => {}))();
  })
);

/* ---------- tổng quan ---------- */
loaders.dashboard = async () => {
  const today = U.isoDate(new Date());
  $("#today-label").textContent = "Ngày " + U.formatDateVi(today);
  try {
    const s = await api("/reports/daily?day=" + today);
    $("#st-total").textContent = s.total_employees; $("#st-present").textContent = s.present;
    $("#st-late").textContent = s.late; $("#st-absent").textContent = s.absent;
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
loaders.employees = async () => {
  employees = await api("/employees?q=" + encodeURIComponent($("#emp-search").value || ""));
  $("#emp-body").innerHTML = employees.map((e) => `<tr>
    <td class="mono">${U.escapeHtml(e.code)}</td><td>${U.escapeHtml(e.name)}</td><td>${U.escapeHtml(e.department)}</td>
    <td>${U.escapeHtml(e.position)}</td><td class="num">${e.faces ? e.faces : '<span class="badge warn">0</span>'}</td>
    <td>${e.active ? '<span class="badge ok">Đang làm</span>' : '<span class="badge muted">Nghỉ</span>'}</td>
    <td style="text-align:right;white-space:nowrap"><button class="btn sm" data-face="${e.id}">Khuôn mặt</button>
      <button class="btn sm" data-edit="${e.id}">Sửa</button> <button class="btn sm danger" data-del="${e.id}">Xoá</button></td></tr>`).join("")
    || `<tr><td colspan="7" class="sub">Chưa có nhân viên</td></tr>`;
};
$("#emp-search").addEventListener("input", () => { clearTimeout(loaders._s); loaders._s = setTimeout(loaders.employees, 250); });

let editingId = null;
function openEmpDialog(emp) {
  editingId = emp ? emp.id : null;
  $("#emp-dialog-title").textContent = emp ? "Sửa nhân viên" : "Thêm nhân viên";
  const f = $("#emp-form");
  for (const k of ["code", "name", "department", "position", "email", "phone", "active"]) f[k].value = emp ? emp[k] : (k === "active" ? "1" : "");
  document.querySelectorAll("[data-err]").forEach((x) => (x.textContent = ""));
  $("#emp-dialog").showModal();
}
$("#btn-add-emp").onclick = () => openEmpDialog(null);
$("#emp-cancel").onclick = () => $("#emp-dialog").close();
$("#emp-save").onclick = async () => {
  const f = $("#emp-form");
  const data = Object.fromEntries(new FormData(f).entries());
  data.active = +data.active;
  const errs = U.validateEmployee(data);
  document.querySelectorAll("[data-err]").forEach((x) => (x.textContent = errs[x.dataset.err] || ""));
  if (Object.keys(errs).length) return;
  try {
    await api(editingId ? "/employees/" + editingId : "/employees", {
      method: editingId ? "PUT" : "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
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
  $("#btn-export").href = API + "/attendance/export.csv?" + q;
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
    <td class="num">${r.days_present}</td><td class="num">${r.late_count}</td><td class="num">${r.late_minutes}</td><td class="num">${r.early_leave_count}</td></tr>`).join("");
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
loaders.dashboard();
