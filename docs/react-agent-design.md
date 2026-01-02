# ReAct 기반 SQL Agent 설계 문서

> **문서 버전**: 1.0
> **작성일**: 2024-12
> **참고**: [LLM Powered Autonomous Agents](https://lilianweng.github.io/posts/2023-06-23-agent/) (Lilian Weng)

---

## 1. 개요

### 1.1 목적
현재 LangGraph StateGraph 기반 SQL 에이전트를 ReAct (Reasoning + Acting) 패턴으로 전환하여 더 유연하고 확장 가능한 아키텍처를 구축합니다.

### 1.2 핵심 공식
```
Agent = LLM + Memory + Planning + Tool Use
```

### 1.3 ReAct 패턴
```
Thought → Action → Observation → Thought → ... → Final Answer
```

---

## 2. 설계 결정 사항

| 항목 | 선택 | 이유 |
|------|------|------|
| **도구 구조** | 파이프라인 래핑 | 기존 LangGraph를 하나의 도구로 래핑하여 안정성 확보 |
| **계획 수립** | 암묵적 계획 | 첫 Thought에서 자연스럽게 계획, 별도 단계 불필요 |
| **프레임워크** | LangChain ReAct | `create_react_agent()` 활용으로 빠른 구현 |

---

## 3. 시스템 아키텍처

### 3.1 전체 구조

```
┌─────────────────────────────────────────────────────────────────┐
│                    ReAct SQL Agent                              │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│                    ┌──────────────────┐                         │
│                    │   LLM (GPT-4o)   │                         │
│                    │   + ReAct Loop   │                         │
│                    └────────┬─────────┘                         │
│                             │                                   │
│              Thought → Action → Observation                     │
│                             │                                   │
│         ┌───────────────────┼───────────────────┐              │
│         ▼                   ▼                   ▼              │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────┐        │
│  │   search_   │    │  sql_query  │    │  visualize  │        │
│  │  glossary   │    │ (LangGraph) │    │             │        │
│  └─────────────┘    └─────────────┘    └─────────────┘        │
│         │                   │                   │              │
│         ▼                   ▼                   ▼              │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────┐        │
│  │  Domain     │    │  Existing   │    │  viz_tools  │        │
│  │  Knowledge  │    │  SQL        │    │             │        │
│  │  Service    │    │  Pipeline   │    │             │        │
│  └─────────────┘    └─────────────┘    └─────────────┘        │
│                                                                 │
│                    ┌──────────────────┐                         │
│                    │  Memory Manager  │                         │
│                    │ (Short + Long)   │                         │
│                    └──────────────────┘                         │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

### 3.2 파일 구조

```
backend/app/agents/
├── react/                          # NEW: ReAct 패키지
│   ├── __init__.py                 # 패키지 초기화, 익스포트
│   ├── agent.py                    # ReActSQLAgent 클래스
│   ├── prompts.py                  # ReAct 프롬프트 템플릿
│   ├── memory.py                   # MemoryManager
│   ├── logger.py                   # ReActLogger
│   └── tools/                      # 도구 모듈
│       ├── __init__.py             # 도구 익스포트
│       ├── search_glossary.py      # 도메인 검색 도구
│       ├── sql_query.py            # SQL 파이프라인 래핑
│       └── visualize.py            # 시각화 도구
│
├── graph.py                        # KEEP: 기존 LangGraph (sql_query에서 호출)
├── nodes.py                        # KEEP: 기존 노드 구현
├── state.py                        # KEEP: 상태 정의
└── tools/                          # KEEP: 기존 도구 함수
```

---

## 4. 컴포넌트 상세 설계

### 4.1 ReActSQLAgent (`agent.py`)

```python
from langchain.agents import AgentExecutor, create_react_agent
from langchain_openai import ChatOpenAI
from langchain.tools import StructuredTool

class ReActSQLAgent:
    """LangChain ReAct 기반 SQL 에이전트"""

    def __init__(
        self,
        session_id: str,
        llm_model: str = None,
        target_id: str = None
    ):
        self.session_id = session_id
        self.target_id = target_id
        self.memory = MemoryManager(session_id)
        self.logger = ReActLogger(session_id)

        # LLM 설정
        self.llm = ChatOpenAI(
            model=llm_model or "gpt-4o",
            temperature=0
        )

        # 도구 등록
        self.tools = self._create_tools()

        # ReAct 에이전트 생성
        self.agent = create_react_agent(
            llm=self.llm,
            tools=self.tools,
            prompt=REACT_PROMPT_TEMPLATE
        )

        # 실행기 설정
        self.executor = AgentExecutor(
            agent=self.agent,
            tools=self.tools,
            verbose=True,
            max_iterations=10,
            handle_parsing_errors=True,
            return_intermediate_steps=True
        )

    def _create_tools(self) -> List[StructuredTool]:
        """도구 인스턴스 생성"""
        return [
            SearchGlossaryTool(self.target_id).as_langchain_tool(),
            SQLQueryTool(self.target_id).as_langchain_tool(),
            VisualizeTool().as_langchain_tool(),
        ]

    async def run(self, user_query: str) -> Dict:
        """에이전트 실행"""
        # 1. 메모리에서 컨텍스트 로드
        memory_context = await self.memory.get_context()

        # 2. 에이전트 실행
        result = await self.executor.ainvoke({
            "input": user_query,
            "memory_context": memory_context
        })

        # 3. 실행 단계 로깅
        for step in result.get("intermediate_steps", []):
            self.logger.log_step(step)

        # 4. 메모리 업데이트
        await self.memory.save_turn(user_query, result)

        return self._format_response(result)

    async def run_stream(self, user_query: str):
        """스트리밍 실행 (SSE)"""
        # AgentExecutor callbacks 활용
        pass
```

### 4.2 도구 정의

#### 4.2.1 search_glossary

```python
from langchain.tools import StructuredTool
from pydantic import BaseModel, Field

class SearchGlossaryInput(BaseModel):
    query: str = Field(description="검색할 도메인 용어 또는 질문")
    limit: int = Field(default=10, description="최대 결과 수")

class SearchGlossaryTool:
    """도메인 용어집 검색 도구"""

    name = "search_glossary"
    description = """도메인 용어와 관련 테이블을 검색합니다.

    사용 시점:
    - SQL 생성 전에 비즈니스 용어 이해가 필요할 때
    - RTF, PSI, OEE 등 약어의 의미를 확인할 때
    - 관련 테이블을 찾을 때

    반환값:
    - matched_terms: 매칭된 용어집 항목
    - related_tables: 관련 테이블 목록
    - domain_context: SQL 생성에 사용할 컨텍스트
    """

    def __init__(self, target_id: str = None):
        self.target_id = target_id

    async def execute(self, query: str, limit: int = 10) -> dict:
        """도메인 용어 검색 실행"""
        domain_service = get_domain_knowledge_service(self.target_id)
        keyword_service = get_keyword_mapping_service(self.target_id)

        # 1. 용어집 검색
        glossary_matches = await domain_service.search_glossary(
            query=query,
            limit=limit
        )

        # 2. 관련 테이블 추출
        related_tables = []
        for entry in glossary_matches:
            if entry.related_tables:
                related_tables.extend(entry.related_tables)
        related_tables = list(set(related_tables))

        # 3. Hybrid 검색으로 추가 테이블 찾기
        hybrid_results = await keyword_service.hybrid_search(
            query=query,
            top_k=5
        )

        # 4. 도메인 컨텍스트 구성
        context_result = await domain_service.build_domain_context(
            query=query,
            schema_tables=related_tables,
            pre_matched_glossary=glossary_matches
        )

        return {
            "matched_terms": [g.model_dump() for g in glossary_matches],
            "related_tables": related_tables,
            "hybrid_results": [r.model_dump() for r in hybrid_results],
            "domain_context": context_result.context
        }

    def as_langchain_tool(self) -> StructuredTool:
        return StructuredTool.from_function(
            name=self.name,
            description=self.description,
            func=self.execute,
            args_schema=SearchGlossaryInput,
            coroutine=self.execute
        )
```

#### 4.2.2 sql_query (파이프라인 래핑)

```python
from app.agents.graph import run_sql_agent

class SQLQueryInput(BaseModel):
    question: str = Field(description="SQL로 변환할 자연어 질문")
    domain_context: Optional[str] = Field(
        default=None,
        description="search_glossary에서 얻은 도메인 컨텍스트"
    )

class SQLQueryTool:
    """기존 LangGraph SQL 파이프라인을 래핑한 도구"""

    name = "sql_query"
    description = """자연어를 SQL로 변환하고 실행합니다.

    사용 시점:
    - 데이터베이스에서 데이터를 조회할 때
    - search_glossary로 컨텍스트를 얻은 후 사용

    내부 동작:
    1. 스키마 검색 (tri-hybrid: glossary + keyword + vector)
    2. Few-shot 예시 검색
    3. SQL 생성 (LLM)
    4. SQL 실행
    5. 결과 평가

    반환값:
    - sql: 생성된 SQL 쿼리
    - data: 실행 결과 데이터
    - success: 실행 성공 여부
    - row_count: 결과 행 수
    """

    def __init__(self, target_id: str = None):
        self.target_id = target_id

    async def execute(
        self,
        question: str,
        domain_context: str = None
    ) -> dict:
        """기존 LangGraph 파이프라인 호출"""

        # 기존 run_sql_agent 호출
        # domain_context_override 파라미터 추가 필요
        result = await run_sql_agent(
            user_query=question,
            session_id=None,
            llm_model=None,
            target_id=self.target_id,
            domain_context_override=domain_context
        )

        return {
            "sql": result.get("generated_sql", ""),
            "explanation": result.get("sql_explanation", ""),
            "data": result.get("query_result", []),
            "columns": result.get("columns", []),
            "row_count": len(result.get("query_result", [])),
            "success": result.get("execution_success", False),
            "error": result.get("error_message"),
            "llm_score": result.get("llm_score", 0.0)
        }

    def as_langchain_tool(self) -> StructuredTool:
        return StructuredTool.from_function(
            name=self.name,
            description=self.description,
            func=self.execute,
            args_schema=SQLQueryInput,
            coroutine=self.execute
        )
```

#### 4.2.3 visualize

```python
from app.agents.tools.viz_tools import (
    analyze_data_characteristics,
    generate_chart_config
)

class VisualizeInput(BaseModel):
    data: List[Dict[str, Any]] = Field(description="시각화할 데이터")
    columns: List[str] = Field(description="컬럼 목록")
    user_preference: Optional[str] = Field(
        default=None,
        description="사용자 선호 차트 유형"
    )

class VisualizeTool:
    """데이터 시각화 도구"""

    name = "visualize"
    description = """쿼리 결과를 차트로 시각화합니다.

    사용 시점:
    - sql_query 실행 후 결과를 시각화할 때

    지원 차트:
    - line: 시계열 추이
    - bar: 카테고리별 비교
    - stacked_bar: 누적 비교
    - pie: 비율
    - scatter: 상관관계

    반환값:
    - chart_type: 선택된 차트 유형
    - chart_config: ECharts 설정 객체
    """

    async def execute(
        self,
        data: List[Dict],
        columns: List[str],
        user_preference: str = None
    ) -> dict:
        """시각화 설정 생성"""

        # 데이터 특성 분석
        analysis = analyze_data_characteristics(columns, data)

        # 차트 설정 생성
        chart_config = await generate_chart_config(
            data=data,
            columns=columns,
            analysis=analysis,
            user_preference=user_preference
        )

        return {
            "chart_type": chart_config.get("chart_type", "table"),
            "chart_config": chart_config,
            "data_analysis": analysis
        }

    def as_langchain_tool(self) -> StructuredTool:
        return StructuredTool.from_function(
            name=self.name,
            description=self.description,
            func=self.execute,
            args_schema=VisualizeInput,
            coroutine=self.execute
        )
```

### 4.3 메모리 시스템 (`memory.py`)

```python
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional
from datetime import datetime

@dataclass
class ShortTermMemory:
    """세션 내 단기 메모리"""

    session_id: str
    react_steps: List[Dict] = field(default_factory=list)
    conversation_turns: List[Dict] = field(default_factory=list)
    current_schema_context: str = ""
    current_domain_context: str = ""

    def add_step(self, thought: str, action: str, observation: str):
        """ReAct 스텝 추가"""
        self.react_steps.append({
            "thought": thought,
            "action": action,
            "observation": observation,
            "timestamp": datetime.utcnow().isoformat()
        })

    def add_turn(self, user_query: str, response: Dict):
        """대화 턴 추가"""
        self.conversation_turns.append({
            "user_query": user_query,
            "response": response,
            "timestamp": datetime.utcnow().isoformat()
        })
        # 최근 10턴만 유지
        if len(self.conversation_turns) > 10:
            self.conversation_turns = self.conversation_turns[-10:]

    def get_context_for_prompt(self) -> str:
        """프롬프트용 컨텍스트 생성"""
        if not self.conversation_turns:
            return ""

        context = "### Previous Conversation:\n"
        for turn in self.conversation_turns[-5:]:
            context += f"User: {turn['user_query']}\n"
            if 'sql' in turn.get('response', {}):
                context += f"SQL: {turn['response']['sql']}\n"
        return context


class LongTermMemory:
    """영구 장기 메모리 (FeedbackService 연동)"""

    def __init__(self, target_id: str = None):
        self.target_id = target_id
        self.feedback_service = get_feedback_service()

    async def get_similar_examples(
        self,
        query: str,
        limit: int = 3
    ) -> List[Dict]:
        """유사한 과거 쿼리 검색"""
        return await self.feedback_service.get_similar_golden_examples(
            user_query=query,
            limit=limit,
            min_similarity=0.5
        )

    async def save_successful_query(
        self,
        user_query: str,
        sql: str,
        result_summary: str
    ):
        """성공한 쿼리 저장"""
        await self.feedback_service.record_query(
            session_id=self.session_id,
            user_query=user_query,
            generated_sql=sql,
            execution_success=True,
            target_id=self.target_id
        )


class MemoryManager:
    """메모리 통합 관리자"""

    def __init__(self, session_id: str, target_id: str = None):
        self.session_id = session_id
        self.short_term = ShortTermMemory(session_id)
        self.long_term = LongTermMemory(target_id)

    async def get_context(self) -> str:
        """프롬프트용 전체 컨텍스트"""
        return self.short_term.get_context_for_prompt()

    async def save_turn(self, user_query: str, result: Dict):
        """턴 저장"""
        self.short_term.add_turn(user_query, result)

        # 성공시 장기 메모리에도 저장
        if result.get("success"):
            await self.long_term.save_successful_query(
                user_query=user_query,
                sql=result.get("sql", ""),
                result_summary=str(result.get("output", ""))
            )
```

### 4.4 로깅 시스템 (`logger.py`)

```python
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Dict, Any, Optional
from enum import Enum

class StepType(str, Enum):
    THOUGHT = "thought"
    ACTION = "action"
    OBSERVATION = "observation"
    FINAL_ANSWER = "final_answer"
    ERROR = "error"

@dataclass
class ReActStepLog:
    """ReAct 스텝 로그 항목"""
    step_number: int
    step_type: StepType
    content: str
    tool_name: Optional[str] = None
    tool_input: Optional[Dict] = None
    tool_output: Optional[Dict] = None
    duration_ms: int = 0
    timestamp: datetime = field(default_factory=datetime.utcnow)

class ReActLogger:
    """ReAct 실행 로거"""

    def __init__(self, session_id: str):
        self.session_id = session_id
        self.execution_id = str(uuid4())
        self.steps: List[ReActStepLog] = []
        self.started_at = datetime.utcnow()

    def log_step(self, intermediate_step: tuple):
        """LangChain intermediate_step 로깅"""
        action, observation = intermediate_step

        step_num = len(self.steps)

        # Action 로깅
        self.steps.append(ReActStepLog(
            step_number=step_num,
            step_type=StepType.ACTION,
            content=f"Called {action.tool}",
            tool_name=action.tool,
            tool_input=action.tool_input
        ))

        # Observation 로깅
        self.steps.append(ReActStepLog(
            step_number=step_num,
            step_type=StepType.OBSERVATION,
            content=str(observation)[:500],
            tool_output=observation if isinstance(observation, dict) else {"result": str(observation)}
        ))

    def get_summary(self) -> Dict:
        """실행 요약"""
        return {
            "execution_id": self.execution_id,
            "session_id": self.session_id,
            "total_steps": len(self.steps),
            "tools_used": list(set(s.tool_name for s in self.steps if s.tool_name)),
            "duration_ms": (datetime.utcnow() - self.started_at).total_seconds() * 1000,
            "steps": [self._step_to_dict(s) for s in self.steps]
        }

    def _step_to_dict(self, step: ReActStepLog) -> Dict:
        return {
            "step_number": step.step_number,
            "type": step.step_type.value,
            "content": step.content,
            "tool_name": step.tool_name,
            "tool_input": step.tool_input,
            "timestamp": step.timestamp.isoformat()
        }
```

### 4.5 프롬프트 (`prompts.py`)

```python
from langchain.prompts import PromptTemplate

REACT_PROMPT_TEMPLATE = PromptTemplate.from_template("""You are a SQL Agent that helps users query databases using natural language.

## Available Tools
{tools}

## Tool Names
{tool_names}

## Instructions
1. ALWAYS start by using search_glossary to understand domain terms
2. Use sql_query to generate and execute SQL after understanding the context
3. Use visualize to create charts for the results
4. Think step by step before taking actions

## Format
Use the following format:

Question: the input question you must answer
Thought: you should always think about what to do
Action: the action to take, should be one of [{tool_names}]
Action Input: the input to the action (valid JSON)
Observation: the result of the action
... (this Thought/Action/Action Input/Observation can repeat N times)
Thought: I now know the final answer
Final Answer: the final answer to the original input question

## Important Rules
- Always search glossary first for domain terms (RTF, PSI, OEE, etc.)
- Use domain_context from search_glossary when calling sql_query
- If sql_query fails, analyze the error and try again with corrections
- Provide clear explanations in Korean

## Memory Context
{memory_context}

Begin!

Question: {input}
{agent_scratchpad}""")
```

---

## 5. API 통합

### 5.1 엔드포인트 수정 (`chat.py`)

```python
class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None
    stream: bool = True
    model: Optional[str] = None
    target_id: Optional[str] = None
    use_react: bool = False  # NEW: ReAct 모드 플래그

@router.post("/chat")
async def chat(request: ChatRequest):
    session_id = request.session_id or str(uuid4())

    if request.use_react:
        # ReAct 에이전트 사용
        agent = ReActSQLAgent(
            session_id=session_id,
            llm_model=request.model,
            target_id=request.target_id
        )

        if request.stream:
            return StreamingResponse(
                agent.run_stream(request.message),
                media_type="text/event-stream"
            )
        else:
            result = await agent.run(request.message)
            return result
    else:
        # 기존 LangGraph 사용
        return await run_sql_agent(...)
```

### 5.2 설정 추가 (`config.py`)

```python
class Settings(BaseSettings):
    # ... existing settings ...

    # ReAct Agent 설정
    USE_REACT_AGENT: bool = Field(
        default=False,
        description="Use ReAct agent instead of LangGraph"
    )
    REACT_MAX_ITERATIONS: int = Field(
        default=10,
        description="Maximum ReAct iterations"
    )
    REACT_VERBOSE: bool = Field(
        default=True,
        description="Enable verbose logging"
    )
```

---

## 6. 데이터 흐름

### 6.1 ReAct 실행 흐름

```
User: "RTF가 90% 이상인 제품을 보여줘"
        │
        ▼
┌─────────────────────────────────────────────────────────────────┐
│ Thought: RTF라는 용어의 의미와 관련 테이블을 파악해야 합니다.    │
│ Action: search_glossary                                        │
│ Action Input: {"query": "RTF 90% 제품", "limit": 5}           │
└─────────────────────────────────────────────────────────────────┘
        │
        ▼
┌─────────────────────────────────────────────────────────────────┐
│ Observation:                                                   │
│ {                                                              │
│   "matched_terms": [{"term": "RTF", "definition": "..."}],    │
│   "related_tables": ["rpt_rtf_daily"],                        │
│   "domain_context": "RTF는 Return To Forecast의 약자로..."    │
│ }                                                              │
└─────────────────────────────────────────────────────────────────┘
        │
        ▼
┌─────────────────────────────────────────────────────────────────┐
│ Thought: RTF 관련 정보를 얻었습니다. SQL을 생성하겠습니다.      │
│ Action: sql_query                                              │
│ Action Input: {                                                │
│   "question": "RTF가 90% 이상인 제품",                         │
│   "domain_context": "RTF는 Return To Forecast..."             │
│ }                                                              │
└─────────────────────────────────────────────────────────────────┘
        │
        ▼
┌─────────────────────────────────────────────────────────────────┐
│ Observation:                                                   │
│ {                                                              │
│   "sql": "SELECT product_name, rtf_value FROM rpt_rtf...",    │
│   "data": [...],                                              │
│   "success": true,                                            │
│   "row_count": 15                                             │
│ }                                                              │
└─────────────────────────────────────────────────────────────────┘
        │
        ▼
┌─────────────────────────────────────────────────────────────────┐
│ Thought: 데이터를 성공적으로 조회했습니다. 시각화하겠습니다.    │
│ Action: visualize                                              │
│ Action Input: {"data": [...], "columns": [...]}               │
└─────────────────────────────────────────────────────────────────┘
        │
        ▼
┌─────────────────────────────────────────────────────────────────┐
│ Observation:                                                   │
│ {"chart_type": "bar", "chart_config": {...}}                  │
└─────────────────────────────────────────────────────────────────┘
        │
        ▼
┌─────────────────────────────────────────────────────────────────┐
│ Thought: I now know the final answer                           │
│ Final Answer: RTF가 90% 이상인 제품은 총 15개입니다.           │
│ [차트와 데이터 테이블 함께 표시]                                │
└─────────────────────────────────────────────────────────────────┘
```

### 6.2 메모리 흐름

```
                    ┌─────────────────┐
                    │  User Request   │
                    └────────┬────────┘
                             │
                             ▼
┌────────────────────────────────────────────────────────────────┐
│                     MemoryManager                              │
├────────────────────────────────────────────────────────────────┤
│                                                                │
│  ┌─────────────────────┐    ┌─────────────────────┐          │
│  │   ShortTermMemory   │    │   LongTermMemory    │          │
│  ├─────────────────────┤    ├─────────────────────┤          │
│  │ • react_steps       │    │ • FeedbackService   │          │
│  │ • conversation_turns│    │   - golden_examples │          │
│  │ • schema_context    │    │   - query_history   │          │
│  │ • domain_context    │    │   - user_feedback   │          │
│  └─────────────────────┘    └─────────────────────┘          │
│                                                                │
│  get_context() ─────────────────────────────────────► Prompt  │
│                                                                │
│  save_turn() ◄──────────────────────────────────── Result     │
│                                                                │
└────────────────────────────────────────────────────────────────┘
```

---

## 7. 구현 일정

| 단계 | 기간 | 작업 내용 |
|------|------|----------|
| **Step 1** | Day 1 | 기본 구조 생성 (디렉토리, agent.py, prompts.py) |
| **Step 2** | Day 2-3 | 3개 도구 구현 (search_glossary, sql_query, visualize) |
| **Step 3** | Day 4-5 | 메모리 & 로깅 시스템 |
| **Step 4** | Day 6-7 | API 통합 & 테스트 |
| **Step 5** | Week 2+ | 점진적 마이그레이션 & 모니터링 |

---

## 8. 확장 계획 (Phase 2+)

Phase 1 완료 후 추가할 도구들:

| 도구 | 설명 |
|------|------|
| `python_analysis` | pandas/numpy 기반 데이터 분석 |
| `run_simulator` | 내부 시뮬레이터 실행 |
| `compare_datasets` | 데이터셋 비교 분석 |
| `generate_data` | 테스트/시나리오 데이터 생성 |
| `statistical_test` | 통계 검정 수행 |

---

## 9. 참고 자료

- [LLM Powered Autonomous Agents](https://lilianweng.github.io/posts/2023-06-23-agent/) - Lilian Weng
- [ReAct: Synergizing Reasoning and Acting in Language Models](https://arxiv.org/abs/2210.03629) - Yao et al.
- [LangChain ReAct Agent Documentation](https://python.langchain.com/docs/modules/agents/agent_types/react)
