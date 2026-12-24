"""윈도우 실행 파일의 시작점. 파일을 끌어다 놓으면 창이 바로 닫히지 않게 기다린다."""
import sys

from hwpfill.cli import main

code = main()
if 2 <= len(sys.argv) <= 3 and sys.stdin is not None and sys.stdin.isatty():
    input("엔터를 누르면 닫힙니다.")
sys.exit(code)
