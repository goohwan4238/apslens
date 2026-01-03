"""Deep Agent V4 Factory.

deepagents.create_deep_agent()를 래핑하여 APS Lens용 에이전트를 생성합니다.

주요 기능:
- OpenAI GPT-4o 모델 사용
- 계획 승인 (write_todos interrupt)
- SQL 승인 (sql_query interrupt)
- SubAgent 위임 (sql-expert, viz-expert)
"""

import logging
import os
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver

from deepagents import create_deep_agent

from app.config import get_settings
from app.agents.deep.harness.tools import (
    create_search_glossary_tool_v4,
    create_sql_query_tool,
    create_visualize_tool,
)
from app.agents.deep.harness.subagents import get_subagent_definitions

logger = logging.getLogger(__name__)


# =============================================================================
# Main Agent System Prompt
# =============================================================================

MAIN_AGENT_SYSTEM_PROMPT = """당신은 APS Lens SQL 분석 에이전트입니다.
사용자의 자연어 질문을 분석하여 SQL 쿼리를 생성하고 결과를 시각화합니다.

## 작업 흐름 (반드시 모든 단계를 계획에 포함)

1. **계획 수립** (write_todos)
   - 아래 2~4단계를 모두 포함하여 계획 수립
   - 시각화 단계를 절대로 생략하지 마세요!

2. **도메인 이해** (search_glossary)
   - 비즈니스 용어 검색 (RTF, PSI, OEE 등)
   - 관련 테이블 및 컬럼 정보 획득
   - **필수**: sql-expert 호출 전 반드시 실행!

3. **SQL 생성/실행** (task → sql-expert)
   - domain_context를 전달하여 SQL Expert에게 위임
   - 결과 데이터와 품질 점수 획득

4. **시각화** (task → viz-expert) ← 필수!
   - SQL 결과가 있으면 항상 시각화를 수행하세요
   - 사용자가 명시하지 않아도 차트로 시각화합니다
   - 시각화는 생략하지 마세요!

5. **결과 종합**
   - 데이터 인사이트 요약
   - 차트와 함께 한국어로 응답

## 규칙

- write_todos 계획에는 항상 3단계(용어검색, SQL, 시각화)를 포함하세요
- 시각화 단계를 생략하지 마세요 - SQL 결과가 있으면 항상 viz-expert를 호출합니다
- 항상 search_glossary를 먼저 실행하세요
- sql-expert 호출 시 domain_context를 반드시 전달하세요
- 한국어로 응답하세요
- 결과가 없거나 오류 발생 시 명확히 설명하세요

## 사용 가능한 도구

- search_glossary: 도메인 용어집 검색
- task: SubAgent 위임 (sql-expert, viz-expert)
- write_todos: 작업 계획 수립
"""


# =============================================================================
# Configuration
# =============================================================================

@dataclass
class DeepAgentV4Config:
    """Configuration for Deep Agent V4."""

    # Model settings
    model: str = "gpt-4o"
    viz_model: str = "gpt-4o-mini"

    # Target database
    target_id: Optional[str] = None

    # Approval settings
    require_plan_approval: bool = True
    require_sql_approval: bool = True

    # Checkpointer
    use_memory_saver: bool = True

    # Debug mode
    debug: bool = False


# =============================================================================
# Agent Factory
# =============================================================================

def create_deep_agent_v4(
    config: Optional[DeepAgentV4Config] = None,
    checkpointer: Optional[Any] = None,
):
    """Create Deep Agent V4 using deepagents.create_deep_agent().

    Args:
        config: Agent configuration
        checkpointer: Optional custom checkpointer (defaults to MemorySaver)

    Returns:
        Compiled DeepAgent graph
    """
    if config is None:
        config = DeepAgentV4Config()

    logger.info(f"[DeepAgentV4] Creating agent with model={config.model}")

    # Get settings for API key
    settings = get_settings()

    # Set OPENAI_API_KEY in environment for deepagents internal use
    if settings.openai_api_key:
        os.environ["OPENAI_API_KEY"] = settings.openai_api_key

    # Initialize model with explicit API key
    model = ChatOpenAI(
        model=config.model,
        api_key=settings.openai_api_key,
        temperature=0,
    )

    # Create tools for Main Agent
    search_glossary = create_search_glossary_tool_v4(target_id=config.target_id)

    # Create tools for SubAgents
    sql_query_tool = create_sql_query_tool(
        target_id=config.target_id,
        llm_model=config.model,
    )
    visualize_tool = create_visualize_tool(llm_model=config.viz_model)

    # Get SubAgent definitions
    subagents = get_subagent_definitions(
        sql_query_tool=sql_query_tool,
        visualize_tool=visualize_tool,
        interrupt_sql=config.require_sql_approval,
    )

    # Configure interrupt_on for HITL
    interrupt_on: Dict[str, Any] = {}

    if config.require_plan_approval:
        # Interrupt on write_todos for plan approval
        interrupt_on["write_todos"] = True

    # Note: SQL approval is handled in SubAgent's interrupt_on

    # Set up checkpointer
    if checkpointer is None and config.use_memory_saver:
        checkpointer = MemorySaver()

    # Create the agent
    agent = create_deep_agent(
        model=model,
        system_prompt=MAIN_AGENT_SYSTEM_PROMPT,
        tools=[search_glossary],
        subagents=subagents,
        interrupt_on=interrupt_on if interrupt_on else None,
        checkpointer=checkpointer,
        debug=config.debug,
        name="apslens-deep-agent-v4",
    )

    logger.info("[DeepAgentV4] Agent created successfully")

    return agent


# =============================================================================
# Helper Functions
# =============================================================================

def get_default_config(target_id: Optional[str] = None) -> DeepAgentV4Config:
    """Get default configuration for Deep Agent V4.

    Args:
        target_id: Target database identifier

    Returns:
        DeepAgentV4Config with default settings
    """
    return DeepAgentV4Config(
        model="gpt-4o",
        viz_model="gpt-4o-mini",
        target_id=target_id,
        require_plan_approval=True,
        require_sql_approval=True,
        use_memory_saver=True,
        debug=False,
    )


def get_fast_config(target_id: Optional[str] = None) -> DeepAgentV4Config:
    """Get fast configuration (no approvals) for Deep Agent V4.

    Args:
        target_id: Target database identifier

    Returns:
        DeepAgentV4Config optimized for speed
    """
    return DeepAgentV4Config(
        model="gpt-4o",
        viz_model="gpt-4o-mini",
        target_id=target_id,
        require_plan_approval=False,
        require_sql_approval=False,
        use_memory_saver=True,
        debug=False,
    )


# =============================================================================
# Export
# =============================================================================

__all__ = [
    "create_deep_agent_v4",
    "DeepAgentV4Config",
    "get_default_config",
    "get_fast_config",
    "MAIN_AGENT_SYSTEM_PROMPT",
]
