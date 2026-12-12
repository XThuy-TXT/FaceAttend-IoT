/* Hàm thuần (không đụng DOM) dùng chung cho Web & App -> unit test được bằng Node. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.FAUtils = factory();
})(typeof self !== "undefined" ? self : this, function () {
  const STATUS_VI = {
    ON_TIME: "Đúng giờ",
    LATE: "Đi muộn",
    EARLY_LEAVE: "Về sớm",
    NORMAL_OUT: "Ra ca",
  };
  const KIND_VI = { IN: "Vào", OUT: "Ra" };

  function statusLabel(s) {
    return STATUS_VI[s] || s || "";
  }
  function kindLabel(k) {
    return KIND_VI[k] || k || "";
  }
  function statusClass(s) {
    return { ON_TIME: "ok", NORMAL_OUT: "ok", LATE: "warn", EARLY_LEAVE: "warn" }[s] || "muted";
  }
  function pad(n) {
    return String(n).padStart(2, "0");
  }
  function isoDate(d) {
    return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate());
  }
  function formatTime(iso) {
    if (!iso) return "";
    const t = iso.split("T")[1] || "";
    return t.slice(0, 5);
  }
  function formatDateVi(iso) {
    if (!iso) return "";
    const [y, m, d] = iso.slice(0, 10).split("-");
    return d + "/" + m + "/" + y;
  }
  function escapeHtml(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    })[c]);
  }
  function validateEmployee(e) {
    const errors = {};
    if (!e.code || !String(e.code).trim()) errors.code = "Bắt buộc nhập mã nhân viên";
    else if (!/^[A-Za-z0-9_-]{2,20}$/.test(String(e.code).trim())) errors.code = "Mã 2-20 ký tự, không dấu";
    if (!e.name || !String(e.name).trim()) errors.name = "Bắt buộc nhập họ tên";
    if (e.email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(e.email)) errors.email = "Email không hợp lệ";
    if (e.phone && !/^[0-9+ ]{8,15}$/.test(e.phone)) errors.phone = "Số điện thoại không hợp lệ";
    return errors;
  }
  /* Gộp các lượt VÀO/RA thành 1 dòng / nhân viên / ngày (cho bảng công). */
  function groupByDay(records) {
    const map = {};
    for (const r of records) {
      const key = r.day + "|" + r.employee_id;
      const g = (map[key] = map[key] || {
        day: r.day, employee_id: r.employee_id, name: r.name, code: r.code,
        in: null, out: null, status: null, minutes_late: 0,
      });
      if (r.kind === "IN") {
        if (!g.in || r.ts < g.in) { g.in = r.ts; g.status = r.status; g.minutes_late = r.status === "LATE" ? r.minutes_off : 0; }
      } else if (!g.out || r.ts > g.out) {
        g.out = r.ts;
      }
    }
    return Object.values(map).sort((a, b) => (a.day < b.day ? 1 : a.day > b.day ? -1 : a.name.localeCompare(b.name)));
  }
  function workHours(inIso, outIso) {
    if (!inIso || !outIso) return 0;
    const ms = new Date(outIso) - new Date(inIso);
    return Math.max(0, Math.round((ms / 36e5) * 10) / 10);
  }
  function recognitionMessage(res) {
    if (!res) return { text: "Lỗi kết nối", tone: "err" };
    if (res.reason === "no_face") return { text: "Không thấy khuôn mặt, hãy nhìn thẳng camera", tone: "warn" };
    if (!res.recognized) return { text: "Không nhận ra (điểm " + (res.score || 0).toFixed(2) + ")", tone: "err" };
    const a = res.attendance || {};
    if (a.duplicate) return { text: res.employee.name + " – đã chấm công lúc " + formatTime(a.ts), tone: "info" };
    return {
      text: res.employee.name + " – " + kindLabel(a.kind) + " " + formatTime(a.ts) + " (" + statusLabel(a.status) + ")",
      tone: a.status === "LATE" || a.status === "EARLY_LEAVE" ? "warn" : "ok",
    };
  }
  return { statusLabel, kindLabel, statusClass, isoDate, formatTime, formatDateVi, escapeHtml,
    validateEmployee, groupByDay, workHours, recognitionMessage };
});
