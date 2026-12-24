"""표를 읽어 빈칸을 찾고, 이름이 붙은 칸 옆에 값을 넣는다."""
from __future__ import annotations

import datetime
import re
import struct
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

from hwpkit import records as R

from .labels import find_value, normalize
from .layout import line_places

HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
TAG_CTRL_HEADER, TAG_LIST_HEADER, TAG_TABLE = 0x47, 0x48, 0x4D


@dataclass
class Cell:
    """표 안의 칸 하나. table, row, col 은 0부터 센다."""

    table: int
    row: int
    col: int
    colspan: int = 1
    rowspan: int = 1
    paras: List[int] = field(default_factory=list)  # 문서 전체에서 센 문단 번호
    text: str = ""
    width: int = 0  # 안쪽 여백을 뺀 폭과 높이. 단위는 1/7200 인치
    height: int = 0
    valign: float = 0.0  # 글이 놓이는 자리. 0 위, 0.5 가운데, 1 아래

    @property
    def where(self) -> str:
        return f"{self.table + 1}-{self.row + 1}-{self.col + 1}"


def _cells_hwp(doc) -> List[Cell]:
    out: List[Cell] = []
    number = -1  # 문단 번호
    tables = 0
    for _sid, recs in doc._sections:
        stack: List[dict] = []  # 지금 들어와 있는 표. 표 안에 표가 있을 수 있다
        for rec in recs:
            while stack and rec["level"] <= stack[-1]["level"]:
                stack.pop()
            top = stack[-1] if stack else None
            if rec["tag"] == TAG_CTRL_HEADER and rec["body"][:4] == b" lbt":
                stack.append({"level": rec["level"], "id": tables, "body": False, "cell": None})
                tables += 1
            elif rec["tag"] == TAG_TABLE and top and rec["level"] == top["level"] + 1:
                top["body"] = True  # 이 앞에 나온 목록은 표 제목이다
                top["margin"] = struct.unpack_from("<4H", rec["body"], 10)
            elif rec["tag"] == TAG_LIST_HEADER and top and top["body"] and rec["level"] == top["level"] + 1:
                col, row, cs, rs = struct.unpack_from("<HHHH", rec["body"], 8)
                c = top["cell"] = Cell(top["id"], row, col, max(cs, 1), max(rs, 1))
                flags, w, h, *own = struct.unpack_from("<I8xII4H", rec["body"], 4)
                left, right, up, down = own if flags >> 16 & 1 else top["margin"]
                c.width, c.height, c.valign = w - left - right, h - up - down, (flags >> 5 & 3) / 2
                out.append(c)
            elif rec["tag"] == R.TAG_PARA_HEADER:
                number += 1
                if top and top["cell"] is not None and rec["level"] == top["level"] + 1:
                    top["cell"].paras.append(number)
    return out


def _cells_hwpx(doc) -> List[Cell]:
    index = {id(p.first): i for i, (_s, p) in enumerate(doc._paras) if getattr(p, "first", None) is not None}
    out: List[Cell] = []
    tables = 0
    for _ei, root in doc._sections:
        for tbl in root.iter(HP + "tbl"):
            for tc in tbl.iter(HP + "tc"):
                if tc.getparent().getparent() is not tbl:
                    continue
                at, span = tc.find(HP + "cellAddr"), tc.find(HP + "cellSpan")
                c = Cell(tables, int(at.get("rowAddr")), int(at.get("colAddr")))
                if span is not None:
                    c.colspan, c.rowspan = int(span.get("colSpan", 1)), int(span.get("rowSpan", 1))
                c.paras = [index[id(p)] for p in tc.findall(f"{HP}subList/{HP}p") if id(p) in index]
                size, body = tc.find(HP + "cellSz"), tc.find(HP + "subList")
                gap = tc.find(HP + "cellMargin") if tc.get("hasMargin") == "1" else tbl.find(HP + "inMargin")
                left, right, up, down = (int(gap.get(k, 0)) if gap is not None else 0 for k in ("left", "right", "top", "bottom"))
                if size is not None:
                    c.width, c.height = int(size.get("width", 0)) - left - right, int(size.get("height", 0)) - up - down
                c.valign = {"CENTER": 0.5, "BOTTOM": 1.0}.get(body.get("vertAlign") if body is not None else "", 0.0)
                out.append(c)
            tables += 1
    return out


def cells(doc) -> List[Cell]:
    """문서에 있는 모든 표의 칸."""
    found = _cells_hwpx(doc) if hasattr(doc, "_trees") else _cells_hwp(doc)
    for c in found:
        c.text = "\n".join(doc.paragraph_text(i) for i in c.paras).strip()
    return found


def _pairs(found: List[Cell]) -> Iterable[Tuple[Cell, Cell]]:
    """(이름 칸, 바로 오른쪽 칸)"""
    at: Dict[Tuple[int, int, int], Cell] = {}
    for c in found:
        for r in range(c.row, c.row + c.rowspan):
            at[(c.table, r, c.col)] = c
    for c in found:
        right = at.get((c.table, c.row, c.col + c.colspan))
        if c.text and right is not None and right is not c and right.paras:
            yield c, right


def blanks(doc) -> List[Tuple[str, Cell]]:
    """이름은 있는데 옆 칸이 비어 있는 곳."""
    seen, out = set(), []
    for name, box in _pairs(cells(doc)):
        if not box.text and box.where not in seen and 0 < len(normalize(name.text)) <= 24:
            seen.add(box.where)
            out.append((re.sub(r"\s+", " ", name.text), box))
    return out


def fill(doc, values: Dict[str, str], places: Optional[Dict[str, str]] = None) -> List[Tuple[str, Cell, str]]:
    """빈칸을 채운다. 이미 글자가 있는 칸은 건드리지 않는다.

    values  {"회사 이름": "우리컴퍼니"}  이름이 비슷한 칸을 찾아 넣는다
    places  {"1-2-4": "010-0000-0000"}  표-행-칸 위치에 그대로 넣는다. values 보다 먼저 본다
    """
    line_places(doc)  # 글자를 넣으면 줄 자리가 지워지므로 먼저 읽어 둔다
    done = []
    for name, box in blanks(doc):
        v = (places or {}).get(box.where) or find_value(name, values)
        if not v:
            continue
        lines = str(v).split("\n")
        try:
            for k, i in enumerate(box.paras):
                part = " ".join(lines[k:]) if k == len(box.paras) - 1 else (lines[k] if k < len(lines) else "")
                if part:
                    doc.inject_text(i, part)
        except ValueError:  # 변경 내용 추적이 걸린 칸은 고칠 수 없다. 남은 빈칸으로 알려 준다
            continue
        done.append((name, box, str(v)))
    return done


def check_boxes(doc, words: Iterable[str], mark: str = "☑") -> List[str]:
    """'□ 동의함' 처럼 네모 뒤에 적힌 말을 골라 '☑ 동의함' 으로 바꾼다."""
    line_places(doc)
    done = []
    texts = list(doc.paragraphs())
    for word in words:
        for i, t in texts:
            m = re.search(r"([□☐])(\s*)" + re.escape(word) + r"(?=$|[\s□☐,.)\]/])", t)
            if m:
                doc.swap_in_para_text(i, m.group(0), mark[:1] + m.group(2) + word)
                done.append(word)
                break
    return done


def set_date(doc, day: Optional[datetime.date] = None) -> List[str]:
    """'2026년    월    일' 처럼 비어 있는 날짜를 채운다."""
    line_places(doc)
    day = day or datetime.date.today()
    done = []
    for i, t in list(doc.paragraphs()):
        # 날짜만 있는 줄에만 넣는다. '생 년 월 일 :' 이나 '계약기간 년 월 일' 은 건드리지 않는다
        m = re.fullmatch(r"\s*(\d{4}|20)?([ \u3000]*)년([ \u3000]+)월([ \u3000]+)일[\s.]*", t)
        if not m or (m.group(1) and len(m.group(1)) == 4 and int(m.group(1)) != day.year):
            continue
        if m.group(1) and len(m.group(1)) == 4:
            year = m.group(1) + m.group(2)
        else:
            year = _fit((m.group(1) or "") + m.group(2), str(day.year))
        new = f"{year}년{_fit(m.group(3), str(day.month))}월{_fit(m.group(4), str(day.day))}일"
        _swap(doc, i, t, t[m.start(1) if m.group(1) else m.start(2):m.end(4) + 1], new)
        done.append(f"{day.year}년 {day.month}월 {day.day}일")
    return done


def _fit(gap: str, number: str) -> str:
    """빈자리 길이를 그대로 두고 숫자를 넣는다. 줄이 밀리지 않는다."""
    return number.center(len(gap)) if len(gap) >= len(number) else number


def _swap(doc, i: int, text: str, old: str, new: str) -> None:
    if len(old) == len(new):
        doc.swap_in_para_text(i, old, new)
    else:
        doc.replace_text(i, text.replace(old, new, 1))
