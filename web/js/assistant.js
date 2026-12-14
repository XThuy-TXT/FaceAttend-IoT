/* Trợ lý AI: hàm thuần dựng HTML tin nhắn từ JSON của /api/assistant/chat (test được bằng Node, không đụng DOM). */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.FAAssistant = factory();
})(typeof self !== "undefined" ? self : this, function () {
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  }
  const nl2br = (s) => esc(s).replace(/\n/g, "<br>");

  /* Thẻ nháp đơn nghỉ -> body cho POST /api/me/leaves (đúng API gửi đơn bằng tay). */
  function leaveRequestFromCard(card) {
    return { type: card.leave_type, day_from: card.day_from, day_to: card.day_to, reason: card.reason || "" };
  }

  function tableHtml(c) {
    const head = c.columns.map((h) => `<th>${esc(h)}</th>`).join("");
    const body = c.rows.map((r) => "<tr>" + r.map((v) => `<td>${esc(v)}</td>`).join("") + "</tr>").join("");
    return `<div class="ai-card"><div class="ai-card-title">${esc(c.title)}</div>` +
      `<div class="ai-scroll"><table class="ai-table"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div></div>`;
  }

  function draftHtml(c, idx) {
    const warn = (c.warnings || []).map((w) => `<li>${esc(w)}</li>`).join("");
    return `<div class="ai-card ai-draft">` +
      `<div class="ai-card-title">Nháp đơn: ${esc(c.leave_type_label)} · ${c.days} ngày${c.paid ? " · có lương" : " · không lương"}</div>` +
      (warn ? `<ul class="ai-warn">${warn}</ul>` : "") +
      `<pre class="ai-letter">${esc(c.letter)}</pre>` +
      `<div class="ai-actions"><button class="btn primary sm" data-ai-submit="${idx}"${c.can_submit ? "" : " disabled"}>Gửi đơn</button>` +
      `<button class="btn sm" data-ai-copy="${idx}">Sao chép</button></div></div>`;
  }

  function sourceHtml(c) {
    return `<details class="ai-card ai-source"><summary>Nguồn: Nội quy · ${esc(c.title)}</summary><div>${nl2br(c.text)}</div></details>`;
  }

  /* Một câu trả lời của trợ lý -> HTML. cardBase = chỉ số thẻ đầu tiên (để nút Gửi/Sao chép tìm lại thẻ). */
  function replyHtml(res, cardBase) {
    let html = `<div class="ai-text">${nl2br(res.reply)}</div>`;
    (res.cards || []).forEach((c, i) => {
      if (c.type === "table") html += tableHtml(c);
      else if (c.type === "leave_draft") html += draftHtml(c, cardBase + i);
      else if (c.type === "source" && !(i === 0 && res.intent === "policy")) html += sourceHtml(c); // mục đầu đã nằm trong lời trả lời
    });
    return html;
  }

  function suggestionsHtml(list) {
    return (list || []).map((s) => `<button class="ai-chip" data-ai-say="${esc(s)}">${esc(s)}</button>`).join("");
  }

  return { esc, leaveRequestFromCard, replyHtml, suggestionsHtml };
});
