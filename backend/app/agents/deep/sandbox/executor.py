"""Sandbox Executor for Python Analysis Code.

안전한 환경에서 Python 분석 코드를 실행합니다.

보안 기능:
- Import 화이트리스트
- 위험한 패턴 차단
- 실행 시간 제한
- 메모리 제한 (향후 구현)
"""

import ast
import logging
import re
import time
import traceback
from typing import Any, Dict, List, Optional, Tuple
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError

import pandas as pd
import numpy as np

logger = logging.getLogger(__name__)


# =============================================================================
# Configuration
# =============================================================================

ALLOWED_IMPORTS = [
    # Data manipulation
    "pandas",
    "numpy",
    # Statistics
    "scipy",
    "scipy.stats",
    "statsmodels",
    "statsmodels.api",
    "statsmodels.tsa",
    "statsmodels.tsa.seasonal",
    # Machine learning
    "sklearn",
    "sklearn.cluster",
    "sklearn.linear_model",
    "sklearn.preprocessing",
    "sklearn.ensemble",
    "sklearn.metrics",
    # Standard library (safe subset)
    "datetime",
    "json",
    "math",
    "statistics",
    "collections",
    "functools",
    "itertools",
    "operator",
    "re",
]

FORBIDDEN_PATTERNS = [
    # System access
    r"\bimport\s+os\b",
    r"\bimport\s+sys\b",
    r"\bimport\s+subprocess\b",
    r"\bimport\s+shutil\b",
    r"\bimport\s+pathlib\b",
    r"\bfrom\s+os\b",
    r"\bfrom\s+sys\b",
    r"\bfrom\s+subprocess\b",
    # File operations
    r"\bopen\s*\(",
    r"\bfile\s*\(",
    # Code execution
    r"\bexec\s*\(",
    r"\beval\s*\(",
    r"\bcompile\s*\(",
    r"\b__import__\s*\(",
    r"\bimportlib\b",
    r"\bgetattr\s*\(",
    r"\bsetattr\s*\(",
    r"\bdelattr\s*\(",
    # Network access
    r"\bimport\s+requests\b",
    r"\bimport\s+urllib\b",
    r"\bimport\s+socket\b",
    r"\bimport\s+http\b",
    r"\bfrom\s+requests\b",
    r"\bfrom\s+urllib\b",
    r"\bfrom\s+socket\b",
    # Dangerous builtins
    r"\bglobals\s*\(",
    r"\blocals\s*\(",
    r"\bvars\s*\(",
    r"\bdir\s*\(",
    r"\b__builtins__\b",
    r"\b__class__\b",
    r"\b__bases__\b",
    r"\b__subclasses__\b",
    r"\b__mro__\b",
]

DEFAULT_TIMEOUT_SECONDS = 30
DEFAULT_MAX_MEMORY_MB = 512


# =============================================================================
# Code Validation
# =============================================================================

def validate_code(code: str) -> Dict[str, Any]:
    """
    Python 코드의 안전성을 검증합니다.

    Args:
        code: 검증할 Python 코드

    Returns:
        Dict with keys: safe (bool), reason (str), warnings (list)
    """
    warnings = []

    # 1. 빈 코드 체크
    if not code or not code.strip():
        return {"safe": False, "reason": "빈 코드입니다.", "warnings": []}

    # 2. 위험한 패턴 검사
    for pattern in FORBIDDEN_PATTERNS:
        if re.search(pattern, code, re.IGNORECASE):
            return {
                "safe": False,
                "reason": f"금지된 패턴이 발견되었습니다: {pattern}",
                "warnings": [],
            }

    # 3. AST 파싱으로 구문 검증
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return {
            "safe": False,
            "reason": f"구문 오류: {e.msg} (line {e.lineno})",
            "warnings": [],
        }

    # 4. Import 검증
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                module_name = alias.name.split('.')[0]
                if module_name not in [m.split('.')[0] for m in ALLOWED_IMPORTS]:
                    return {
                        "safe": False,
                        "reason": f"허용되지 않은 모듈: {alias.name}",
                        "warnings": [],
                    }
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                module_name = node.module.split('.')[0]
                if module_name not in [m.split('.')[0] for m in ALLOWED_IMPORTS]:
                    return {
                        "safe": False,
                        "reason": f"허용되지 않은 모듈: {node.module}",
                        "warnings": [],
                    }

    # 5. 무한 루프 경고 (while True 패턴)
    for node in ast.walk(tree):
        if isinstance(node, ast.While):
            if isinstance(node.test, ast.Constant) and node.test.value is True:
                warnings.append("무한 루프 패턴 감지 (while True). 타임아웃이 적용됩니다.")

    return {"safe": True, "reason": "", "warnings": warnings}


# =============================================================================
# Sandbox Execution
# =============================================================================

def _create_safe_namespace(input_data: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    안전한 실행 네임스페이스를 생성합니다.
    """
    # 데이터프레임 생성
    try:
        df = pd.DataFrame(input_data) if input_data else pd.DataFrame()
    except Exception as e:
        logger.warning(f"Failed to create DataFrame: {e}")
        df = pd.DataFrame()

    namespace = {
        # 데이터
        "df": df,
        "data": input_data,
        # 결과 저장용
        "result": None,
        "viz_data": {},
        # 허용된 라이브러리
        "pd": pd,
        "np": np,
        "pandas": pd,
        "numpy": np,
        # 유틸리티
        "print": lambda *args, **kwargs: None,  # print 무시
        "len": len,
        "range": range,
        "enumerate": enumerate,
        "zip": zip,
        "map": map,
        "filter": filter,
        "sorted": sorted,
        "list": list,
        "dict": dict,
        "set": set,
        "tuple": tuple,
        "str": str,
        "int": int,
        "float": float,
        "bool": bool,
        "sum": sum,
        "min": min,
        "max": max,
        "abs": abs,
        "round": round,
        "isinstance": isinstance,
        "type": type,
        "hasattr": hasattr,
    }

    # scipy 추가 (선택적)
    try:
        import scipy
        import scipy.stats
        namespace["scipy"] = scipy
        namespace["stats"] = scipy.stats
    except ImportError:
        pass

    # sklearn 추가 (선택적)
    try:
        import sklearn
        from sklearn import cluster, linear_model, preprocessing, ensemble, metrics
        namespace["sklearn"] = sklearn
        namespace["KMeans"] = cluster.KMeans
        namespace["LinearRegression"] = linear_model.LinearRegression
        namespace["StandardScaler"] = preprocessing.StandardScaler
        namespace["IsolationForest"] = ensemble.IsolationForest
    except ImportError:
        pass

    # datetime 추가
    try:
        from datetime import datetime, timedelta, date
        namespace["datetime"] = datetime
        namespace["timedelta"] = timedelta
        namespace["date"] = date
    except ImportError:
        pass

    return namespace


def _execute_code_with_timeout(
    code: str,
    namespace: Dict[str, Any],
    timeout_seconds: int,
) -> Tuple[bool, Optional[str]]:
    """
    타임아웃과 함께 코드를 실행합니다.

    Returns:
        Tuple of (success, error_message)
    """
    def run_code():
        exec(code, namespace)
        return True

    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(run_code)
        try:
            future.result(timeout=timeout_seconds)
            return True, None
        except FuturesTimeoutError:
            return False, f"실행 시간이 {timeout_seconds}초를 초과했습니다."
        except Exception as e:
            error_msg = f"{type(e).__name__}: {str(e)}"
            tb = traceback.format_exc()
            logger.error(f"Code execution error: {tb}")
            return False, error_msg


async def execute_in_sandbox(
    code: str,
    input_data: List[Dict[str, Any]],
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    max_memory_mb: int = DEFAULT_MAX_MEMORY_MB,
) -> Dict[str, Any]:
    """
    안전한 샌드박스 환경에서 Python 코드를 실행합니다.

    Args:
        code: 실행할 Python 코드
        input_data: 입력 데이터 (df로 변환됨)
        timeout_seconds: 실행 시간 제한 (초)
        max_memory_mb: 메모리 제한 (MB, 현재 미구현)

    Returns:
        Dict with keys:
            - success: bool
            - result: Any (result 변수 값)
            - viz_data: Dict (viz_data 변수 값)
            - error: Optional[str]
            - execution_time_ms: int
            - warnings: List[str]
    """
    start_time = time.time()

    # 1. 코드 검증
    validation = validate_code(code)
    if not validation["safe"]:
        return {
            "success": False,
            "result": None,
            "viz_data": {},
            "error": validation["reason"],
            "execution_time_ms": 0,
            "warnings": [],
        }

    warnings = validation.get("warnings", [])

    # 2. 네임스페이스 생성
    namespace = _create_safe_namespace(input_data)

    # 3. 코드 실행
    success, error = _execute_code_with_timeout(code, namespace, timeout_seconds)

    execution_time_ms = int((time.time() - start_time) * 1000)

    if not success:
        return {
            "success": False,
            "result": None,
            "viz_data": {},
            "error": error,
            "execution_time_ms": execution_time_ms,
            "warnings": warnings,
        }

    # 4. 결과 추출
    result = namespace.get("result")
    viz_data = namespace.get("viz_data", {})

    # 결과 직렬화 가능 여부 확인
    try:
        # pandas/numpy 객체 변환
        if isinstance(result, pd.DataFrame):
            result = result.to_dict(orient="records")
        elif isinstance(result, pd.Series):
            result = result.to_dict()
        elif isinstance(result, np.ndarray):
            result = result.tolist()
        elif isinstance(result, (np.integer, np.floating)):
            result = float(result)
    except Exception as e:
        logger.warning(f"Result serialization warning: {e}")

    return {
        "success": True,
        "result": result,
        "viz_data": viz_data,
        "error": None,
        "execution_time_ms": execution_time_ms,
        "warnings": warnings,
    }


# =============================================================================
# Export
# =============================================================================

__all__ = [
    "execute_in_sandbox",
    "validate_code",
    "ALLOWED_IMPORTS",
]
