"""'(서명 또는 인)' 글자 위에 서명이나 도장 그림을 겹쳐 놓는다. 글은 밀리지 않는다."""
from __future__ import annotations

import os
import random
import re
import struct
import tempfile
import unicodedata
from dataclasses import dataclass, field
from typing import Iterable, List, Optional, Tuple

from hwpkit import cfb
from hwpkit import picture as P
from hwpkit import records as R

from .core import Cell, cells
from .layout import HP, Line, _own, keep_lines, line_places

ANCHORS = ["(서명 또는 인)", "(서명 또는 날인)", "(서명 및 날인)", "(서명/인)", "(인/서명)", "(서명)", "(날인)", "(인)", "[서명]", "[인]"]
TAG_CHAR_SHAPE, TAG_PARA_SHAPE = 0x15, 0x19
HH = "{http://www.hancom.co.kr/hwpml/2011/head}"
HC = "{http://www.hancom.co.kr/hwpml/2011/core}"
LEFT, CENTER, RIGHT = 0, 1, 2


def _find(text: str, anchor: Optional[str]) -> Optional[Tuple[int, int]]:
    for a in [anchor] if anchor else ANCHORS:
        m = re.search(r"\s*".join(re.escape(c) for c in a if not c.isspace()), text)
        if m:
            return m.span()
    return None


def _clean(image: str) -> Tuple[str, int, int]:
    """흰 바탕을 투명하게 하고 여백을 잘라 낸 PNG를 만든다."""
    from PIL import Image, ImageChops

    with Image.open(image) as src:
        im = src.convert("RGBA")
    r, g, b, a = im.split()
    dark = ImageChops.darker(ImageChops.darker(r, g), b).point(lambda v: 0 if v > 200 else 255)
    im.putalpha(ImageChops.darker(a, dark))
    box = im.getbbox()
    if box is None:
        raise ValueError("서명 그림이 비어 있습니다")
    im = im.crop(box)
    path = os.path.join(tempfile.mkdtemp(prefix="hwpfill"), "sign.png")
    im.save(path)
    return path, im.width, im.height


@dataclass
class _Look:
    size: int = 1000
    ratio: int = 100
    gap: int = 0
    space: float = 0.5
    align: int = LEFT
    indent: int = 0  # 첫 줄 들여쓰기
    plain: bool = True  # 글자만 있는 문단
    lines: List[Line] = field(default_factory=list)

    def width(self, s: str) -> float:
        """글자 폭 어림값. 한글은 글자 크기만큼, 영문과 숫자는 그 절반쯤으로 본다."""
        w = 0.0
        for ch in s:
            wide = unicodedata.east_asian_width(ch) in "WFA"
            em = self.space if ch == " " else 0.35 if ch in "()[].,:/·" else 1.0 if wide else 0.52
            w += self.size * (em * self.ratio + self.gap) / 100
        return w


def _look_hwp(doc, spos: int, local: int, text: str) -> _Look:
    recs = doc._sections[spos][1]
    pr = R.index_paragraphs(recs)[local]
    chars = [r["body"] for r in doc._docinfo if r["tag"] == TAG_CHAR_SHAPE]
    paras = [r["body"] for r in doc._docinfo if r["tag"] == TAG_PARA_SHAPE]
    k = _Look()
    shape = struct.unpack_from("<H", recs[pr]["body"], 8)[0]
    if shape < len(paras):
        k.align = {2: RIGHT, 3: CENTER}.get(struct.unpack_from("<I", paras[shape], 0)[0] >> 2 & 7, LEFT)
        k.indent = struct.unpack_from("<i", paras[shape], 12)[0] // 2  # 파일에는 두 배로 적혀 있다
    own = _own(recs, pr, R.TAG_PARA_CHAR_SHAPE)
    if own is not None:
        cid = struct.unpack_from("<I", recs[own]["body"], 4)[0]
        if cid < len(chars):
            c = chars[cid]
            k.size, k.ratio, k.gap = struct.unpack_from("<i", c, 42)[0], c[14], struct.unpack_from("<b", c, 21)[0]
            # 한글 프로그램은 '글꼴에 어울리는 빈칸'을 켜지 않으면 빈칸을 글자 크기의 절반으로 그린다
            k.space = 0.3 if struct.unpack_from("<I", c, 46)[0] >> 25 & 1 else 0.5
    body = _own(recs, pr, R.TAG_PARA_TEXT)
    k.plain = body is None or len(recs[body]["body"]) // 2 - len(text) <= 1  # 그림 같은 것이 섞이면 글자 번호가 어긋난다
    return k


def _look_hwpx(doc, p, text: str) -> _Look:
    k = _Look()
    head = next((d for i, d in doc._entries if i.filename.endswith("header.xml")), None)
    root = doc._etree.fromstring(head) if head is not None else ()
    run = p.find(HP + "run")
    for c in root.iter(HH + "charPr") if head is not None else ():
        if run is not None and c.get("id") == run.get("charPrIDRef"):
            k.size = int(c.get("height", 1000))
            k.space = 0.3 if c.get("useFontSpace") == "1" else 0.5
            ratio, gap = c.find(HH + "ratio"), c.find(HH + "spacing")
            k.ratio = int(ratio.get("hangul", 100)) if ratio is not None else 100
            k.gap = int(gap.get("hangul", 0)) if gap is not None else 0
            break
    for q in root.iter(HH + "paraPr") if head is not None else ():
        if q.get("id") == p.get("paraPrIDRef"):
            e = q.find(HH + "align")
            k.align = {"RIGHT": RIGHT, "CENTER": CENTER}.get(e.get("horizontal") if e is not None else "", LEFT)
            for e in q.iter(HC + "intent"):
                old = e.getparent().getparent().tag.endswith("default")  # 예전 방식은 두 배로 적는다
                k.indent = int(e.get("value", 0)) // (2 if old else 1)
                break
            break
    return k


def _spot(k: _Look, text: str, a: int, b: int, w: int, h: int) -> Tuple[int, int, int, int]:
    """서명을 놓을 (가로, 세로, 가로 기준, 가로 정렬). 가로 기준은 2 단, 3 문단이다."""
    good = k.lines
    if good:
        n = [x for x in good if x.start <= a][-1] if good[0].start <= a else good[0]
        end = next((x.start for x in good if x.start > n.start), len(text))
        before, here, after = (k.width(s) for s in (text[n.start:a], text[a:b], text[b:max(end, b)].rstrip()))
        lead = {LEFT: 0.0, CENTER: (n.width - before - here - after) / 2, RIGHT: n.width - before - here - after}[k.align]
        if k.align == LEFT and n is good[0]:
            lead = max(k.indent, 0)
        x = n.left + max(lead, 0) + before + here / 2 - w / 2
        x = max(0, min(x, n.left + n.width - w))  # 오른쪽 여백으로 나가지 않게
        return round(x), round(n.top - good[0].top + (n.height - h) / 2), 2, LEFT
    before, here, after = (k.width(s) for s in (text[:a], text[a:b], text[b:]))
    x = {LEFT: before + here / 2 - w / 2, RIGHT: after + here / 2 - w / 2, CENTER: (before - after) / 2}[k.align]
    return round(x), round((k.size - h) / 2), 3, k.align


def _inside(c: Cell, seg: List[List[Line]], i: int, x: int, y: int, w: int, h: int) -> Tuple[int, int, int]:
    """표 칸 안에서 서명을 매달 문단과 자리 (문단 번호, 가로, 세로).

    칸 안의 그림은 매단 문단보다 위로 올라가지 못하고 칸 밖은 잘린다. 그래서 서명 자리보다
    위에 있는 문단에 매달고 칸 안에 들어오게 옮긴다.
    """
    x = max(0, min(x, c.width - w))
    paras = c.paras[:c.paras.index(i) + 1]
    tops = [seg[p][0].top if seg[p] else -1 for p in paras]
    if tops[-1] < 0:  # 줄 자리가 지워진 파일
        return i, x, max(0, y)
    first = 0
    for k in range(1, len(tops)):
        if tops[k] <= tops[k - 1] or tops[k - 1] < 0:  # 칸이 다음 쪽으로 이어지면 처음부터 다시 센다
            first = k
    ends = [seg[p][-1].top + seg[p][-1].height for p in c.paras if seg[p]]
    room = c.height - (c.height - max(ends)) * c.valign  # 글이 시작하는 곳에서 칸 바닥까지
    top = max(tops[first], min(tops[-1] + y, round(room) - h))
    n = max(k for k in range(first, len(tops)) if tops[k] <= top)
    return paras[n], x, top - tops[n]


def _on_page(doc, i: int) -> bool:
    """본문에 바로 놓인 문단인지. 표, 글상자, 머리말 안의 문단이면 거짓."""
    where, para = doc._paras[i]
    if hasattr(doc, "_trees"):
        return not para.first.getparent().tag.endswith("}subList")
    recs = doc._sections[where][1]
    return recs[R.index_paragraphs(recs)[para]]["level"] == 0


def spots(doc, anchor: Optional[str] = None) -> List[Tuple[int, str]]:
    """서명란이 있는 (문단 번호, 글). 글상자 안에는 그림을 띄울 수 없어서 뺀다."""
    found = [(i, t) for i, t in doc.paragraphs() if _find(t, anchor)]
    boxed = {p for c in cells(doc) for p in c.paras} if found else set()
    return [(i, t) for i, t in found if i in boxed or _on_page(doc, i)]


def sign(doc, image: str, anchor: Optional[str] = None, scale: float = 1.0, shift_mm: Tuple[float, float] = (0, 0), skip: Iterable[int] = ()) -> List[int]:
    """서명란마다 그림을 얹고, 얹은 문단 번호를 돌려준다.

    shift_mm 은 (오른쪽, 아래)로 옮길 거리, skip 은 건너뛸 순서(1부터)다.
    칸이 좁아 절반보다 작게 넣은 문단은 doc.small_signs 에 적어 둔다.
    """
    doc.small_signs = []
    places = [s for n, s in enumerate(spots(doc, anchor), 1) if n not in set(skip)]
    if not places:
        return []
    png, pw, ph = _clean(image)
    hwpx = hasattr(doc, "_trees")
    if not hwpx and doc._docinfo is None:
        raw = doc.entries[doc._di_sid].data
        doc._docinfo = R.parse(R.decompress(raw) if doc.compressed else raw)
    seg = line_places(doc)
    home = {p: c for c in cells(doc) for p in c.paras}
    done = []
    for i, text in places:
        a, b = _find(text, anchor)
        spos, para = doc._paras[i]
        k = _look_hwpx(doc, para.first, text) if hwpx else _look_hwp(doc, spos, para, text)
        k.lines = seg[i] if k.plain else []
        c = home.get(i)
        h = round(k.size * 2.6 * scale)
        w = round(h * pw / ph)
        if c and c.width > 0 and c.height > 0:
            small = min(1, c.width / w, c.height / h)  # 좁은 칸에서는 칸에 맞춰 줄인다
            w, h = int(w * small), int(h * small)
            if small < 0.5:
                doc.small_signs.append(i)
        x, y, base, side = _spot(k, text, a, b, w, h)
        x += round(shift_mm[0] * 7200 / 25.4) * (-1 if side == RIGHT else 1)
        y += round(shift_mm[1] * 7200 / 25.4)
        at = i
        if c and c.width > 0 and c.height > 0 and base == 2:
            at, x, y = _inside(c, seg, i, x, y, w, h)
        with keep_lines(doc, at):
            (_float_hwpx if hwpx else _float_hwp)(doc, at, png, pw, ph, w, h, x, y, base, side, c is not None)
        done.append(i)
    return done


def _float_hwp(doc, i, png, pw, ph, w, h, x, y, base, side, boxed):
    spos, local = doc._paras[i]
    recs = doc._sections[spos][1]
    bin_id = P.register_bindata(doc._docinfo, "png")
    doc._docinfo_dirty = True
    with open(png, "rb") as f:
        raw = f.read()
    store = cfb.add_storage(doc.entries, "BinData")
    cfb.add_stream(doc.entries, "BIN%04X.png" % bin_id, R.compress(raw) if doc.compressed else raw, parent_sid=store)
    level = recs[R.index_paragraphs(recs)[local]]["level"]
    nw, nh = pw * P.PX_TO_HWPUNIT, ph * P.PX_TO_HWPUNIT
    pic = P.build_picture_records(bin_id, nw, nh, w, h, level)
    # hwpkit 은 견본 그림에서 크기만 고친다. 배율, 자르기, 번호는 견본 값이 남으므로 여기서 맞춘다
    head, shape, body = (bytearray(r["body"]) for r in pic)
    number = random.randrange(1, 2**31)
    # 글 앞으로, 세로는 문단 기준, 다른 그림과 겹쳐도 됨. 표 안에서는 칸을 기준으로 삼게 한다
    flags = 2 << 3 | base << 8 | side << 10 | boxed << 13 | 1 << 14 | 4 << 15 | 2 << 18 | 3 << 21 | 1 << 26
    struct.pack_into("<Iii", head, 4, flags, y, x)
    struct.pack_into("<i", head, 24, 100)
    struct.pack_into("<I", head, 36, number)
    struct.pack_into("<ii", shape, 8, 0, 0)
    struct.pack_into("<ii", shape, 42, w // 2, h // 2)
    struct.pack_into("<18d", shape, 52, 1, 0, 0, 0, 1, 0, w / nw, 0, 0, 0, h / nh, 0, 1, 0, 0, 0, 1, 0)
    struct.pack_into("<4i", body, 44, 0, 0, nw, nh)
    struct.pack_into("<I4xII", body, 74, number, nw, nh)
    for r, new in zip(pic, (head, shape, body)):
        r["body"] = bytes(new)
    P.anchor_picture(recs, local, pic)
    doc._dirty_sections.add(spos)


def _float_hwpx(doc, i, png, pw, ph, w, h, x, y, base, side, boxed):
    doc.place_image(i, png, width_mm=w * 25.4 / 7200)
    pic = doc._paras[i][1].first.findall(f"{HP}run/{HP}pic")[-1]
    pic.set("textWrap", "IN_FRONT_OF_TEXT")
    pic.set("zOrder", "100")
    pos = pic.find(HP + "pos")
    for k, v in {
        "treatAsChar": "0", "flowWithText": "1" if boxed else "0", "allowOverlap": "1", "vertRelTo": "PARA", "horzRelTo": {2: "COLUMN", 3: "PARA"}[base],
        "vertAlign": "TOP", "horzAlign": ("LEFT", "CENTER", "RIGHT")[side],
        "vertOffset": str(y & 0xFFFFFFFF), "horzOffset": str(x & 0xFFFFFFFF),
    }.items():
        pos.set(k, v)
