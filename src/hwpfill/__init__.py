"""hwpfill - 신청서 양식(.hwp .hwpx)의 빈칸을 채우고 서명을 얹는다. 한글 프로그램이 없어도 된다."""
from .core import Cell, blanks, cells, check_boxes, fill, set_date
from .labels import load_values, normalize
from .signature import sign, spots

__version__ = "0.1.0"
__all__ = ["Cell", "blanks", "cells", "check_boxes", "fill", "load_values", "normalize", "set_date", "sign", "spots", "__version__"]
