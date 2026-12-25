# hwpfill

한글 신청서 양식(`.hwp` `.hwpx`)의 빈칸을 엑셀에 적은 값으로 채우고, 서명란에 서명을 얹는 도구입니다. 한글 프로그램이 없어도 되고 윈도우, 맥, 리눅스에서 똑같이 돌아갑니다.

![빈 양식과 채운 양식](https://raw.githubusercontent.com/qorud02/hwpfill/main/docs/before-after.png)

## 설치

```bash
pip install git+https://github.com/qorud02/hwpfill.git
```

파이썬이 없는 윈도우 컴퓨터에서는 [Releases](https://github.com/qorud02/hwpfill/releases)에서 `hwpfill.exe`를 받으면 됩니다. 신청서 파일을 `hwpfill.exe` 위에 끌어다 놓으면 빈칸 목록 엑셀이 생깁니다. 값을 적은 뒤 신청서와 엑셀을 함께 끌어다 놓으면 채운 파일이 생깁니다.

## 쓰는 법

### 처음 보는 양식 하나 채우기

```bash
hwpfill 신청서.hwp
```

`신청서_빈칸.xlsx`가 생깁니다. 빈칸 이름이 한 줄씩 적혀 있으니 옆 칸에 값만 적습니다.

```bash
hwpfill 신청서.hwp 신청서_빈칸.xlsx
```

`신청서_채움.hwp`가 생깁니다. 원본은 바뀌지 않습니다.

### 회사 정보를 한 번만 적어 두고 계속 쓰기

```bash
hwpfill --new-profile 내정보.xlsx
```

회사 이름, 주소, 전화 같은 항목이 적힌 엑셀이 생깁니다. 한 번 채워 두면 어떤 신청서에나 씁니다. 양식마다 칸 이름이 달라도 찾아 넣습니다. 예를 들어 `기업명`, `업체명`, `상호(법인명)`은 모두 회사 이름으로 봅니다.

```bash
hwpfill 신청서.hwp 내정보.xlsx --sign 서명.png --date --check 동의함
```

| 옵션 | 하는 일 |
|---|---|
| `--sign 서명.png` | `(서명 또는 인)`, `(인)` 같은 글자 위에 서명을 겹쳐 놓습니다. 흰 바탕은 투명하게 바꿉니다 |
| `--sign-skip 2` | 두 번째 서명란은 비워 둡니다. 다른 기관이 도장을 찍을 자리에 씁니다 |
| `--sign-shift 5 0` | 서명을 오른쪽으로 5mm 옮깁니다. 왼쪽과 위는 빼기 부호를 붙입니다 |
| `--date` | `2026년    월    일`처럼 비어 있는 날짜에 오늘을 넣습니다. `--date 2026-01-31`처럼 정할 수도 있습니다 |
| `--check 동의함` | `□ 동의함`을 `☑ 동의함`으로 바꿉니다. 여러 번 쓸 수 있습니다 |
| `-o 파일` | 새 파일 이름을 정합니다 |

끝나면 채운 칸과 남은 빈칸을 알려 줍니다.

## 지키는 것

- 이미 글자가 있는 칸은 고치지 않습니다.
- 값 파일에 없는 칸은 비워 둡니다. 비슷해 보인다고 짐작해서 넣지 않습니다.
- 파일을 밖으로 보내지 않습니다. 모든 일이 내 컴퓨터에서 끝납니다.

## 알아 둘 것

- 표 안의 칸만 채웁니다. `상호 :` 뒤에 바로 적는 양식은 아직 채우지 못합니다.
- 서명 자리는 한글 프로그램이 파일에 남긴 줄 정보로 계산합니다. 리브레오피스는 빈칸을 더 좁게 그려서 서명이 오른쪽으로 밀려 보일 수 있습니다.
- 표 칸 안의 서명은 칸 밖으로 나가지 않습니다. 좁은 칸에서는 서명이 칸에 맞춰 작아지고, 많이 작아지면 알려 줍니다.
- 글상자 안의 서명란은 건너뜁니다.
- 암호가 걸린 파일, 배포용 문서, 한글 97 이전 파일은 열지 못합니다.
- 값 파일에 주민등록번호나 비밀번호를 적어 두지 마세요.

공공기관과 대학이 올린 양식 40개로 시험했습니다. 40개 모두 채우고 저장한 뒤 다시 열어 값이 제자리에 있는지 확인했습니다. 그 가운데 6개는 폴라리스 오피스로 열어 서명 자리를 눈으로 확인했습니다. 한컴오피스 한글에서는 아직 확인하지 못했으니, 자리가 어긋나면 [이슈](https://github.com/qorud02/hwpfill/issues)로 알려 주세요.

## 파이썬에서 쓰기

```python
import hwpfill
from hwpkit import open_document

doc = open_document("신청서.hwp")
for name, box in hwpfill.blanks(doc):
    print(name, box.where)

hwpfill.fill(doc, {"회사 이름": "우리동네컴퍼니", "전화": "051-000-0000"})
hwpfill.sign(doc, "서명.png")
doc.save("신청서_채움.hwp")
```

문서를 읽고 쓰는 일은 [hwpkit](https://github.com/psychofict/hwpkit)이 합니다. hwpfill은 그 위에서 빈칸을 찾고, 칸 이름을 맞추고, 서명 자리를 계산합니다.

## English

`hwpfill` fills in Korean HWP and HWPX application forms from a spreadsheet and places a signature over the signature line, without Hancom Office. Run `hwpfill form.hwp` to list every blank in an Excel file, type the values, then run `hwpfill form.hwp form_빈칸.xlsx --sign sign.png`. Field names that differ between forms (for example 기업명, 업체명, 상호) are matched to the same value. Cells that already contain text are never changed, and nothing leaves your computer.

## 라이선스

MIT
