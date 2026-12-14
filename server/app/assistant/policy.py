"""Hỏi đáp nội quy: tìm mục phù hợp nhất trong file nội quy (Markdown) bằng BM25.

Mỗi mục bắt đầu bằng '## Tiêu đề'. Câu trả lời luôn trích nguyên văn mục tìm được và ghi rõ nguồn,
nên trợ lý không bịa quy định: không tìm thấy thì nói không tìm thấy.
"""
from __future__ import annotations

import math
import os
import re
from collections import Counter
from dataclasses import dataclass

from .nlp import fold, words

STOPWORDS = set("""toi minh em anh chi ban cho hoi xin vui long giup voi nhe nha a ah thi la ma cua va hay hoac
co khong ko k chua roi duoc bi se dang da nay do kia nao gi sao nhu nhieu may lam can phai trong tren
duoi ve tu den cac nhung mot moi khi neu vay day nhe oi ai ha o cong ty nhan vien thoi""".split())

# Cách nói thường gặp -> từ có trong nội quy
SYNONYMS = {
    "tre": ["muon"], "muon": ["tre"], "phat": ["tru", "muon"], "tru": ["phat"], "tien": ["luong"],
    "benh": ["om"], "om": ["benh"], "sot": ["om"], "kham": ["om"], "quen": ["quen", "cham"],
    "the": ["rfid"], "rfid": ["the"], "pass": ["mat", "khau"],
    "ot": ["them", "gio"], "tangca": ["them", "gio"], "le": ["le", "tet"], "tet": ["le"],
    "phep": ["phep", "nghi"], "don": ["don", "nghi"], "ao": ["trang", "phuc"], "dep": ["trang", "phuc"],
    "nhansu": ["nhan", "su"], "hr": ["nhan", "su"], "server": ["server", "han", "che"],
}


# Cụm hỏi chung chung, bỏ trước khi tách từ ("thế nào" bỏ dấu thành "the nao", trùng với "thẻ")
QUESTION_PHRASES = re.compile(r"\b(nhu the nao|the nao|ra sao|lam sao|lam gi|vay thi|bao lau|bao nhieu|bao gio|o dau)\b")


def tokens(text: str) -> list[str]:
    raw = words(QUESTION_PHRASES.sub(" ", fold(text)))
    uni = [t for t in raw if t not in STOPWORDS]
    # cặp từ giữ cả khi một từ là từ phổ biến ("nhân sự", "chấm công"), bỏ khi cả hai đều phổ biến ("công ty")
    bi = [a + "_" + b for a, b in zip(raw, raw[1:]) if not (a in STOPWORDS and b in STOPWORDS)]
    return uni + bi


@dataclass
class Section:
    title: str
    body: str
    toks: list[str]


class PolicyBase:
    def __init__(self, path: str, k1: float = 2.0, b: float = 0.5, min_coverage: float = 0.6):
        self.path, self.k1, self.b, self.min_coverage = path, k1, b, min_coverage
        self._mtime: float | None = None
        self.sections: list[Section] = []
        self.reload()

    # ---------- nạp file ----------
    def reload(self, force: bool = False) -> None:
        try:
            mtime = os.path.getmtime(self.path)
        except OSError:
            self.sections, self._mtime = [], None
            return
        if not force and mtime == self._mtime:
            return
        with open(self.path, encoding="utf-8") as fh:
            text = fh.read()
        self.sections = self.parse(text)
        self._mtime = mtime
        n = len(self.sections) or 1
        self.avgdl = sum(len(s.toks) for s in self.sections) / n
        df: Counter = Counter()
        for s in self.sections:
            df.update(set(s.toks))
        self.idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}

    @staticmethod
    def parse(text: str) -> list[Section]:
        out: list[Section] = []
        for part in re.split(r"^## ", text, flags=re.M)[1:]:
            title, _, body = part.partition("\n")
            title, body = title.strip(), body.strip()
            if title and body:
                # tiêu đề tính 4 lần: khớp tiêu đề là tín hiệu mạnh
                out.append(Section(title, body, tokens(title) * 4 + tokens(body)))
        return out

    # ---------- tìm kiếm ----------
    def score(self, query_toks: list[str], s: Section) -> float:
        tf = Counter(s.toks)
        dl = len(s.toks)
        total = 0.0
        for t in query_toks:
            if t in tf:
                f = tf[t]
                total += self.idf.get(t, 0) * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self.avgdl))
        return total

    def search(self, question: str, top: int = 2) -> list[tuple[float, Section]]:
        self.reload()
        if not self.sections:
            return []
        q = tokens(question)
        for t in list(q):
            q += SYNONYMS.get(t, [])
        ranked = sorted(((self.score(q, s), s) for s in self.sections), key=lambda x: -x[0])
        return [(sc, s) for sc, s in ranked[:top] if sc > 0]

    def coverage(self, question: str, s: Section) -> float:
        """Tỉ lệ (theo IDF) các từ đơn trong câu hỏi xuất hiện trong mục. Không phụ thuộc độ dài file nội quy."""
        q = {t for t in tokens(question) if "_" not in t}
        if not q:
            return 0.0
        have = set(s.toks)
        w = {t: self.idf.get(t, max(self.idf.values(), default=1.0)) for t in q}  # từ lạ: trọng số cao nhất
        return sum(v for t, v in w.items() if t in have or any(x in have for x in SYNONYMS.get(t, []))) / sum(w.values())

    def answer(self, question: str) -> dict | None:
        """Mục nội quy tốt nhất (và mục thứ hai nếu điểm gần bằng); None nếu câu hỏi không được mục nào bao phủ đủ."""
        hits = self.search(question)
        if not hits or self.coverage(question, hits[0][1]) < self.min_coverage:
            return None
        best = hits[0]
        out = {"title": best[1].title, "text": best[1].body, "score": round(best[0], 2), "also": None}
        if len(hits) > 1 and hits[1][0] >= 0.85 * best[0] and self.coverage(question, hits[1][1]) >= self.min_coverage:
            out["also"] = {"title": hits[1][1].title, "text": hits[1][1].body}
        return out
