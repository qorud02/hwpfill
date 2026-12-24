"""hwpfill 명령."""
from __future__ import annotations

import argparse
import datetime
import os
import sys

from .core import blanks, check_boxes, fill, set_date
from .labels import GROUPS, load_values
from .signature import sign, spots

HELP = """신청서 양식(.hwp .hwpx)의 빈칸을 채웁니다.

  hwpfill 신청서.hwp                       빈칸 목록을 엑셀로 만듭니다
  hwpfill 신청서.hwp 값.xlsx               값을 채운 새 파일을 만듭니다
  hwpfill 신청서.hwp 값.xlsx --sign 서명.png --date --check 동의함
  hwpfill --new-profile 내정보.xlsx        한 번 적어 두고 계속 쓸 값 파일을 만듭니다
"""


def _sheet(path, rows, note):
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "값"
    ws.append(["항목", "값", "위치"])
    for r in rows:
        ws.append(list(r))
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="E8EEF7")
    for col, w in zip("ABCDE", (28, 52, 12, 4, 60)):
        ws.column_dimensions[col].width = w
    ws["E1"] = note
    for row in ws.iter_rows(min_row=2, min_col=2, max_col=2):
        row[0].number_format = "@"  # 010 이 10 으로 바뀌지 않게
    ws.freeze_panes = "A2"
    wb.save(path)


def main(argv=None) -> int:
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="hwpfill", description=HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("form", nargs="?", help="신청서 양식 .hwp 또는 .hwpx")
    ap.add_argument("values", nargs="?", help="값 파일 .xlsx .csv .json")
    ap.add_argument("-o", "--out", help="새 파일 이름")
    ap.add_argument("--sign", metavar="그림", help="서명란에 얹을 서명이나 도장 그림")
    ap.add_argument("--sign-at", metavar="글자", help="서명란을 알아볼 글자. 기본은 (서명 또는 인), (인) 등")
    ap.add_argument("--sign-scale", type=float, default=1.0, metavar="배율", help="서명 크기. 1.2 는 20% 크게".replace("%", "%%"))
    ap.add_argument("--sign-shift", type=float, nargs=2, default=(0, 0), metavar=("오른쪽", "아래"), help="서명을 옮길 거리(mm). 왼쪽과 위는 빼기 부호")
    ap.add_argument("--sign-skip", type=int, action="append", default=[], metavar="번호", help="서명하지 않을 서명란의 번호")
    ap.add_argument("--date", nargs="?", const="today", metavar="2026-01-31", help="빈 날짜를 채웁니다. 값을 안 적으면 오늘")
    ap.add_argument("--check", action="append", default=[], metavar="말", help="'□ 말'을 '☑ 말'로 바꿉니다. 여러 번 쓸 수 있습니다")
    ap.add_argument("--check-mark", default="☑", metavar="☑", help="체크 표시로 쓸 글자")
    ap.add_argument("--new-profile", metavar="파일.xlsx", help="자주 쓰는 항목이 적힌 빈 값 파일을 만듭니다")
    a = ap.parse_args(argv)

    if a.new_profile:
        _sheet(a.new_profile, [(g, "", "") for g in GROUPS], "값만 적으세요. 비워 둔 항목은 건너뜁니다. 주민등록번호나 비밀번호는 적어 두지 마세요.")
        print(f"만들었습니다: {a.new_profile}")
        return 0
    if not a.form:
        ap.print_help()
        return 2
    if a.values and a.form.lower().endswith((".xlsx", ".csv", ".json")):  # 두 파일을 함께 끌어다 놓으면 순서가 바뀔 수 있다
        a.form, a.values = a.values, a.form
    from hwpkit import open_document

    if not os.path.exists(a.form):
        print(f"파일이 없습니다: {a.form}", file=sys.stderr)
        return 1
    try:
        doc = open_document(a.form)
    except Exception as e:  # 암호·배포용 문서, 아주 오래된 한글 97 파일 등
        print(f"열 수 없는 파일입니다: {e}", file=sys.stderr)
        return 1
    stem, ext = os.path.splitext(a.form)

    if not (a.values or a.sign or a.date or a.check):
        left = blanks(doc)
        out = a.out or stem + "_빈칸.xlsx"
        _sheet(out, [(n, "", c.where) for n, c in left], "값을 적은 뒤 이 파일을 신청서와 함께 넣으세요. 예: hwpfill 신청서.hwp 신청서_빈칸.xlsx")
        print(f"빈칸 {len(left)}개를 적었습니다: {out}")
        return 0

    try:
        values, places = load_values(a.values) if a.values else ({}, {})
        day = None if a.date in (None, "today") else datetime.date.fromisoformat(a.date)
    except (OSError, ValueError) as e:
        print(f"값 파일이나 날짜를 읽을 수 없습니다: {e}", file=sys.stderr)
        return 1
    done = fill(doc, values, places)
    print(f"채운 칸 {len(done)}개")
    for name, box, v in done:
        print(f"  {name} ← {v if len(v) < 40 else v[:38] + '…'}")
    if a.check:
        ok = check_boxes(doc, a.check, a.check_mark)
        print("체크: " + (", ".join(ok) or "없음") + "".join(f"\n  못 찾은 말: {w}" for w in a.check if w not in ok))
    if a.date:
        d = set_date(doc, day)
        print("날짜: " + (", ".join(d) or "빈 날짜를 못 찾았습니다"))
    if a.sign:
        found = spots(doc, a.sign_at)
        try:
            sign(doc, a.sign, a.sign_at, a.sign_scale, tuple(a.sign_shift), a.sign_skip)
        except (OSError, ValueError) as e:
            print(f"서명 그림을 넣을 수 없습니다: {e}", file=sys.stderr)
            return 1
        if not found:
            print("서명란을 못 찾았습니다. --sign-at 으로 서명란 글자를 알려 주세요")
        else:
            print(f"서명란 {len(found)}곳. 다른 기관이 서명할 곳이 있으면 --sign-skip 번호 로 빼세요")
            for n, (i, t) in enumerate(found, 1):
                note = "  건너뜀" if n in a.sign_skip else "  칸이 좁아 작게 넣었습니다" if i in doc.small_signs else ""
                print(f"  {n}) {' '.join(t.split())[-40:]}{note}")
    out = a.out or f"{stem}_채움{ext}"
    if os.path.abspath(out) == os.path.abspath(a.form):
        print("원본에는 덮어쓰지 않습니다. 다른 이름을 적어 주세요", file=sys.stderr)
        return 1
    doc.save(out)
    left = blanks(open_document(out))
    if left:
        print(f"남은 빈칸 {len(left)}개: " + ", ".join(n for n, _c in left[:30]))
    print(f"저장했습니다: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
