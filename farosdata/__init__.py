"""faros-insights — faros.co INSIGHT 글의 수치를 재현하는 코드.

공개 데이터(한국은행 ECOS, St. Louis Fed FRED, 금융감독원 DART)만 쓴다.
고객사 데이터는 들어 있지 않다.
"""

from farosdata.dart import DartClient, DartError
from farosdata.ecos import EcosClient, EcosError, Observation
from farosdata.fred import FredClient, FredError
from farosdata.stats import diff, pearson_r

__version__ = "0.1.0"

__all__ = [
    "DartClient",
    "DartError",
    "EcosClient",
    "EcosError",
    "Observation",
    "FredClient",
    "FredError",
    "pearson_r",
    "diff",
]
