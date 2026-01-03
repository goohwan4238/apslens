"""Viz Expert SubAgent for Deep Agent V3.

데이터 시각화를 전담하는 SubAgent.
기존 react/tools/visualize.py를 기반으로 SubAgent 패턴으로 재구성.

주요 기능:
- 쿼리 결과 데이터 분석
- 최적의 차트 유형 추천
- ECharts 형식 차트 설정 생성
"""

import logging
import time
from typing import Any, Dict, List, Optional

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field

from . import SubagentDefinition, SubagentResult, VIZ_EXPERT_SYSTEM_PROMPT

logger = logging.getLogger(__name__)


# =============================================================================
# Input/Output Schemas
# =============================================================================

class VisualizeInput(BaseModel):
    """Input schema for visualize tool."""

    data: List[Dict[str, Any]] = Field(
        description="[필수] sql_query 결과의 data 필드 - 반드시 sql_query에서 반환된 data 배열을 그대로 전달"
    )
    columns: List[str] = Field(
        description="[필수] sql_query 결과의 columns 필드 - 컬럼명 목록"
    )
    user_preference: Optional[str] = Field(
        default=None,
        description="사용자 선호 차트 유형 (line, bar, pie 등)"
    )
    group_by: Optional[str] = Field(
        default=None,
        description="그룹화 컬럼 (멀티 시리즈 차트용)"
    )


class VisualizeOutput(BaseModel):
    """Output schema for visualize tool."""

    chart_type: str = Field(default="table", description="차트 유형")
    chart_config: Dict[str, Any] = Field(default_factory=dict, description="ECharts 설정")
    recommendation_reason: str = Field(default="", description="차트 추천 이유")
    data_analysis: Dict[str, Any] = Field(default_factory=dict, description="데이터 분석 결과")


# =============================================================================
# Visualize Tool (for SubAgent)
# =============================================================================

class VisualizeTool:
    """데이터 시각화 도구.

    쿼리 결과를 분석하여 적절한 차트 설정을 생성.

    지원 차트:
    - line: 시계열 트렌드
    - bar: 카테고리 비교
    - stacked_bar: 누적 비교
    - pie: 비율 표시
    - scatter: 상관관계
    - table: 원시 데이터
    """

    name = "visualize"
    description = """sql_query 결과를 차트로 시각화합니다.

    **중요**: sql_query의 결과에서 data와 columns를 반드시 전달해야 합니다!

    필수 입력:
    - data: sql_query 결과의 data 필드 (배열)
    - columns: sql_query 결과의 columns 필드 (배열)

    선택 입력:
    - user_preference: 차트 유형 (line, bar, pie 등)
    - group_by: 그룹화 컬럼
    """

    def __init__(self):
        """Initialize tool."""
        pass

    async def execute(
        self,
        data: List[Dict[str, Any]],
        columns: List[str],
        user_preference: Optional[str] = None,
        group_by: Optional[str] = None
    ) -> Dict[str, Any]:
        """Generate chart configuration.

        Args:
            data: Query result data
            columns: Column names
            user_preference: User's preferred chart type
            group_by: Column to group by for multi-series

        Returns:
            Dict with chart_type, chart_config, recommendation_reason
        """
        logger.info(f"[VizExpert] Processing {len(data)} rows, {len(columns)} columns")

        try:
            # Handle empty data
            if not data:
                return {
                    "chart_type": "table",
                    "chart_config": {"data": [], "columns": columns},
                    "recommendation_reason": "데이터가 없어 테이블로 표시합니다.",
                    "data_analysis": {}
                }

            # Import visualization tools
            from app.agents.tools.viz_tools import (
                analyze_data_characteristics,
                generate_chart_config
            )

            # 1. Analyze data characteristics
            analysis = analyze_data_characteristics(columns, data)
            logger.debug(f"[VizExpert] Analysis: {analysis}")

            # 2. Determine chart type
            chart_type = self._determine_chart_type(
                analysis=analysis,
                user_preference=user_preference,
                group_by=group_by
            )

            # 3. Generate chart config
            chart_config = generate_chart_config(
                chart_type=chart_type,
                columns=columns,
                data=data,
                grouping_info={"group_column": group_by} if group_by else None
            )

            # 4. Add grouping info if needed
            if group_by:
                chart_config["_grouping_applied"] = True
                chart_config["_group_by_column"] = group_by

            result = {
                "chart_type": chart_type,
                "chart_config": chart_config,
                "recommendation_reason": self._get_recommendation_reason(
                    chart_type, analysis, user_preference
                ),
                "data_analysis": analysis
            }

            logger.info(f"[VizExpert] Generated {chart_type} chart")
            return result

        except Exception as e:
            logger.error(f"[VizExpert] Error: {e}", exc_info=True)
            return {
                "chart_type": "table",
                "chart_config": {"data": data, "columns": columns},
                "recommendation_reason": f"차트 생성 중 오류 발생: {str(e)}",
                "data_analysis": {},
                "error": str(e)
            }

    def _determine_chart_type(
        self,
        analysis: Dict[str, Any],
        user_preference: Optional[str],
        group_by: Optional[str]
    ) -> str:
        """Determine the best chart type based on data analysis."""
        # User preference takes priority
        if user_preference:
            valid_types = ["line", "bar", "stacked_bar", "pie", "scatter", "table"]
            if user_preference.lower() in valid_types:
                return user_preference.lower()

        # Get column types from analysis
        date_columns = analysis.get("date_columns", [])
        numeric_columns = analysis.get("numeric_columns", [])
        categorical_columns = analysis.get("categorical_columns", [])

        # Decision logic
        if date_columns and numeric_columns:
            return "line"
        elif categorical_columns and numeric_columns:
            if group_by:
                return "bar"
            if len(categorical_columns) == 1 and len(numeric_columns) == 1:
                return "pie" if analysis.get("row_count", 0) <= 10 else "bar"
            return "bar"
        elif len(numeric_columns) >= 2:
            return "scatter"

        return "table"

    def _get_recommendation_reason(
        self,
        chart_type: str,
        analysis: Dict[str, Any],
        user_preference: Optional[str]
    ) -> str:
        """Generate explanation for chart type recommendation."""
        if user_preference:
            return f"사용자 요청에 따라 {chart_type} 차트를 생성했습니다."

        reasons = {
            "line": "시계열 데이터가 감지되어 라인 차트를 추천합니다.",
            "bar": "카테고리별 비교에 적합한 막대 차트를 추천합니다.",
            "stacked_bar": "누적 비교를 위해 누적 막대 차트를 추천합니다.",
            "pie": "비율 표시를 위해 파이 차트를 추천합니다.",
            "scatter": "두 수치 간 상관관계 분석을 위해 산점도를 추천합니다.",
            "table": "데이터 특성상 테이블 형식으로 표시합니다."
        }
        return reasons.get(chart_type, "")

    def as_langchain_tool(self) -> StructuredTool:
        """Convert to LangChain StructuredTool."""
        return StructuredTool.from_function(
            name=self.name,
            description=self.description,
            func=self._sync_execute,
            coroutine=self.execute,
            args_schema=VisualizeInput,
            handle_tool_error=True,
        )

    def _sync_execute(
        self,
        data: List[Dict[str, Any]],
        columns: List[str],
        user_preference: Optional[str] = None,
        group_by: Optional[str] = None
    ) -> Dict[str, Any]:
        """Synchronous wrapper for execute."""
        logger.info(f"[VizExpert-Sync] Processing {len(data)} rows, {len(columns)} columns")

        try:
            if not data:
                return {
                    "chart_type": "table",
                    "chart_config": {"data": [], "columns": columns},
                    "recommendation_reason": "데이터가 없어 테이블로 표시합니다.",
                    "data_analysis": {}
                }

            from app.agents.tools.viz_tools import (
                analyze_data_characteristics,
                generate_chart_config
            )

            analysis = analyze_data_characteristics(columns, data)
            chart_type = self._determine_chart_type(analysis, user_preference, group_by)
            chart_config = generate_chart_config(
                chart_type=chart_type,
                columns=columns,
                data=data,
                grouping_info={"group_column": group_by} if group_by else None
            )

            if group_by:
                chart_config["_grouping_applied"] = True
                chart_config["_group_by_column"] = group_by

            return {
                "chart_type": chart_type,
                "chart_config": chart_config,
                "recommendation_reason": self._get_recommendation_reason(
                    chart_type, analysis, user_preference
                ),
                "data_analysis": analysis
            }

        except Exception as e:
            logger.error(f"[VizExpert-Sync] Error: {e}", exc_info=True)
            return {
                "chart_type": "table",
                "chart_config": {"data": data, "columns": columns},
                "recommendation_reason": f"차트 생성 중 오류 발생: {str(e)}",
                "data_analysis": {},
                "error": str(e)
            }


# =============================================================================
# Viz Expert SubAgent Factory
# =============================================================================

def create_viz_expert_subagent(
    requires_approval: bool = False
) -> SubagentDefinition:
    """Create Viz Expert SubAgent.

    Args:
        requires_approval: Whether visualization requires approval

    Returns:
        SubagentDefinition for Viz Expert
    """
    viz_tool = VisualizeTool()

    return SubagentDefinition(
        name="viz-expert",
        description="데이터 시각화 전문가. 쿼리 결과를 최적의 차트로 시각화합니다.",
        system_prompt=VIZ_EXPERT_SYSTEM_PROMPT,
        tools=[viz_tool.as_langchain_tool()],
        enabled=True,
        requires_approval=requires_approval,
        config={
            "supported_charts": ["line", "bar", "stacked_bar", "pie", "scatter", "table"],
            "max_pie_items": 10,
            "default_chart": "table"
        }
    )


# =============================================================================
# SubAgent Execution
# =============================================================================

async def run_viz_expert(
    data: List[Dict[str, Any]],
    columns: List[str],
    user_preference: Optional[str] = None,
    group_by: Optional[str] = None
) -> SubagentResult:
    """Run Viz Expert SubAgent.

    Args:
        data: Query result data
        columns: Column names
        user_preference: User's preferred chart type
        group_by: Column to group by

    Returns:
        SubagentResult with visualization results
    """
    start_time = time.time()
    tool = VisualizeTool()

    try:
        result = await tool.execute(data, columns, user_preference, group_by)
        execution_time_ms = int((time.time() - start_time) * 1000)

        return SubagentResult(
            subagent_name="viz-expert",
            success=not result.get("error"),
            result=result,
            error=result.get("error"),
            execution_time_ms=execution_time_ms,
            tool_calls=["visualize"]
        )

    except Exception as e:
        logger.error(f"[VizExpert] SubAgent error: {e}", exc_info=True)
        return SubagentResult(
            subagent_name="viz-expert",
            success=False,
            result={},
            error=str(e),
            execution_time_ms=int((time.time() - start_time) * 1000),
            tool_calls=["visualize"]
        )


# Export
__all__ = [
    "VisualizeTool",
    "VisualizeInput",
    "VisualizeOutput",
    "create_viz_expert_subagent",
    "run_viz_expert",
]
