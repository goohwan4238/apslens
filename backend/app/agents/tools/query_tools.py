"""Query-related tools for the SQL agent."""

import re
import time
from typing import Any, Dict, List, Tuple

from langchain_core.tools import tool

from app.services.database import execute_query


# Dangerous SQL patterns to block
# Note: SQL comments (-- and /*) are allowed for SELECT-only queries
# since they cannot cause harm in read-only operations
DANGEROUS_PATTERNS = [
    r"\bINSERT\b",
    r"\bUPDATE\b",
    r"\bDELETE\b",
    r"\bDROP\b",
    r"\bTRUNCATE\b",
    r"\bALTER\b",
    r"\bCREATE\b",
    r"\bGRANT\b",
    r"\bREVOKE\b",
    r"\bEXEC\b",
    r"\bEXECUTE\b",
    r";\s*\w",  # Multiple statements
]


def check_sql_safety(sql: str) -> Tuple[bool, List[str]]:
    """
    Check if SQL query is safe to execute.

    Args:
        sql: SQL query string

    Returns:
        Tuple of (is_safe, list of issues)
    """
    issues = []
    sql_upper = sql.upper()

    for pattern in DANGEROUS_PATTERNS:
        if re.search(pattern, sql_upper, re.IGNORECASE):
            issues.append(f"Forbidden pattern detected: {pattern}")

    # Check if it starts with SELECT or WITH (for CTEs)
    sql_start = sql_upper.strip()
    if not (sql_start.startswith("SELECT") or sql_start.startswith("WITH")):
        issues.append("Only SELECT queries are allowed (WITH/CTE syntax is also supported)")

    return len(issues) == 0, issues


def check_sql_syntax(sql: str) -> Tuple[bool, List[str]]:
    """
    Basic SQL syntax validation.

    Args:
        sql: SQL query string

    Returns:
        Tuple of (is_valid, list of errors)
    """
    errors = []
    sql_stripped = sql.strip()

    # Check for empty query
    if not sql_stripped:
        errors.append("Empty SQL query")
        return False, errors

    # Check for balanced parentheses
    if sql_stripped.count("(") != sql_stripped.count(")"):
        errors.append("Unbalanced parentheses")

    # Check for balanced quotes
    single_quotes = sql_stripped.count("'")
    if single_quotes % 2 != 0:
        errors.append("Unbalanced single quotes")

    # Check for SELECT ... FROM pattern (also handles WITH/CTE)
    sql_upper = sql_stripped.upper()
    if sql_upper.startswith("SELECT") or sql_upper.startswith("WITH"):
        if "FROM" not in sql_upper:
            errors.append("SELECT query missing FROM clause")
        # CTE must contain SELECT
        if sql_upper.startswith("WITH") and "SELECT" not in sql_upper:
            errors.append("CTE (WITH) must contain a SELECT statement")

    return len(errors) == 0, errors


def check_column_existence(sql: str, schema_context: str) -> Tuple[bool, List[str], Dict[str, List[str]]]:
    """
    SQL에서 사용된 컬럼이 스키마 컨텍스트에 존재하는지 검증합니다.

    Args:
        sql: SQL query string
        schema_context: 스키마 정보 문자열 (format_schema_context에서 생성된 형식)

    Returns:
        Tuple of (is_valid, list of errors, dict of invalid columns by table)
    """
    if not schema_context or not sql:
        return True, [], {}

    # ========================================================================
    # 1. 스키마 컨텍스트에서 테이블-컬럼 매핑 추출
    # ========================================================================
    # format_schema_context 형식:
    # **Table: table_name** (relevance: 0.xx)
    # Columns: col1 (type), col2 (type), ...
    table_columns: Dict[str, set] = {}
    current_table = None

    for line in schema_context.split("\n"):
        line = line.strip()

        # 테이블명 추출: **Table: table_name**
        table_match = re.match(r'\*\*Table:\s*(\w+)\*\*', line)
        if table_match:
            current_table = table_match.group(1).lower()
            table_columns[current_table] = set()
            continue

        # 컬럼 추출: Columns: col1 (type), col2 (type), ...
        # 또는 Columns: col1,col2,col3 (쉼표 구분, 타입 없음)
        # 또는 - column_name (type): description
        if current_table:
            col_line_match = re.match(r'Columns:\s*(.+)', line)
            if col_line_match:
                col_str = col_line_match.group(1)
                # 방법 1: col1 (type), col2 (type) 형식 파싱
                col_matches = re.findall(r'(\w+)\s*\([^)]*\)', col_str)

                # 방법 2: 쉼표 구분 포맷 (col,col,col) - 타입 정보가 없는 경우
                if not col_matches:
                    col_matches = [c.strip() for c in col_str.split(',') if c.strip()]

                for col in col_matches:
                    table_columns[current_table].add(col.lower())
            else:
                # - column_name (type): description 형식
                col_match = re.match(r'-\s*(\w+)\s*\([^)]*\)', line)
                if col_match:
                    table_columns[current_table].add(col_match.group(1).lower())

    if not table_columns:
        # 스키마 정보를 파싱할 수 없으면 검증 통과
        return True, [], {}

    # ========================================================================
    # 2. SQL에서 테이블 별칭(alias) 매핑 추출
    # ========================================================================
    # FROM table_name alias 또는 FROM table_name AS alias
    # JOIN table_name alias 또는 JOIN table_name AS alias
    alias_to_table: Dict[str, str] = {}
    sql_upper = sql.upper()
    sql_normalized = re.sub(r'\s+', ' ', sql)  # 공백 정규화

    # FROM/JOIN 절에서 테이블과 별칭 추출
    # 패턴: FROM|JOIN table_name [AS] alias
    table_alias_pattern = r'(?:FROM|JOIN)\s+(\w+)(?:\s+(?:AS\s+)?(\w+))?'
    for match in re.finditer(table_alias_pattern, sql_normalized, re.IGNORECASE):
        table_name = match.group(1).lower()
        alias = match.group(2).lower() if match.group(2) else table_name
        # 테이블명과 별칭 모두 매핑
        alias_to_table[alias] = table_name
        alias_to_table[table_name] = table_name

    # ========================================================================
    # 3. SQL에서 컬럼 참조 추출 및 검증
    # ========================================================================
    errors = []
    invalid_columns: Dict[str, List[str]] = {}

    # 컬럼 참조 패턴: alias.column 또는 table.column
    # SELECT, WHERE, GROUP BY, ORDER BY, HAVING, ON 절에서 컬럼 참조 추출
    column_ref_pattern = r'(\w+)\.(\w+)'

    for match in re.finditer(column_ref_pattern, sql_normalized):
        table_or_alias = match.group(1).lower()
        column_name = match.group(2).lower()

        # 함수 호출은 무시 (예: COUNT, SUM 등)
        if table_or_alias.upper() in ('COUNT', 'SUM', 'AVG', 'MIN', 'MAX', 'COALESCE',
                                       'NVL', 'DECODE', 'CASE', 'CAST', 'TO_CHAR',
                                       'TO_DATE', 'TO_NUMBER', 'TRUNC', 'ROUND',
                                       'SUBSTR', 'UPPER', 'LOWER', 'TRIM', 'LENGTH',
                                       'ROW_NUMBER', 'RANK', 'DENSE_RANK', 'LAG', 'LEAD',
                                       'EXTRACT', 'DATE_TRUNC', 'LISTAGG', 'STRING_AGG'):
            continue

        # 별칭을 실제 테이블명으로 변환
        actual_table = alias_to_table.get(table_or_alias, table_or_alias)

        # 테이블이 스키마에 있는지 확인
        if actual_table not in table_columns:
            # 스키마에 없는 테이블 참조 - 이건 다른 이유일 수 있음 (서브쿼리 등)
            continue

        # 컬럼이 해당 테이블에 있는지 확인
        if column_name not in table_columns[actual_table]:
            error_msg = f"컬럼 '{column_name}'이(가) 테이블 '{actual_table}'에 존재하지 않습니다."

            # 유사한 컬럼 제안
            similar_cols = [c for c in table_columns[actual_table]
                           if column_name in c or c in column_name or
                           _levenshtein_distance(column_name, c) <= 2]
            if similar_cols:
                error_msg += f" 혹시 다음 컬럼을 의미하셨나요? {', '.join(similar_cols)}"

            if error_msg not in errors:  # 중복 에러 방지
                errors.append(error_msg)

            if actual_table not in invalid_columns:
                invalid_columns[actual_table] = []
            if column_name not in invalid_columns[actual_table]:
                invalid_columns[actual_table].append(column_name)

    is_valid = len(errors) == 0
    return is_valid, errors, invalid_columns


def _levenshtein_distance(s1: str, s2: str) -> int:
    """두 문자열 간의 편집 거리(Levenshtein distance) 계산."""
    if len(s1) < len(s2):
        return _levenshtein_distance(s2, s1)

    if len(s2) == 0:
        return len(s1)

    previous_row = range(len(s2) + 1)
    for i, c1 in enumerate(s1):
        current_row = [i + 1]
        for j, c2 in enumerate(s2):
            insertions = previous_row[j + 1] + 1
            deletions = current_row[j] + 1
            substitutions = previous_row[j] + (c1 != c2)
            current_row.append(min(insertions, deletions, substitutions))
        previous_row = current_row

    return previous_row[-1]


@tool
def validate_sql(sql: str) -> Dict[str, Any]:
    """
    Validate SQL query for safety and syntax.

    Args:
        sql: SQL query string to validate

    Returns:
        Dictionary with validation results
    """
    # Safety check
    is_safe, safety_issues = check_sql_safety(sql)

    # Syntax check
    is_valid_syntax, syntax_errors = check_sql_syntax(sql)

    is_valid = is_safe and is_valid_syntax
    all_errors = safety_issues + syntax_errors

    return {
        "is_valid": is_valid,
        "is_safe": is_safe,
        "safety_issues": safety_issues,
        "syntax_errors": syntax_errors,
        "all_errors": all_errors,
    }


@tool
async def execute_sql(sql: str, timeout: int = 30) -> Dict[str, Any]:
    """
    Execute a validated SQL query.

    Args:
        sql: SQL query to execute
        timeout: Query timeout in seconds

    Returns:
        Query execution results
    """
    # Validate before execution
    validation = validate_sql.invoke(sql)
    if not validation["is_valid"]:
        return {
            "success": False,
            "error": f"Validation failed: {', '.join(validation['all_errors'])}",
            "data": [],
            "columns": [],
            "row_count": 0,
            "execution_time_ms": 0,
        }

    start_time = time.time()

    try:
        result = await execute_query(sql, timeout=timeout)
        execution_time_ms = int((time.time() - start_time) * 1000)

        return {
            "success": True,
            "error": None,
            "data": result["data"],
            "columns": [c["name"] for c in result["columns"]],
            "row_count": result["row_count"],
            "execution_time_ms": execution_time_ms,
        }
    except Exception as e:
        execution_time_ms = int((time.time() - start_time) * 1000)
        return {
            "success": False,
            "error": str(e),
            "data": [],
            "columns": [],
            "row_count": 0,
            "execution_time_ms": execution_time_ms,
        }
