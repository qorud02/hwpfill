"""칸 이름을 서로 맞춰 본다. '전 화', '전화번호', '연락처(전화)'는 같은 칸이다."""
from __future__ import annotations

import csv
import json
import os
import re
from typing import Dict, Optional, Tuple

GROUPS = {
    "회사 이름": "상호 상호명 업체명 회사명 기업명 법인명 기관명 단체명 사업체명 업체명칭 회사이름 기관단체명 신청기업 신청기관 상호또는법인명 상호법인명",
    "대표자": "대표자 대표자명 대표자성명 대표 대표이사 대표이름 대표자이름",
    "사업자등록번호": "사업자등록번호 사업자번호 사업자등록증번호",
    "법인등록번호": "법인등록번호 법인번호",
    "이름": "성명 이름 신청인 신청자 신청인성명 신청자명 신청자성명 참가자 참가자명 지원자 지원자명 담당자 담당자명 담당자성명",
    "직위": "직위 직책 직급 담당자직위",
    "생년월일": "생년월일 출생일",
    "주소": "주소 소재지 사업장소재지 사업장주소 회사주소 본사소재지 본점소재지 현주소 자택주소 거주지",
    "우편번호": "우편번호",
    "전화": "전화 전화번호 대표전화 회사전화 사무실전화 유선전화 일반전화",
    "휴대전화": "휴대전화 휴대폰 핸드폰 휴대전화번호 휴대폰번호 연락처 이동전화 비상연락처",
    "팩스": "팩스 팩스번호 FAX 전송",
    "이메일": "이메일 전자우편 EMAIL 메일 메일주소 이메일주소 전자우편주소",
    "홈페이지": "홈페이지 누리집 웹사이트 홈페이지주소",
    "설립일": "설립일 설립연월일 개업일 개업연월일 창립일 설립일자",
    "업태": "업태",
    "종목": "종목 업종 주생산품 주요사업",
}


def normalize(s: str) -> str:
    """띄어쓰기와 괄호, 기호를 뺀 칸 이름."""
    s = re.sub(r"\([^)]*\)|（[^）]*）", "", s or "")
    return re.sub(r"[\s:：·ㆍ・*※\-_/.,<>\[\]①-⑳■□○●]|^\d+", "", s).upper()


ALIAS = {normalize(w): group for group, words in GROUPS.items() for w in [group] + words.split()}


def find_value(label: str, values: Dict[str, str]) -> Optional[str]:
    """칸 이름에 맞는 값을 찾는다. 똑같은 이름이 먼저고, 그다음이 비슷한 이름이다."""
    key = normalize(label)
    if not key:
        return None
    own = {normalize(k): v for k, v in values.items() if v not in (None, "")}
    if key in own:
        return own[key]
    inside = re.search(r"\(([^)]*)\)", label)  # '연락처(휴대폰)'은 괄호 안도 본다
    for k in [key] + ([normalize(inside.group(1))] if inside else []):
        group = ALIAS.get(k)
        if group:
            for name, v in own.items():
                if ALIAS.get(name) == group:
                    return v
    return None


def load_values(path: str) -> Tuple[Dict[str, str], Dict[str, str]]:
    """값 파일을 읽는다. 엑셀·CSV는 '항목, 값, 위치' 세 열이고 위치는 비워도 된다.

    돌려주는 것: ({항목: 값}, {위치: 값})
    """
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        with open(path, encoding="utf-8-sig") as f:
            return {str(k): str(v) for k, v in json.load(f).items() if v not in (None, "")}, {}
    if ext == ".csv":
        with open(path, encoding="utf-8-sig", newline="") as f:
            rows = [r for r in csv.reader(f)]
    elif ext == ".xlsx":
        import openpyxl

        wb = openpyxl.load_workbook(path, data_only=True)
        rows = [list(r) for r in wb.active.iter_rows(values_only=True)]
        wb.close()
    else:
        raise ValueError("값 파일은 .xlsx, .csv, .json 가운데 하나여야 합니다")
    values, places = {}, {}
    for r in rows:
        r = ["" if x is None else (x.strftime("%Y-%m-%d") if hasattr(x, "strftime") else str(x)).strip() for x in r] + ["", "", ""]
        name, value, where = r[0], r[1], r[2]
        if not value or (name, value) == ("항목", "값"):
            continue
        if re.fullmatch(r"\d+-\d+-\d+", where):
            places[where] = value
        elif name:
            values[name] = value
    return values, places
