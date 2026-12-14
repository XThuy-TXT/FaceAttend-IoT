"""Xử lý tiếng Việt cho trợ lý AI: bỏ dấu, tách từ, đọc ngày/tháng, phân loại ý định (Naive Bayes).

Toàn bộ chạy offline bằng thư viện chuẩn Python, không cần GPU, không cần Internet, không cần API key.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from datetime import date, timedelta

# ------------------------------------------------------------------ bỏ dấu, tách từ


def _fold_char(ch: str) -> str:
    ch = ch.lower()[:1]
    if ch == "đ":
        return "d"
    base = "".join(c for c in unicodedata.normalize("NFD", ch) if unicodedata.category(c) != "Mn")
    return base[:1] if base else ch


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text or "")


def fold(text: str) -> str:
    """'Xin nghỉ Thứ 6' -> 'xin nghi thu 6'. Giữ nguyên độ dài chuỗi (đã NFC) để ánh xạ vị trí về câu gốc."""
    return "".join(_fold_char(c) for c in nfc(text))


def words(folded: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", folded)


def features(folded: str) -> list[str]:
    """Đặc trưng cho bộ phân loại: từ đơn + cặp từ liền nhau; mọi con số quy về <so>."""
    toks = ["<so>" if t.isdigit() else t for t in words(folded)]
    return toks + [a + "_" + b for a, b in zip(toks, toks[1:])]


# ------------------------------------------------------------------ ngày tháng

WEEKDAYS = {"2": 0, "hai": 0, "3": 1, "ba": 1, "4": 2, "tu": 2, "5": 3, "nam": 3,
            "6": 4, "sau": 4, "7": 5, "bay": 5}
NUM_WORDS = {"mot": 1, "hai": 2, "ba": 3, "bon": 4, "tu": 4, "nam": 5, "sau": 6, "bay": 7, "tam": 8,
             "chin": 9, "muoi": 10, "nua": 0.5}


def working_days(d1: date, d2: date) -> int:
    """Số ngày thứ 2 - thứ 6 trong [d1, d2]."""
    n, d = 0, d1
    while d <= d2:
        n += d.weekday() < 5
        d += timedelta(days=1)
    return n


def add_working_days(d1: date, n: int) -> date:
    """Ngày làm việc thứ n tính cả d1 (d1 rơi vào cuối tuần thì bắt đầu từ thứ 2 kế tiếp)."""
    d = d1
    while d.weekday() >= 5:
        d += timedelta(days=1)
    count = 1
    while count < n:
        d += timedelta(days=1)
        if d.weekday() < 5:
            count += 1
    return d


def fmt_date(d: date | str) -> str:
    if isinstance(d, str):
        d = date.fromisoformat(d)
    return d.strftime("%d/%m/%Y")


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _guess_year(today: date, m: int, d: int) -> date | None:
    """Không ghi năm: lấy năm nay, trừ khi ngày đó đã qua hơn 2 tháng (vd tháng 12 nói 05/01 -> năm sau)."""
    x = _safe_date(today.year, m, d)
    if x and x < today - timedelta(days=60):
        x = _safe_date(today.year + 1, m, d)
    return x


def find_dates(f: str, today: date) -> list[tuple[int, date]]:
    """Mọi mốc ngày trong câu đã bỏ dấu, kèm vị trí, theo thứ tự xuất hiện."""
    found: list[tuple[int, date]] = []
    taken: list[tuple[int, int]] = []

    def add(m: re.Match, d: date | None):
        if d and not any(a < m.end() and m.start() < b for a, b in taken):
            found.append((m.start(), d))
            taken.append((m.start(), m.end()))

    for m in re.finditer(r"\b(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{4}|\d{2}))?\b", f):
        d, mo, y = int(m[1]), int(m[2]), m[3]
        if y:
            yy = int(y) + (2000 if len(y) == 2 else 0)
            add(m, _safe_date(yy, mo, d))
        else:
            add(m, _guess_year(today, mo, d))
    for m in re.finditer(r"\bngay (\d{1,2})(?: thang (\d{1,2}))?(?: nam (\d{4}))?", f):
        d = int(m[1])
        if m[2]:
            x = _safe_date(int(m[3]), int(m[2]), d) if m[3] else _guess_year(today, int(m[2]), d)
        else:
            x = _safe_date(today.year, today.month, d)
            if x and x < today:  # "ngày 5" khi đã qua ngày 5 -> tháng sau
                nm = date(today.year + (today.month == 12), today.month % 12 + 1, 1)
                x = _safe_date(nm.year, nm.month, d)
        add(m, x)
    for m in re.finditer(r"\b(\d{1,2}) thang (\d{1,2})(?: nam (\d{4}))?", f):
        add(m, _safe_date(int(m[3]), int(m[2]), int(m[1])) if m[3] else _guess_year(today, int(m[2]), int(m[1])))
    for m in re.finditer(r"\bhom nay\b", f):
        add(m, today)
    for m in re.finditer(r"\bhom qua\b", f):
        add(m, today - timedelta(days=1))
    for m in re.finditer(r"\bngay (kia|mot)\b", f):
        add(m, today + timedelta(days=2))
    for m in re.finditer(r"\b(?:ngay )?mai\b", f):
        add(m, today + timedelta(days=1))

    week_shift = 1 if re.search(r"\btuan (sau|toi)\b", f) else (0 if re.search(r"\btuan nay\b", f) else None)
    monday = today - timedelta(days=today.weekday())
    for m in re.finditer(r"\bthu (2|3|4|5|6|7|hai|ba|tu|nam|sau|bay)\b|\bchu nhat\b|\bcn\b", f):
        idx = WEEKDAYS[m[1]] if m[1] else 6
        if week_shift is not None:
            d = monday + timedelta(days=7 * week_shift + idx)
        else:
            d = today + timedelta(days=(idx - today.weekday()) % 7 or 7)  # lần tới, sau hôm nay
        add(m, d)
    found.sort(key=lambda x: x[0])
    return found


def find_duration(f: str) -> float | None:
    """'nghỉ 3 ngày' / 'nghỉ ba ngày' / 'nửa ngày' -> số ngày."""
    m = re.search(r"\b(\d{1,2}|mot|hai|ba|bon|nam|sau|bay|tam|chin|muoi|nua) ngay\b", f)
    if not m:
        return None
    v = m[1]
    return float(v) if v.isdigit() else float(NUM_WORDS[v])


def parse_date_range(f: str, today: date) -> tuple[date, date] | None:
    """Khoảng ngày nghỉ từ câu đã bỏ dấu. Không có mốc nào -> None."""
    ds = [d for _, d in find_dates(f, today)]
    if not ds:
        if re.search(r"\b(ca )?tuan (sau|toi)\b", f):  # "nghỉ cả tuần sau"
            mon = today - timedelta(days=today.weekday()) + timedelta(days=7)
            return mon, mon + timedelta(days=4)
        return None
    if len(ds) >= 2:
        a, b = ds[0], ds[-1]
        return (a, b) if a <= b else (b, a)
    n = find_duration(f)
    if n and n >= 1:
        return ds[0], add_working_days(ds[0], int(n))
    return ds[0], ds[0]


def parse_month(f: str, today: date) -> str | None:
    """'tháng này' / 'tháng trước' / 'tháng 11' / '11/2026' -> 'YYYY-MM'."""
    def ym(y: int, m: int) -> str:
        return f"{y:04d}-{m:02d}"
    if re.search(r"\bthang (nay|hien tai)\b", f):
        return ym(today.year, today.month)
    if re.search(r"\bthang (truoc|roi)\b", f):
        return ym(today.year - (today.month == 1), (today.month - 2) % 12 + 1)
    if re.search(r"\bthang (sau|toi)\b", f):
        return ym(today.year + (today.month == 12), today.month % 12 + 1)
    m = re.search(r"\bthang (\d{1,2})(?:(?: nam |/| )(\d{4}))?\b", f)
    if m and 1 <= int(m[1]) <= 12:
        y = int(m[2]) if m[2] else (today.year if int(m[1]) <= today.month + 1 else today.year - 1)
        return ym(y, int(m[1]))
    m = re.search(r"\b(\d{1,2})/(\d{4})\b", f)
    if m and 1 <= int(m[1]) <= 12:
        return ym(int(m[2]), int(m[1]))
    return None


# ------------------------------------------------------------------ phân loại ý định


class IntentClassifier:
    """Naive Bayes đa thức trên từ đơn + cặp từ (đã bỏ dấu). Học từ câu mẫu trong intents.json.

    Muốn trợ lý hiểu thêm cách nói mới: thêm câu vào intents.json rồi chạy lại test, không phải sửa code.
    """

    def __init__(self, examples: dict[str, list[str]], alpha: float = 0.3):
        self.alpha = alpha
        self.counts: dict[str, Counter] = {}
        self.totals: dict[str, int] = {}
        vocab: set[str] = set()
        for intent, sents in examples.items():
            c: Counter = Counter()
            for s in sents:
                c.update(set(features(fold(s))))  # đếm có/không trong từng câu: câu dài không lấn át
            self.counts[intent] = c
            self.totals[intent] = sum(c.values())
            vocab |= set(c)
        self.vocab = vocab

    def scores(self, folded: str) -> dict[str, float]:
        feats = [x for x in set(features(folded)) if x in self.vocab]
        if not feats:
            return {}
        v = len(self.vocab)
        logp = {i: sum(math.log((self.counts[i][x] + self.alpha) / (self.totals[i] + self.alpha * v)) for x in feats)
                for i in self.counts}
        top = max(logp.values())
        exp = {i: math.exp(lp - top) for i, lp in logp.items()}
        s = sum(exp.values())
        return {i: e / s for i, e in exp.items()}

    def predict(self, folded: str) -> tuple[str | None, float]:
        sc = self.scores(folded)
        if not sc:
            return None, 0.0
        best = max(sc, key=sc.get)
        return best, sc[best]
