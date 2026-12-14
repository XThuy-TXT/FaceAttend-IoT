// Unit test phần hiển thị trợ lý AI trên web (hàm thuần)
const test = require("node:test");
const assert = require("node:assert");
const A = require("../js/assistant.js");

const DRAFT = { type: "leave_draft", leave_type: "SICK", leave_type_label: "Ốm", day_from: "2026-12-16", day_to: "2026-12-16",
  days: 1, reason: "Bị sốt", paid: true, letter: "ĐƠN XIN NGHỈ PHÉP\n<Nguyễn Văn An>", warnings: ["Gửi muộn"], can_submit: true };

test("thẻ nháp -> đúng body của POST /api/me/leaves", () => {
  assert.deepStrictEqual(A.leaveRequestFromCard(DRAFT), { type: "SICK", day_from: "2026-12-16", day_to: "2026-12-16", reason: "Bị sốt" });
});

test("nháp đơn: có nút Gửi kèm chỉ số thẻ, thư được thoát HTML, lưu ý hiện ra", () => {
  const html = A.replyHtml({ intent: "leave_draft", reply: "Đã soạn\nđơn", cards: [DRAFT] }, 3);
  assert.match(html, /data-ai-submit="3"/);
  assert.match(html, /Đã soạn<br>đơn/);
  assert.match(html, /&lt;Nguyễn Văn An&gt;/);
  assert.match(html, /<li>Gửi muộn<\/li>/);
  assert.doesNotMatch(html, /disabled/);
  const blocked = A.replyHtml({ reply: "", cards: [Object.assign({}, DRAFT, { can_submit: false })] }, 0);
  assert.match(blocked, /data-ai-submit="0" disabled/);
});

test("bảng và nguồn nội quy", () => {
  const html = A.replyHtml({ intent: "team_attendance", reply: "x", cards: [{ type: "table", title: "Công", columns: ["Mã", "Tên"], rows: [["NV001", "<b>"]] }] }, 0);
  assert.match(html, /<th>Mã<\/th>/);
  assert.match(html, /<td>&lt;b&gt;<\/td>/);
  const pol = A.replyHtml({ intent: "policy", reply: "Theo nội quy", cards: [{ type: "source", title: "A", text: "a" }, { type: "source", title: "B", text: "b" }] }, 0);
  assert.doesNotMatch(pol, /Nội quy · A/); // mục chính đã nằm trong câu trả lời
  assert.match(pol, /Nội quy · B/);
});

test("gợi ý thành nút bấm, chống chèn HTML", () => {
  const html = A.suggestionsHtml(["Còn bao nhiêu ngày phép?", '"><script>']);
  assert.match(html, /data-ai-say="Còn bao nhiêu ngày phép\?"/);
  assert.doesNotMatch(html, /<script>/);
});
