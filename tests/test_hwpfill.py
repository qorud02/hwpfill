import datetime
import os
import struct

import pytest
from hwpkit import open_document

import hwpfill
from hwpfill import cli
from hwpfill.core import Cell
from hwpfill.layout import Line, _read, line_places
from hwpfill.signature import _inside

EX = os.path.join(os.path.dirname(__file__), "..", "examples")
FORMS = [os.path.join(EX, "신청서_예시" + e) for e in (".hwp", ".hwpx")]
VALUES = {"회사 이름": "우리동네컴퍼니", "대표자": "홍길동", "전화": "051-000-0000", "이메일": "hello@example.com", "주소": "부산광역시 중구 예시로 1"}


@pytest.fixture(params=FORMS, ids=["hwp", "hwpx"])
def form(request):
    return request.param


def save(doc, tmp_path, form):
    out = str(tmp_path / ("out" + os.path.splitext(form)[1]))
    doc.save(out)
    return open_document(out)


def test_blanks(form):
    names = [n for n, _ in hwpfill.blanks(open_document(form))]
    assert names == ["기업명", "대표자", "사업자등록번호", "전 화", "주 소", "전자우편", "팩스번호", "신청 사유"]


def test_fill_matches_other_names_and_survives_saving(form, tmp_path):
    doc = open_document(form)
    done = hwpfill.fill(doc, VALUES)
    assert [n for n, _, _ in done] == ["기업명", "대표자", "전 화", "주 소", "전자우편"]
    again = save(doc, tmp_path, form)
    got = {c.where: c.text for c in hwpfill.cells(again)}
    assert got["1-1-2"] == "우리동네컴퍼니" and got["1-3-2"] == "부산광역시 중구 예시로 1"
    assert [n for n, _ in hwpfill.blanks(again)] == ["사업자등록번호", "팩스번호", "신청 사유"]


def test_filled_cell_is_left_alone(form):
    doc = open_document(form)
    hwpfill.fill(doc, {"참가 분야": "번역"})
    assert "문서 작성" in next(c.text for c in hwpfill.cells(doc) if c.where == "1-5-2")


def test_place_wins_over_name(form):
    doc = open_document(form)
    hwpfill.fill(doc, {"전화": "051"}, {"1-2-4": "070-1111-2222"})
    assert next(c.text for c in hwpfill.cells(doc) if c.where == "1-2-4") == "070-1111-2222"


def test_check_and_date(form, tmp_path):
    doc = open_document(form)
    assert hwpfill.check_boxes(doc, ["동의함", "없는 말"]) == ["동의함"]
    assert hwpfill.set_date(doc, datetime.date(2026, 1, 5)) == ["2026년 1월 5일"]
    text = "\n".join(t for _, t in save(doc, tmp_path, form).paragraphs())
    assert "☑ 동의함" in text and "□ 동의하지 않음" in text
    assert "2026년" in text and " 1 " in text and " 5 " in text


def test_sign_floats_over_the_anchor(form, tmp_path):
    doc = open_document(form)
    before = [t for _, t in doc.paragraphs()]
    spots = hwpfill.sign(doc, os.path.join(EX, "서명_예시.png"))
    assert len(spots) == 1 and "서명 또는 인" in before[spots[0]]
    again = save(doc, tmp_path, form)
    assert [t for _, t in again.paragraphs()] == before  # 글은 그대로다


def test_sign_can_skip_a_place(form):
    doc = open_document(form)
    assert len(hwpfill.spots(doc)) == 1
    assert hwpfill.sign(doc, os.path.join(EX, "서명_예시.png"), skip=[1]) == []


def _pictures(doc):
    """(매단 문단, 칸 기준인지, 세로, 가로, 폭, 높이, 그려지는 폭)"""
    out = []
    if hasattr(doc, "_trees"):
        hp = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
        for i, (_s, p) in enumerate(doc._paras):
            for pic in p.first.findall(f"{hp}run/{hp}pic"):
                pos, size = pic.find(hp + "pos"), pic.find(hp + "sz")
                w, h = int(size.get("width")), int(size.get("height"))
                out.append((i, pos.get("flowWithText") == "1", int(pos.get("vertOffset")), int(pos.get("horzOffset")), w, h, w))
        return out
    from hwpkit import records as R

    recs = doc._sections[0][1]
    heads = R.index_paragraphs(recs)
    for k, r in enumerate(recs):
        if r["tag"] == 0x47 and r["body"][:4] == b" osg":
            flags, y, x, w, h = struct.unpack_from("<Iiiii", r["body"], 4)
            shape = recs[k + 1]["body"]
            native, scale = struct.unpack_from("<I", shape, 20)[0], struct.unpack_from("<d", shape, 100)[0]
            out.append((max(n for n, at in enumerate(heads) if at < k), bool(flags >> 13 & 1), y, x, w, h, round(native * scale)))
    return out


def _with_sign_cell(form, tops):
    """신청 사유 칸을 '대표자 (인)' 으로 바꾸고 줄 자리를 적어 둔 문서."""
    doc = open_document(form)
    box = [c for n, c in hwpfill.blanks(doc) if n == "신청 사유"][0]
    line_places(doc)
    doc.inject_text(box.paras[0], "대표자            (인)")
    doc._hwpfill_lines[box.paras[0]] = [Line(0, t, 1100, 0, box.width) for t in tops]
    return doc, box


def test_sign_stays_inside_the_cell(form, tmp_path):
    doc, box = _with_sign_cell(form, [0])
    assert box.width > 0 and box.height > 0
    assert box.paras[0] in hwpfill.sign(doc, os.path.join(EX, "서명_예시.png"))
    again = save(doc, tmp_path, form)
    inside = [p for p in _pictures(again) if p[1]]
    assert len(inside) == 1  # 본문에 있는 서명란은 쪽 기준 그대로다
    at, _boxed, y, x, w, h, drawn = inside[0]
    assert at in box.paras and x >= 0 and y >= 0
    assert x + w <= box.width and h <= box.height
    assert abs(drawn - w) <= 1  # 견본 그림의 배율이 남아 있으면 안 된다


def test_sign_hangs_from_the_line_above():
    cell = Cell(0, 0, 0, paras=[4, 5, 6], width=20000, height=9000)
    seg = [[]] * 4 + [[Line(0, t, 1000, 0, 20000)] for t in (0, 1600, 3200)]
    assert _inside(cell, seg, 6, 18000, -800, 5000, 2600) == (5, 15000, 800)  # 오른쪽 끝에 맞추고 윗줄에 매단다
    assert _inside(cell, seg, 4, 100, -800, 5000, 2600) == (4, 100, 0)  # 첫 줄보다 위로 가지 않는다
    seg[5], seg[6] = [Line(0, 0, 1000, 0, 20000)], [Line(0, 1600, 1000, 0, 20000)]  # 칸이 다음 쪽으로 이어졌다
    assert _inside(cell, seg, 6, 100, -800, 5000, 2600) == (5, 100, 800)
    assert _inside(cell, seg, 5, 100, -800, 5000, 2600) == (5, 100, 0)
    seg[6] = []  # 줄 자리가 지워진 파일
    assert _inside(cell, seg, 6, 100, -800, 5000, 2600) == (6, 100, 0)


def test_lines_survive_the_signature(form, tmp_path):
    doc, box = _with_sign_cell(form, [0])
    before = _read(doc)
    hwpfill.sign(doc, os.path.join(EX, "서명_예시.png"))
    assert _read(doc) == before


def test_birth_date_label_is_not_a_date(tmp_path):
    from hwpfill.core import set_date

    class Doc:
        _hwpfill_lines = []
        text = ["생 년 월 일 :      년   월   일", "계약기간  2026년   월   일까지", "2026년   월   일", "20  년  월  일"]

        def paragraphs(self):
            return enumerate(list(self.text))

        def swap_in_para_text(self, i, old, new):
            assert len(old) == len(new)
            self.text[i] = self.text[i].replace(old, new, 1)

    doc = Doc()
    set_date(doc, datetime.date(2026, 12, 25))
    assert doc.text == ["생 년 월 일 :      년   월   일", "계약기간  2026년   월   일까지", "2026년 12월 25일", "2026년12월25일"]


@pytest.mark.parametrize("name", ["values.csv", "values.json", "values.xlsx"])
def test_value_files(name, tmp_path):
    path = tmp_path / name
    if name.endswith(".csv"):
        path.write_text("항목,값,위치\n회사 이름,우리동네컴퍼니,\n아무 칸,010,1-2-4\n", encoding="utf-8-sig")
    elif name.endswith(".json"):
        path.write_text('{"회사 이름": "우리동네컴퍼니"}', encoding="utf-8")
    else:
        import openpyxl

        wb = openpyxl.Workbook()
        for r in [["항목", "값", "위치"], ["회사 이름", "우리동네컴퍼니", None], ["아무 칸", "010", "1-2-4"]]:
            wb.active.append(r)
        wb.save(path)
    values, places = hwpfill.load_values(str(path))
    assert values == {"회사 이름": "우리동네컴퍼니"}
    assert places == ({} if name.endswith(".json") else {"1-2-4": "010"})


def test_command(form, tmp_path, capsys):
    src = tmp_path / os.path.basename(form)
    src.write_bytes(open(form, "rb").read())
    assert cli.main([str(src)]) == 0
    sheet = tmp_path / "신청서_예시_빈칸.xlsx"
    import openpyxl

    wb = openpyxl.load_workbook(sheet)
    wb.active["B2"] = "우리동네컴퍼니"
    wb.save(sheet)
    out = tmp_path / ("새 신청서" + src.suffix)
    assert cli.main([str(src), str(sheet), "-o", str(out), "--sign", os.path.join(EX, "서명_예시.png"), "--date", "2026-12-25"]) == 0
    said = capsys.readouterr().out
    assert "채운 칸 1개" in said and "서명란 1곳" in said and "남은 빈칸 7개" in said
    assert cli.main([str(sheet), str(src), "-o", str(out)]) == 0  # 순서가 바뀌어도 된다
    assert cli.main([str(src), str(sheet), "-o", str(src)]) == 1  # 원본에는 덮어쓰지 않는다
    assert src.read_bytes() == open(form, "rb").read()


def test_bad_file(tmp_path, capsys):
    p = tmp_path / "a.hwp"
    p.write_bytes(b"not a document")
    assert cli.main([str(p)]) == 1
    assert "열 수 없는 파일" in capsys.readouterr().err
