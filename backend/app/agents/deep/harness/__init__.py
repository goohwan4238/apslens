"""Deep Agent V4 Harness Module.

LangChain Deep Agents Harness 패턴을 사용한 SQL 분석 에이전트.
deepagents 패키지의 create_deep_agent()를 활용.

주요 컴포넌트:
- agent_factory: create_deep_agent 래퍼
- subagents: SubAgent 정의 (sql-expert, viz-expert)
- tools: 커스텀 도구 팩토리
- sse_adapter: SSE 이벤트 변환기
- result_cache: SubAgent 도구 결과 캐싱
"""

from app.agents.deep.harness.agent_factory import (
    create_deep_agent_v4,
    DeepAgentV4Config,
)
from app.agents.deep.harness.subagents import (
    get_subagent_definitions,
    SQL_EXPERT_DESCRIPTION,
    VIZ_EXPERT_DESCRIPTION,
)
from app.agents.deep.harness.tools import (
    create_search_glossary_tool_v4,
    create_sql_query_tool,
    create_visualize_tool,
)
from app.agents.deep.harness.sse_adapter import (
    SSEAdapter,
    SSEEvent,
    SSEEventType,
    format_sse,
)
from app.agents.deep.harness.result_cache import (
    ThreadResultCache,
    get_result_cache,
    delete_result_cache,
    set_current_thread_id,
    get_current_thread_id,
    get_current_cache,
)

__all__ = [
    # Agent Factory
    "create_deep_agent_v4",
    "DeepAgentV4Config",
    # SubAgents
    "get_subagent_definitions",
    "SQL_EXPERT_DESCRIPTION",
    "VIZ_EXPERT_DESCRIPTION",
    # Tools
    "create_search_glossary_tool_v4",
    "create_sql_query_tool",
    "create_visualize_tool",
    # SSE Adapter
    "SSEAdapter",
    "SSEEvent",
    "SSEEventType",
    "format_sse",
    # Result Cache
    "ThreadResultCache",
    "get_result_cache",
    "delete_result_cache",
    "set_current_thread_id",
    "get_current_thread_id",
    "get_current_cache",
]
