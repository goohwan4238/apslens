"""Visualization tools for the SQL agent."""

import re
from typing import Any, Dict, List, Optional

from langchain_core.tools import tool


def analyze_data_characteristics(
    columns: List[str],
    data: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Analyze data characteristics to recommend visualization.

    Args:
        columns: Column names
        data: Query result data

    Returns:
        Data characteristics analysis
    """
    if not data or not columns:
        return {"type": "empty", "numeric_columns": [], "categorical_columns": []}

    numeric_columns = []
    categorical_columns = []
    date_columns = []
    identifier_columns = []  # ID, code, number-like columns

    # Sample first row to determine types
    sample = data[0]

    for col in columns:
        value = sample.get(col)
        if value is None:
            continue

        col_lower = col.lower()

        # Detect identifier columns (IDs, codes, numbers used as identifiers)
        is_identifier = (
            col_lower.endswith('_id') or
            col_lower == 'id' or
            col_lower.endswith('_code') or
            col_lower.endswith('_no') or
            col_lower.endswith('_number') or
            col_lower in ('code', 'no', 'number', 'seq', 'idx')
        )

        # Detect name/description columns (typically for display, not aggregation)
        is_name_column = (
            col_lower.endswith('_name') or
            col_lower == 'name' or
            col_lower.endswith('_desc') or
            col_lower == 'description' or
            col_lower == 'title'
        )

        if isinstance(value, (int, float)):
            if is_identifier:
                identifier_columns.append(col)
            else:
                numeric_columns.append(col)
        elif isinstance(value, str):
            # Check if it looks like a date (improved detection)
            # Date patterns: YYYY-MM, YYYY-MM-DD, YYYY/MM, etc.
            date_patterns = [
                r'^\d{4}-\d{2}$',          # YYYY-MM (2025-12)
                r'^\d{4}-\d{2}-\d{2}',     # YYYY-MM-DD or with time
                r'^\d{4}/\d{2}$',          # YYYY/MM
                r'^\d{4}/\d{2}/\d{2}',     # YYYY/MM/DD or with time
                r'^\d{2}-\d{2}-\d{4}',     # DD-MM-YYYY
                r'^\d{2}/\d{2}/\d{4}',     # DD/MM/YYYY
            ]
            is_date = any(re.match(pattern, value) for pattern in date_patterns)

            # Also check column name hints for date/time
            # Strong hints: column name is exactly or primarily a time indicator
            strong_time_hints = ['월', 'month', 'year', '년', '년월', 'yearmonth', 'period', '기간', '분기', 'quarter']
            # Exact match hints: column name that exactly matches these should be date
            exact_time_columns = ['월', '년', '연도', '분기', '년월', 'month', 'year', 'quarter']
            # Weak hints: need separator in value to confirm
            weak_time_hints = ['date', '일', 'day', 'time']

            # Exact match: column name is exactly a time column
            if not is_date:
                if col in exact_time_columns or col.lower() in exact_time_columns:
                    is_date = True

            # Strong hint: column name matches time indicators (no separator needed)
            if not is_date:
                col_clean = col_lower.replace('_', '').replace(' ', '')
                if col_clean in strong_time_hints or col == '월':
                    is_date = True
                elif any(hint in col_lower for hint in strong_time_hints):
                    is_date = True

            # Weak hint: need separator in value
            if not is_date and any(hint in col_lower for hint in weak_time_hints):
                if any(sep in value for sep in ["-", "/"]):
                    is_date = True

            if is_date:
                date_columns.append(col)
            elif is_identifier:
                identifier_columns.append(col)
            else:
                categorical_columns.append(col)

    row_count = len(data)
    column_count = len(columns)

    # Detect if this looks like a detail/list query vs aggregation
    # List queries: many columns, has identifiers, has name columns
    # Aggregation queries: few columns, has metrics, grouped data
    has_identifiers = len(identifier_columns) > 0
    has_name_cols = any(
        col.lower().endswith('_name') or col.lower() == 'name'
        for col in columns
    )

    # Check if numeric data has meaningful variance (for chart worthiness)
    has_meaningful_variance = False
    if numeric_columns and len(data) >= 2:
        for num_col in numeric_columns[:2]:  # Check first 2 numeric columns
            values = [row.get(num_col, 0) for row in data if row.get(num_col) is not None]
            if values:
                min_val, max_val = min(values), max(values)
                # Variance is meaningful if max is at least 20% different from min
                if max_val > 0 and (max_val - min_val) / max_val > 0.2:
                    has_meaningful_variance = True
                    break

    # Determine if this is list-like data (should prefer table)
    is_list_data = (
        (has_identifiers and has_name_cols) or  # Has ID + name pattern
        column_count >= 5 or  # Many columns
        (has_identifiers and column_count >= 4) or  # ID with several columns
        (len(categorical_columns) >= 3)  # Multiple text columns
    )

    # Determine if this looks like aggregated/summary data (good for charts)
    is_aggregation = (
        column_count <= 3 and  # Few columns
        len(numeric_columns) >= 1 and  # Has metrics
        not has_identifiers and  # No IDs (aggregated away)
        row_count <= 20  # Reasonable size for chart
    )

    return {
        "row_count": row_count,
        "column_count": column_count,
        "numeric_columns": numeric_columns,
        "categorical_columns": categorical_columns,
        "date_columns": date_columns,
        "identifier_columns": identifier_columns,
        "has_aggregation": is_aggregation,
        "is_time_series": len(date_columns) >= 1 and len(numeric_columns) >= 1 and not is_list_data,
        "is_comparison": len(categorical_columns) >= 1 and len(numeric_columns) >= 1,
        "is_list_data": is_list_data,
        "has_meaningful_variance": has_meaningful_variance,
    }


@tool
def recommend_chart(columns: List[str], data: List[Dict[str, Any]]) -> str:
    """
    Recommend the best chart type based on query results.

    Uses smart heuristics to determine when charts add value vs when tables are better.

    Decision priority:
    1. List/detail data → TABLE (employee lists, logs, records with IDs)
    2. No meaningful variance → TABLE (all values similar)
    3. Empty/large data → TABLE
    4. Aggregated time series → LINE
    5. Aggregated comparison → BAR or PIE
    6. Default → TABLE

    Args:
        columns: Column names from query result
        data: Query result data

    Returns:
        Recommended chart type: 'bar', 'line', 'pie', 'table', 'scatter'
    """
    analysis = analyze_data_characteristics(columns, data)

    row_count = analysis.get("row_count", 0)
    column_count = analysis.get("column_count", 0)

    # === Priority 1: Prefer TABLE for list/detail data ===
    # List data (has IDs, names, many columns) should be a table
    if analysis.get("is_list_data"):
        return "table"

    # === Priority 2: Empty or single row → TABLE ===
    if analysis.get("type") == "empty" or row_count == 0:
        return "table"

    if row_count == 1:
        return "table"  # Single value doesn't need a chart

    # === Priority 3: Large datasets → TABLE ===
    if row_count > 50:
        return "table"

    # === Priority 4: No meaningful variance → TABLE ===
    # If all values are similar, a chart doesn't add insight
    if not analysis.get("has_meaningful_variance") and row_count > 2:
        return "table"

    # === Priority 5: Must have aggregation pattern for charts ===
    if not analysis.get("has_aggregation"):
        return "table"

    # === Now consider chart types for aggregated data ===

    # Time series with aggregated data → LINE
    if analysis.get("is_time_series"):
        return "line"

    # Comparison with categories
    if analysis.get("is_comparison"):
        numeric_cols = analysis.get("numeric_columns", [])

        # PIE chart: Only for proportion/distribution data
        # - Exactly 1 numeric column (the value)
        # - 2-6 rows (categories)
        # - Values should represent parts of a whole
        if len(numeric_cols) == 1 and 2 <= row_count <= 6:
            # Check if values look like they could be proportions
            # (positive values that could represent counts/amounts)
            values = [row.get(numeric_cols[0], 0) for row in data]
            if all(v >= 0 for v in values) and sum(values) > 0:
                # Additional check: values should have some variety
                unique_values = len(set(values))
                if unique_values >= 2:
                    return "pie"

        # BAR chart: For category comparisons with reasonable row count
        if row_count <= 15:
            return "bar"

        return "table"  # Too many categories for a chart

    # Two numeric columns without categories → consider scatter
    numeric_cols = analysis.get("numeric_columns", [])
    if len(numeric_cols) >= 2 and row_count >= 5:
        return "scatter"

    # Default: TABLE is safer than forcing a chart
    return "table"


def _pivot_data_for_grouped_series(
    data: List[Dict[str, Any]],
    x_column: str,
    group_column: str,
    value_column: str,
    max_groups: int = 10,
) -> Dict[str, Any]:
    """
    데이터를 그룹별 시리즈로 피벗합니다.

    Input:  [{"date": "2024-01", "psi_type": "P", "qty": 100},
             {"date": "2024-01", "psi_type": "S", "qty": 200}, ...]

    Output: {
        "x_values": ["2024-01", "2024-02", ...],
        "series": [
            {"name": "P", "data": [100, 150, ...]},
            {"name": "S", "data": [200, 180, ...]},
        ],
        "too_many_groups": False
    }

    Args:
        data: 쿼리 결과 데이터
        x_column: X축 컬럼명 (날짜 또는 카테고리)
        group_column: 그룹핑할 컬럼명
        value_column: 값 컬럼명
        max_groups: 최대 그룹 수 (초과시 too_many_groups=True)

    Returns:
        피벗된 데이터 구조
    """
    # X축 값 추출 (순서 유지)
    x_values = []
    seen_x = set()
    for row in data:
        x_val = str(row.get(x_column, ""))
        if x_val not in seen_x:
            x_values.append(x_val)
            seen_x.add(x_val)

    # 그룹 값 추출 (순서 유지)
    group_values = []
    seen_groups = set()
    for row in data:
        g_val = str(row.get(group_column, ""))
        if g_val not in seen_groups:
            group_values.append(g_val)
            seen_groups.add(g_val)

    # 그룹 수 체크
    if len(group_values) > max_groups:
        return {
            "x_values": x_values,
            "series": [],
            "too_many_groups": True,
            "group_count": len(group_values),
        }

    # 피벗 룩업 테이블 생성: {(x_val, group_val): value}
    pivot_lookup = {}
    for row in data:
        x_val = str(row.get(x_column, ""))
        g_val = str(row.get(group_column, ""))
        v_val = row.get(value_column, 0)
        # 같은 (x, group) 조합이 여러 개면 합산
        key = (x_val, g_val)
        if key in pivot_lookup:
            pivot_lookup[key] += v_val if isinstance(v_val, (int, float)) else 0
        else:
            pivot_lookup[key] = v_val if isinstance(v_val, (int, float)) else 0

    # 시리즈 구성
    series = []
    for group_val in group_values:
        series_data = [pivot_lookup.get((x_val, group_val), 0) for x_val in x_values]
        series.append({
            "name": group_val,
            "data": series_data,
        })

    return {
        "x_values": x_values,
        "series": series,
        "too_many_groups": False,
    }


def generate_chart_config_impl(
    chart_type: str,
    columns: List[str],
    data: List[Dict[str, Any]],
    title: Optional[str] = None,
    grouping_info: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """
    Generate chart configuration for ECharts (internal implementation).

    Args:
        chart_type: Type of chart to generate
        columns: Column names
        data: Query result data
        title: Optional chart title
        grouping_info: 그룹핑 정보 (예: {"group_column": "psi_type"})

    Returns:
        ECharts configuration object
    """
    # Debug: 호출 출처 추적
    import traceback
    stack = traceback.extract_stack()
    caller_info = [(s.filename.split('/')[-1].split('\\')[-1], s.lineno, s.name) for s in stack[-5:-1]]
    print(f"[VIZ-TRACE] generate_chart_config called from: {caller_info}")
    print(f"[VIZ-TRACE] grouping_info={grouping_info}, chart_type={chart_type}")

    if not data or not columns:
        return {"error": "No data to visualize"}

    analysis = analyze_data_characteristics(columns, data)

    # Base config with enhanced tooltips
    tooltip_config = {
        "trigger": "axis" if chart_type in ["bar", "line"] else "item",
        "backgroundColor": "rgba(255, 255, 255, 0.95)",
        "borderColor": "#ccc",
        "borderWidth": 1,
        "textStyle": {"color": "#333"},
        "padding": [10, 15],
    }

    # Add axis pointer for bar/line charts
    if chart_type in ["bar", "line"]:
        tooltip_config["axisPointer"] = {
            "type": "shadow" if chart_type == "bar" else "line"
        }

    config = {
        "title": {"text": title or "Query Results", "left": "center"},
        "tooltip": tooltip_config,
        "animation": True,
        "grid": {
            "left": "3%",
            "right": "4%",
            "bottom": "15%",  # 범례와 X축 라벨 공간 확보
            "containLabel": True,
        },
    }

    if chart_type == "bar":
        print(f"[VIZ-DEBUG] BAR chart - grouping_info received: {grouping_info}")

        # 그룹핑 기반 멀티시리즈 처리
        if grouping_info and grouping_info.get("group_column"):
            group_column = grouping_info["group_column"]
            print(f"[VIZ-DEBUG] BAR Grouping requested for column: {group_column}")

            # X축 컬럼 결정: group_column이 아닌 시간/날짜 컬럼 우선
            x_column = None
            for dc in analysis["date_columns"]:
                if dc != group_column:
                    x_column = dc
                    break
            if not x_column:
                for cc in analysis["categorical_columns"]:
                    if cc != group_column:
                        x_column = cc
                        break
            if not x_column:
                for col in columns:
                    if col != group_column and col not in analysis["numeric_columns"]:
                        x_column = col
                        break
            if not x_column:
                x_column = columns[0] if columns[0] != group_column else columns[1] if len(columns) > 1 else columns[0]

            # 값 컬럼 찾기 (그룹 컬럼과 X축 컬럼이 아닌 첫 번째 숫자 컬럼)
            value_column = None
            for nc in analysis["numeric_columns"]:
                if nc != group_column and nc != x_column:
                    value_column = nc
                    break

            print(f"[VIZ-DEBUG] BAR - x_column: {x_column}, group_column: {group_column}, value_column: {value_column}")

            if value_column and group_column in columns:
                print(f"[VIZ-DEBUG] [OK] BAR: Proceeding with grouped series pivot")
                # 데이터 피벗
                pivot_result = _pivot_data_for_grouped_series(
                    data=data,
                    x_column=x_column,
                    group_column=group_column,
                    value_column=value_column,
                )

                # 그룹이 너무 많으면 테이블로 fallback
                if pivot_result["too_many_groups"]:
                    return {
                        "type": "table",
                        "columns": columns,
                        "data": data,
                        "message": f"그룹 수가 {pivot_result['group_count']}개로 차트 표시에 적합하지 않습니다.",
                    }

                # 피벗된 시리즈로 차트 구성
                series = []
                for s in pivot_result["series"]:
                    series.append({
                        "type": "bar",
                        "data": s["data"],
                        "name": s["name"],
                        "label": {
                            "show": len(pivot_result["x_values"]) <= 6 and len(pivot_result["series"]) == 1,
                            "position": "top",
                            "formatter": "{c}",
                        },
                        "itemStyle": {
                            "borderRadius": [4, 4, 0, 0],
                        },
                    })

                config.update({
                    "grid": {
                        "left": "3%",
                        "right": "4%",
                        "bottom": "18%",  # 멀티시리즈: 범례 + X축 라벨 공간 확보
                        "containLabel": True,
                    },
                    "xAxis": {
                        "type": "category",
                        "data": pivot_result["x_values"],
                        "axisLabel": {
                            "rotate": 30 if len(pivot_result["x_values"]) > 5 else 0,
                            "interval": 0 if len(pivot_result["x_values"]) <= 15 else "auto",
                        },
                    },
                    "yAxis": {
                        "type": "value",
                        "axisLabel": {"formatter": "{value}"},
                    },
                    "legend": {
                        "show": True,
                        "bottom": 0,
                        "left": "center",
                        "type": "scroll",
                        "data": [s["name"] for s in pivot_result["series"]],
                    },
                    "series": series,
                    "_grouping_applied": True,
                })
                print(f"[VIZ-DEBUG] generate_chart_config_impl completed (grouped), chart_type={chart_type}")
                return config
        else:
            # 그룹핑 없는 경우: 기본 x_column 결정
            x_column = (
                analysis["date_columns"][0]
                if analysis["date_columns"]
                else analysis["categorical_columns"][0] if analysis["categorical_columns"] else columns[0]
            )

        # FALLBACK: 기존 숫자 컬럼별 시리즈 로직
        print(f"[VIZ-DEBUG] [FALLBACK] BAR: Falling back to non-grouped series")
        numeric_cols = analysis["numeric_columns"]
        if not numeric_cols:
            numeric_cols = [columns[1]] if len(columns) > 1 else [columns[0]]

        # Build series for each numeric column (grouped bar chart)
        series = []
        for y_column in numeric_cols:
            y_column_display = y_column.replace("_", " ").title()
            series.append({
                "type": "bar",
                "data": [row.get(y_column, 0) for row in data],
                "name": y_column_display,
                "label": {
                    "show": len(data) <= 6 and len(numeric_cols) == 1,
                    "position": "top",
                    "formatter": "{c}",
                },
                "itemStyle": {
                    "borderRadius": [4, 4, 0, 0],
                },
            })

        config.update({
            "xAxis": {
                "type": "category",
                "data": [str(row.get(x_column, "")) for row in data],
                "axisLabel": {
                    "rotate": 30 if len(data) > 5 else 0,
                    "interval": 0,
                },
            },
            "yAxis": {
                "type": "value",
                "axisLabel": {"formatter": "{value}"},
            },
            "legend": {
                "show": len(numeric_cols) > 1,
                "bottom": 0,
                "left": "center",
                "type": "scroll",
                "data": [col.replace("_", " ").title() for col in numeric_cols],
            },
            "series": series,
        })

    elif chart_type == "stacked_bar":
        # Stacked Bar Chart (누적 막대 차트)
        print(f"[VIZ-DEBUG] STACKED_BAR chart - grouping_info received: {grouping_info}")

        # 그룹핑 기반 멀티시리즈 처리
        if grouping_info and grouping_info.get("group_column"):
            group_column = grouping_info["group_column"]
            print(f"[VIZ-DEBUG] STACKED_BAR Grouping requested for column: {group_column}")

            # X축 컬럼 결정: group_column이 아닌 시간/날짜 컬럼 우선
            x_column = None
            for dc in analysis["date_columns"]:
                if dc != group_column:
                    x_column = dc
                    break
            if not x_column:
                for cc in analysis["categorical_columns"]:
                    if cc != group_column:
                        x_column = cc
                        break
            if not x_column:
                for col in columns:
                    if col != group_column and col not in analysis["numeric_columns"]:
                        x_column = col
                        break
            if not x_column:
                x_column = columns[0] if columns[0] != group_column else columns[1] if len(columns) > 1 else columns[0]

            # 값 컬럼 찾기
            value_column = None
            for nc in analysis["numeric_columns"]:
                if nc != group_column and nc != x_column:
                    value_column = nc
                    break

            print(f"[VIZ-DEBUG] STACKED_BAR - x_column: {x_column}, group_column: {group_column}, value_column: {value_column}")

            if value_column and group_column in columns:
                print(f"[VIZ-DEBUG] [OK] STACKED_BAR: Proceeding with grouped series pivot")
                # 데이터 피벗
                pivot_result = _pivot_data_for_grouped_series(
                    data=data,
                    x_column=x_column,
                    group_column=group_column,
                    value_column=value_column,
                )

                # 그룹이 너무 많으면 테이블로 fallback
                if pivot_result["too_many_groups"]:
                    return {
                        "type": "table",
                        "columns": columns,
                        "data": data,
                        "message": f"그룹 수가 {pivot_result['group_count']}개로 차트 표시에 적합하지 않습니다.",
                    }

                # 피벗된 시리즈로 누적 차트 구성
                series = []
                for s in pivot_result["series"]:
                    series.append({
                        "type": "bar",
                        "data": s["data"],
                        "name": s["name"],
                        "stack": "total",  # 누적을 위한 stack 속성
                        "label": {
                            "show": False,
                        },
                        "emphasis": {
                            "focus": "series",
                        },
                    })

                config.update({
                    "grid": {
                        "left": "3%",
                        "right": "4%",
                        "bottom": "18%",
                        "containLabel": True,
                    },
                    "xAxis": {
                        "type": "category",
                        "data": pivot_result["x_values"],
                        "axisLabel": {
                            "rotate": 30 if len(pivot_result["x_values"]) > 5 else 0,
                            "interval": 0 if len(pivot_result["x_values"]) <= 15 else "auto",
                        },
                    },
                    "yAxis": {
                        "type": "value",
                        "axisLabel": {"formatter": "{value}"},
                    },
                    "legend": {
                        "show": True,
                        "bottom": 0,
                        "left": "center",
                        "type": "scroll",
                        "data": [s["name"] for s in pivot_result["series"]],
                    },
                    "series": series,
                    "_grouping_applied": True,
                })
                print(f"[VIZ-DEBUG] generate_chart_config_impl completed (grouped), chart_type={chart_type}")
                return config
        else:
            # 그룹핑 없는 경우: 기본 x_column 결정
            x_column = (
                analysis["date_columns"][0]
                if analysis["date_columns"]
                else analysis["categorical_columns"][0] if analysis["categorical_columns"] else columns[0]
            )

        # FALLBACK: 기존 숫자 컬럼별 시리즈 로직
        print(f"[VIZ-DEBUG] [FALLBACK] STACKED_BAR: Falling back to non-grouped series")
        numeric_cols = analysis["numeric_columns"]
        if not numeric_cols:
            numeric_cols = [columns[1]] if len(columns) > 1 else [columns[0]]

        # Build series for each numeric column (stacked)
        series = []
        for y_column in numeric_cols:
            y_column_display = y_column.replace("_", " ").title()
            series.append({
                "type": "bar",
                "data": [row.get(y_column, 0) for row in data],
                "name": y_column_display,
                "stack": "total",  # 누적을 위한 stack 속성
                "label": {
                    "show": False,  # 누적 차트에서는 라벨 숨김
                },
                "emphasis": {
                    "focus": "series",
                },
            })

        config.update({
            "xAxis": {
                "type": "category",
                "data": [str(row.get(x_column, "")) for row in data],
                "axisLabel": {
                    "rotate": 30 if len(data) > 5 else 0,
                    "interval": 0,
                },
            },
            "yAxis": {
                "type": "value",
                "axisLabel": {"formatter": "{value}"},
            },
            "legend": {
                "show": len(numeric_cols) > 1,
                "bottom": 0,
                "left": "center",
                "type": "scroll",
                "data": [col.replace("_", " ").title() for col in numeric_cols],
            },
            "series": series,
        })

    elif chart_type == "line":
        print(f"[VIZ-DEBUG] LINE chart - grouping_info received: {grouping_info}")

        # NEW: 그룹핑 기반 멀티시리즈 처리
        if grouping_info and grouping_info.get("group_column"):
            group_column = grouping_info["group_column"]
            print(f"[VIZ-DEBUG] Grouping requested for column: {group_column}")

            # X축 컬럼 결정: group_column이 아닌 시간/날짜 컬럼 우선
            x_column = None
            # 1. 날짜 컬럼 중 group_column이 아닌 것
            for dc in analysis["date_columns"]:
                if dc != group_column:
                    x_column = dc
                    break
            # 2. 카테고리 컬럼 중 group_column이 아닌 것
            if not x_column:
                for cc in analysis["categorical_columns"]:
                    if cc != group_column:
                        x_column = cc
                        break
            # 3. 전체 컬럼 중 group_column이 아닌 첫 번째
            if not x_column:
                for col in columns:
                    if col != group_column and col not in analysis["numeric_columns"]:
                        x_column = col
                        break
            # 4. 최후의 수단
            if not x_column:
                x_column = columns[0] if columns[0] != group_column else columns[1] if len(columns) > 1 else columns[0]

            print(f"[VIZ-DEBUG] X column (excluding group_column): {x_column}")
            print(f"[VIZ-DEBUG] Available columns: {columns}")
            print(f"[VIZ-DEBUG] Numeric columns: {analysis['numeric_columns']}")
            print(f"[VIZ-DEBUG] X column (date): {x_column}")

            # 값 컬럼 찾기 (그룹 컬럼과 X축 컬럼이 아닌 첫 번째 숫자 컬럼)
            value_column = None
            for nc in analysis["numeric_columns"]:
                if nc != group_column and nc != x_column:
                    value_column = nc
                    break

            print(f"[VIZ-DEBUG] Found value column: {value_column}")
            print(f"[VIZ-DEBUG] group_column in columns: {group_column in columns}")

            if not value_column:
                print(f"[VIZ-DEBUG] [WARN] No value column found! Cannot pivot.")
            if group_column not in columns:
                print(f"[VIZ-DEBUG] [WARN] group_column '{group_column}' not in columns!")

            if value_column and group_column in columns:
                print(f"[VIZ-DEBUG] [OK] Proceeding with grouped series pivot")
                # 데이터 피벗
                pivot_result = _pivot_data_for_grouped_series(
                    data=data,
                    x_column=x_column,
                    group_column=group_column,
                    value_column=value_column,
                )
                print(f"[VIZ-DEBUG] Pivot result: x_values count={len(pivot_result.get('x_values', []))}, series count={len(pivot_result.get('series', []))}", flush=True)
                for s in pivot_result.get('series', []):
                    print(f"[VIZ-DEBUG]   Series '{s.get('name')}': {len(s.get('data', []))} data points", flush=True)

                # 그룹이 너무 많으면 테이블로 fallback
                if pivot_result["too_many_groups"]:
                    return {
                        "type": "table",
                        "columns": columns,
                        "data": data,
                        "message": f"그룹 수가 {pivot_result['group_count']}개로 차트 표시에 적합하지 않습니다.",
                    }

                print(f"[VIZ-DEBUG] Building series...", flush=True)
                # 피벗된 시리즈로 차트 구성
                series = []
                for s in pivot_result["series"]:
                    series.append({
                        "type": "line",
                        "data": s["data"],
                        "name": s["name"],
                        "smooth": False,
                        "symbol": "circle",
                        "symbolSize": 6,
                        "label": {
                            "show": len(pivot_result["x_values"]) <= 8 and len(pivot_result["series"]) == 1,
                            "position": "top",
                        },
                    })
                print(f"[VIZ-DEBUG] Series built: {len(series)} series", flush=True)

                print(f"[VIZ-DEBUG] Updating config...", flush=True)
                config.update({
                    "grid": {
                        "left": "3%",
                        "right": "4%",
                        "bottom": "18%",  # 멀티시리즈: 범례 + X축 라벨 공간 더 확보
                        "containLabel": True,
                    },
                    "xAxis": {
                        "type": "category",
                        "data": pivot_result["x_values"],
                        "axisLabel": {
                            "rotate": 30 if len(pivot_result["x_values"]) > 10 else 0,
                            "interval": 0 if len(pivot_result["x_values"]) <= 15 else "auto",
                        },
                    },
                    "yAxis": {
                        "type": "value",
                    },
                    "legend": {
                        "show": True,
                        "bottom": 0,
                        "left": "center",
                        "type": "scroll",  # 시리즈가 많으면 스크롤 가능
                        "data": [s["name"] for s in pivot_result["series"]],
                    },
                    "series": series,
                    "_grouping_applied": True,
                })
                print(f"[VIZ-DEBUG] Config updated successfully", flush=True)
                print(f"[VIZ-DEBUG] generate_chart_config_impl completed (grouped), chart_type={chart_type}", flush=True)
                return config
        else:
            # 그룹핑 없는 경우: 기본 x_column 결정
            x_column = (
                analysis["date_columns"][0]
                if analysis["date_columns"]
                else analysis["categorical_columns"][0] if analysis["categorical_columns"] else columns[0]
            )

        # FALLBACK: 기존 숫자 컬럼별 시리즈 로직
        print(f"[VIZ-DEBUG] [FALLBACK] Falling back to non-grouped series (grouping_info: {grouping_info})")
        numeric_cols = analysis["numeric_columns"]
        if not numeric_cols:
            numeric_cols = [columns[1]] if len(columns) > 1 else [columns[0]]

        # Build series for each numeric column
        series = []
        for y_column in numeric_cols:
            y_column_display = y_column.replace("_", " ").title()
            series.append({
                "type": "line",
                "data": [row.get(y_column, 0) for row in data],
                "name": y_column_display,
                "smooth": False,
                "symbol": "circle",
                "symbolSize": 6,
                "label": {
                    "show": len(data) <= 8 and len(numeric_cols) == 1,
                    "position": "top",
                },
            })

        config.update({
            "xAxis": {
                "type": "category",
                "data": [str(row.get(x_column, "")) for row in data],
                "axisLabel": {
                    "rotate": 30 if len(data) > 10 else 0,
                    "interval": 0 if len(data) <= 15 else "auto",
                },
            },
            "yAxis": {
                "type": "value",
            },
            "legend": {
                "show": len(numeric_cols) > 1,
                "bottom": 0,
                "left": "center",
                "type": "scroll",
                "data": [col.replace("_", " ").title() for col in numeric_cols],
            },
            "series": series,
        })

    elif chart_type == "pie":
        name_column = (
            analysis["categorical_columns"][0]
            if analysis["categorical_columns"]
            else columns[0]
        )
        value_column = (
            analysis["numeric_columns"][0]
            if analysis["numeric_columns"]
            else columns[1] if len(columns) > 1 else columns[0]
        )

        config.update({
            "legend": {
                "orient": "vertical",
                "left": "left",
                "top": "middle",
            },
            "series": [{
                "type": "pie",
                "radius": ["40%", "70%"],
                "center": ["60%", "50%"],
                "avoidLabelOverlap": True,
                "itemStyle": {
                    "borderRadius": 4,
                    "borderColor": "#fff",
                    "borderWidth": 2,
                },
                "label": {
                    "show": True,
                    "formatter": "{b}: {c} ({d}%)",
                },
                "emphasis": {
                    "label": {
                        "show": True,
                        "fontSize": 14,
                        "fontWeight": "bold",
                    },
                },
                "data": [
                    {"name": str(row.get(name_column, "")), "value": row.get(value_column, 0)}
                    for row in data
                ],
            }],
        })

    elif chart_type == "scatter":
        numeric_cols = analysis["numeric_columns"]

        # Scatter chart requires at least 2 numeric columns for meaningful X/Y axes
        if len(numeric_cols) >= 2:
            x_column = numeric_cols[0]
            y_column = numeric_cols[1]
        elif len(numeric_cols) == 1:
            # Only 1 numeric column - cannot create proper scatter plot
            # Fall back to using category column for X if available
            x_column = (
                analysis["categorical_columns"][0]
                if analysis["categorical_columns"]
                else columns[0]
            )
            y_column = numeric_cols[0]
            print(f"[VIZ-DEBUG] Scatter: only 1 numeric column, using {x_column} for X, {y_column} for Y")
        else:
            # No numeric columns - use first two columns
            x_column = columns[0] if columns else "x"
            y_column = columns[1] if len(columns) > 1 else columns[0]
            print(f"[VIZ-DEBUG] Scatter: no numeric columns, fallback to {x_column}, {y_column}")

        x_column_display = x_column.replace("_", " ").title()
        y_column_display = y_column.replace("_", " ").title()

        # Find a label column if available (first categorical column not used as X)
        label_column = None
        if analysis["categorical_columns"]:
            for cat_col in analysis["categorical_columns"]:
                if cat_col != x_column:
                    label_column = cat_col
                    break

        scatter_data = []
        for row in data:
            x_val = row.get(x_column, 0)
            y_val = row.get(y_column, 0)
            # Convert to numeric if string
            try:
                x_val = float(x_val) if isinstance(x_val, str) else x_val
            except (ValueError, TypeError):
                x_val = 0
            try:
                y_val = float(y_val) if isinstance(y_val, str) else y_val
            except (ValueError, TypeError):
                y_val = 0
            point = [x_val, y_val]
            if label_column:
                point.append(str(row.get(label_column, "")))
            scatter_data.append(point)

        config.update({
            "xAxis": {
                "type": "value",
                "name": x_column_display,
                "nameLocation": "middle",
                "nameGap": 30,
            },
            "yAxis": {
                "type": "value",
                "name": y_column_display,
                "nameLocation": "middle",
                "nameGap": 40,
            },
            "series": [{
                "type": "scatter",
                "data": scatter_data,
                "symbolSize": 10,
            }],
        })

    else:  # table
        config = {
            "type": "table",
            "columns": columns,
            "data": data,
        }

    print(f"[VIZ-DEBUG] generate_chart_config_impl completed, chart_type={chart_type}")
    return config


# Alias for backward compatibility - direct function call
generate_chart_config = generate_chart_config_impl


@tool
def generate_chart_config_tool(
    chart_type: str,
    columns: List[str],
    data: List[Dict[str, Any]],
    title: Optional[str] = None,
    grouping_info: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """
    Generate chart configuration for ECharts (LangChain tool wrapper).

    Args:
        chart_type: Type of chart to generate
        columns: Column names
        data: Query result data
        title: Optional chart title
        grouping_info: 그룹핑 정보 (예: {"group_column": "psi_type"})

    Returns:
        ECharts configuration object
    """
    return generate_chart_config_impl(chart_type, columns, data, title, grouping_info)
