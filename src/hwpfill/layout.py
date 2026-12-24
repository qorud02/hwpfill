"""한글 프로그램이 파일에 남긴 줄 자리를 읽는다. 단위는 모두 1/7200 인치."""
from __future__ import annotations

import copy
import struct
from dataclasses import dataclass
from typing import Dict, List, Optional

from hwpkit import records as R

HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
SEG = 36  # 줄 하나의 기록 길이


@dataclass
class Line:
    start: int  # 이 줄 첫 글자의 번호
    top: int  # 본문이나 칸의 맨 위에서 떨어진 거리
    height: int
    left: int  # 단(또는 칸) 왼쪽 끝에서 떨어진 거리
    width: int


def _own(recs, pr: int, tag: int) -> Optional[int]:
    """문단에 딸린 기록 가운데 tag 가 있는 자리. 표 안쪽 문단의 기록은 보지 않는다."""
    for k in range(pr + 1, len(recs)):
        if recs[k]["level"] <= recs[pr]["level"]:
            return None
        if recs[k]["tag"] == tag and recs[k]["level"] == recs[pr]["level"] + 1:
            return k
    return None


def _read(doc) -> List[List[Line]]:
    out = []
    if hasattr(doc, "_trees"):
        for _s, p in doc._paras:
            segs = p.first.findall(f"{HP}linesegarray/{HP}lineseg")
            out.append([Line(*(int(e.get(n, 0)) for n in ("textpos", "vertpos", "vertsize", "horzpos", "horzsize"))) for e in segs])
        return out
    heads: Dict[int, List[int]] = {}
    for spos, local in doc._paras:
        recs = doc._sections[spos][1]
        pr = heads.setdefault(spos, R.index_paragraphs(recs))[local]
        k = _own(recs, pr, R.TAG_PARA_LINE_SEG)
        body = recs[k]["body"] if k is not None else b""
        rows = [struct.unpack_from("<8i", body, at) for at in range(0, len(body) - SEG + 1, SEG)]
        out.append([Line(v[0], v[1], v[2], v[6], v[7]) for v in rows])
    return out


def line_places(doc) -> List[List[Line]]:
    """문단마다 줄 자리. 글자를 고치면 그 문단과 뒤 문단의 줄 자리가 지워지므로 처음 읽은 것을 계속 쓴다."""
    if not hasattr(doc, "_hwpfill_lines"):
        doc._hwpfill_lines = [[n for n in seg if n.height > 0 and n.width > 0] for seg in _read(doc)]
    return doc._hwpfill_lines


class keep_lines:
    """그림을 얹는 동안 줄 자리를 지킨다. 떠 있는 그림은 글을 밀지 않으므로 줄 자리가 그대로 맞다."""

    def __init__(self, doc, i: int):
        self.doc, self.i = doc, i

    def _hwp(self):
        spos, local = self.doc._paras[self.i]
        recs = self.doc._sections[spos][1]
        for n, pr in enumerate(R.index_paragraphs(recs)):
            yield n == local, recs, pr, _own(recs, pr, R.TAG_PARA_LINE_SEG)

    def _hwpx(self):
        p = self.doc._paras[self.i][1].first
        return [p] + list(p.itersiblings(HP + "p"))  # 뒤 문단의 줄 자리도 함께 지워진다

    def __enter__(self):
        if hasattr(self.doc, "_trees"):
            self.old = [[copy.deepcopy(e) for e in p.findall(HP + "linesegarray")] for p in self._hwpx()]
        else:
            self.old = [bytes(recs[k]["body"]) if k is not None else None for _me, recs, _pr, k in self._hwp()]

    def __exit__(self, kind, *_):
        if kind:
            return
        if hasattr(self.doc, "_trees"):
            for p, old in zip(self._hwpx(), self.old):
                for e in p.findall(HP + "linesegarray"):
                    p.remove(e)
                p.extend(old)
            return
        for old, (me, recs, pr, k) in zip(self.old, list(self._hwp())):
            if k is None or not old:
                continue
            body = bytearray(old)
            if me:  # 그림 표시가 글 앞에 여덟 자리를 차지한다
                for at in range(SEG, len(body) - SEG + 1, SEG):
                    struct.pack_into("<i", body, at, struct.unpack_from("<i", body, at)[0] + 8)
            R._set_record_body(recs[k], bytes(body))
            R._set_para_header_u16(recs, pr, R._PH_LINE_SEG_COUNT, len(body) // SEG)
