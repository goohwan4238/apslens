"""
LangGraph Agent State Definition.
=================================

LangGraph 에이전트의 상태(State)를 정의하는 모듈입니다.

LangGraph는 상태 기반 그래프(State Graph) 패턴을 사용합니다.
- 각 노드(Node)는 상태를 읽고 수정합니다
- 노드 간 데이터 전달은 상태 객체를 통해 이루어집니다
- 상태는 전체 워크플로우의 "메모리" 역할을 합니다

주요 개념:
---------
1. AgentState: 에이전트 실행 전체에서 공유되는 상태 객체
2. NodeType: 각 노드를 식별하는 열거형
3. ExecutionStatus: 노드 실행 상태 (대기/실행중/완료/실패)
4. NodeProgress: 개별 노드의 진행 상황 추적
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from langgraph.graph import MessagesState


class NodeType(str, Enum):
    """
    에이전트 노드 타입 정의.

    SQL 에이전트는 10개의 노드로 구성됩니다:

    [메인 흐름] - 정상 실행 시 순차적으로 실행
    1. QUERY_REWRITE       : 대화 맥락을 반영하여 질문 정제 (LLM)
    2. GLOSSARY_PRE_SEARCH : 도메인 용어집 검색 및 관련 테이블 추출 (NEW)
    3. SCHEMA_SEARCH       : 사용자 질문과 관련된 테이블 스키마 검색
    4. QUERY_GENERATE      : LLM을 사용하여 SQL 쿼리 생성
    5. QUERY_VALIDATE      : 생성된 SQL의 안전성/구문 검증
    6. QUERY_EXECUTE       : 검증된 SQL을 데이터베이스에서 실행
    7. RESULT_EVALUATE     : 쿼리 결과의 품질을 LLM으로 평가
    8. VISUALIZE           : 결과에 적합한 차트 타입 및 설정 생성
    9. RESPONSE_GENERATE   : 사용자에게 보여줄 자연어 응답 생성

    [에러 처리]
    10. ERROR_HANDLER      : 오류 발생 시 재시도 또는 에러 메시지 생성
    """

    QUERY_REWRITE = "query_rewrite"
    GLOSSARY_PRE_SEARCH = "glossary_pre_search"  # NEW: Schema Search 전에 도메인 지식 검색
    SCHEMA_SEARCH = "schema_search"
    QUERY_GENERATE = "query_generate"
    QUERY_VALIDATE = "query_validate"
    QUERY_EXECUTE = "query_execute"
    RESULT_EVALUATE = "result_evaluate"
    VISUALIZE = "visualize"
    ERROR_HANDLER = "error_handler"
    RESPONSE_GENERATE = "response_generate"


class ExecutionStatus(str, Enum):
    """
    노드 실행 상태.

    각 노드는 다음 상태 중 하나를 가집니다:
    - PENDING   : 아직 실행되지 않음 (대기 중)
    - RUNNING   : 현재 실행 중
    - COMPLETED : 성공적으로 완료됨
    - FAILED    : 실행 중 오류 발생
    - SKIPPED   : 조건에 의해 건너뜀 (예: 차트가 필요없는 경우)
    """

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass
class NodeProgress:
    """
    개별 노드의 진행 상황 추적.

    프론트엔드의 실시간 진행 표시를 위해 사용됩니다.
    SSE(Server-Sent Events)를 통해 각 노드의 진행 상황이 클라이언트로 전송됩니다.

    Attributes:
        node: 노드 타입 (NodeType enum)
        status: 현재 실행 상태
        message: 사용자에게 표시할 상태 메시지 (예: "Generating SQL...")
        started_at: 노드 실행 시작 시간
        completed_at: 노드 실행 완료 시간
        metadata: 노드별 추가 데이터 (예: 발견된 테이블 수, 쿼리 실행 시간 등)
    """

    node: NodeType
    status: ExecutionStatus = ExecutionStatus.PENDING
    message: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


class AgentState(MessagesState):
    """
    SQL 에이전트의 전체 상태를 관리하는 클래스.

    LangGraph의 MessagesState를 상속하여 메시지 히스토리를 자동으로 관리합니다.
    사용자 질문부터 최종 응답까지 전체 파이프라인의 데이터를 추적합니다.

    상태는 크게 다음 카테고리로 구분됩니다:

    [1] 입력 데이터
    ---------------
    - user_query: 사용자가 입력한 자연어 질문
    - session_id: 세션 식별자 (대화 히스토리 관리용)

    [2] 스키마 검색 결과
    -------------------
    - relevant_tables: 벡터 검색으로 찾은 관련 테이블 목록
    - schema_context: LLM 프롬프트에 포함할 스키마 정보 문자열

    [3] SQL 생성 결과
    ----------------
    - generated_sql: LLM이 생성한 SQL 쿼리
    - sql_explanation: SQL 쿼리에 대한 LLM의 설명

    [4] 검증 결과
    ------------
    - is_valid: SQL이 유효한지 여부
    - validation_errors: 검증 오류 목록
    - is_safe: SQL이 안전한지 여부 (INSERT/DELETE 등 차단)
    - safety_issues: 안전성 관련 문제점 목록

    [5] 실행 결과
    ------------
    - query_result: SQL 실행 결과 (데이터, 컬럼, 행 수)
    - execution_success: 실행 성공 여부
    - execution_error: 실행 오류 메시지
    - execution_time_ms: 실행 소요 시간 (밀리초)

    [6] 평가 결과
    ------------
    - llm_score: LLM이 평가한 쿼리 품질 점수 (0.0~1.0)
    - evaluation_feedback: 평가에 대한 피드백 텍스트

    [7] 시각화 설정
    --------------
    - chart_type: 추천 차트 타입 (bar, line, pie, table 등)
    - chart_config: ECharts 설정 객체

    [8] 최종 응답
    ------------
    - final_response: 사용자에게 표시할 자연어 응답

    [9] 진행 추적
    ------------
    - current_node: 현재 실행 중인 노드
    - node_progress: 모든 노드의 진행 상황 목록
    - retry_count: 현재 재시도 횟수
    - max_retries: 최대 재시도 횟수 (기본: 3)

    [10] Few-shot 학습
    -----------------
    - similar_queries: 유사한 이전 쿼리들 (Golden Examples)

    [11] 에러 상태
    -------------
    - error: 현재 발생한 에러 메시지
    - should_retry: 재시도해야 하는지 여부
    """

    # ========================================
    # [1] 입력 데이터 (Input)
    # ========================================
    user_query: str = ""
    """사용자가 입력한 자연어 질문. 예: "서울에 있는 고객 목록을 보여줘" """

    session_id: Optional[str] = None
    """세션 ID. 동일 사용자의 대화 히스토리를 관리하는 데 사용"""

    llm_model: Optional[str] = None
    """
    사용할 LLM 모델명. None이면 settings.llm_model 사용.
    예: "gpt-4o-mini", "gpt-4o", "o1-mini"
    """

    # ========================================
    # [2] 질문 정제 (Query Rewriting)
    # ========================================
    rewritten_query: str = ""
    """
    LLM이 대화 맥락을 반영하여 정제한 질문.
    예: "천단위 구분점 찍어줘"
    -> "이전 SQL 결과에서 revenue 컬럼에 TO_CHAR로 천단위 구분점 추가"
    """

    is_followup_query: bool = False
    """이전 대화를 참조하는 후속 질문인지 여부"""

    rewrite_reasoning: str = ""
    """질문 정제 과정에서의 LLM 추론 내용"""

    # ========================================
    # [3] 도메인 지식 검색 (Glossary Pre-Search)
    # ========================================
    glossary_matches: List[Dict[str, Any]] = []
    """
    Glossary 검색에서 매칭된 도메인 용어 목록.
    Schema Search 전에 검색되어 관련 테이블 힌트를 제공.

    각 항목은 DomainGlossaryResponse 형식:
    {
        "term": "RTF",
        "full_name": "Return To Forecast",
        "definition": "납기충족율...",
        "related_tables": ["rpt_shipment_plan", "rpt_demand"],
        "formula": "SUM(...) / SUM(...) * 100"
    }
    """

    glossary_related_tables: List[str] = []
    """
    Glossary 매칭 결과에서 추출한 관련 테이블 목록.
    Schema Search에 힌트로 전달되어 관련 테이블 검색을 강화.

    예: ["rpt_shipment_plan", "rpt_demand", "rpt_psi"]
    """

    enhanced_search_query: str = ""
    """
    LLM이 도메인 컨텍스트를 활용하여 개선한 검색 쿼리.
    Schema Search에 사용되어 더 정확한 테이블 매칭을 지원.

    예: "RTF 90% 제품" → "RTF 납기충족율 rpt_shipment_plan rpt_demand 제품"
    """

    # ========================================
    # [4] 스키마 검색 결과 (Schema Search Results)
    # ========================================
    relevant_tables: List[Dict[str, Any]] = []
    """
    벡터 유사도 검색으로 찾은 관련 테이블 목록.
    각 항목은 table_name, content, similarity, metadata를 포함.
    """

    schema_context: str = ""
    """
    LLM 프롬프트에 삽입할 스키마 컨텍스트.
    format_schema_context() 함수로 생성되며, 테이블/컬럼 정보를 포함.
    """

    # ========================================
    # [3] SQL 생성 (Query Generation)
    # ========================================
    generated_sql: str = ""
    """LLM이 생성한 SQL SELECT 쿼리"""

    sql_explanation: str = ""
    """생성된 SQL에 대한 LLM의 설명"""

    # ========================================
    # [4] SQL 검증 (Validation)
    # ========================================
    is_valid: bool = False
    """SQL 구문이 유효한지 여부"""

    validation_errors: List[str] = []
    """검증 과정에서 발견된 오류 목록"""

    is_safe: bool = True
    """
    SQL이 안전한지 여부.
    INSERT, UPDATE, DELETE, DROP 등의 위험한 명령은 차단됨.
    """

    safety_issues: List[str] = []
    """안전성 검사에서 발견된 문제점 목록"""

    # ========================================
    # [5] SQL 실행 (Execution)
    # ========================================
    query_result: Dict[str, Any] = {}
    """
    SQL 실행 결과. 다음 구조를 가짐:
    {
        "data": [{...}, {...}],      # 결과 행 배열
        "columns": [{"name": "id", "type": "integer"}, ...],  # 컬럼 정보
        "row_count": 10              # 총 행 수
    }
    """

    execution_success: bool = False
    """SQL 실행 성공 여부"""

    execution_error: Optional[str] = None
    """실행 중 발생한 에러 메시지"""

    execution_time_ms: int = 0
    """SQL 실행 소요 시간 (밀리초)"""

    # ========================================
    # [6] 결과 평가 (Evaluation)
    # ========================================
    llm_score: float = 0.0
    """
    LLM이 평가한 쿼리 품질 점수 (0.0 ~ 1.0).
    - 사용자 질문에 적합한가?
    - 결과가 합리적인가?
    - 올바른 컬럼이 선택되었는가?
    """

    evaluation_feedback: str = ""
    """LLM의 평가 피드백 텍스트"""

    # ========================================
    # [7] 시각화 (Visualization)
    # ========================================
    chart_type: Optional[str] = None
    """
    추천 차트 타입:
    - "bar": 막대 그래프 (카테고리 비교)
    - "line": 선 그래프 (시계열 데이터)
    - "pie": 파이 차트 (비율 표시)
    - "scatter": 산점도 (두 수치 변수 상관관계)
    - "table": 테이블 (기본, 또는 복잡한 데이터)
    """

    chart_config: Dict[str, Any] = {}
    """ECharts 라이브러리에 전달할 차트 설정 객체"""

    # ========================================
    # [8] 최종 응답 (Response)
    # ========================================
    final_response: str = ""
    """사용자에게 표시할 자연어 요약 응답"""

    # ========================================
    # [9] 진행 추적 (Progress Tracking)
    # ========================================
    current_node: Optional[NodeType] = None
    """현재 실행 중인 노드"""

    node_progress: List[NodeProgress] = []
    """모든 노드의 진행 상황 목록"""

    retry_count: int = 0
    """현재 재시도 횟수"""

    max_retries: int = 3
    """최대 재시도 횟수. 이 횟수를 초과하면 에러 응답 반환"""

    # ========================================
    # [10] Few-shot 학습 (Golden Examples)
    # ========================================
    similar_queries: List[Dict[str, Any]] = []
    """
    유사한 이전 성공 쿼리들.
    Few-shot 프롬프팅을 위해 사용됨.
    각 항목: {"user_query": "...", "generated_sql": "..."}
    """

    # ========================================
    # [11] 대화 컨텍스트 (Conversation Context)
    # ========================================
    conversation_context: str = ""
    """
    이전 대화 내용을 담은 컨텍스트 문자열.
    LLM 프롬프트에 포함되어 후속 질문을 이해하는 데 사용됨.

    예시:
    ### Previous Conversation:
    [Turn 1]
    User: 서울 고객 목록 보여줘
    SQL: SELECT * FROM customers WHERE city='서울'
    Result: 5 rows returned
    """

    last_query_context: Dict[str, Any] = {}
    """
    가장 최근 쿼리의 상세 컨텍스트 (성공/실패 무관).
    "그것", "그 중에서" 같은 대명사 참조 해결에 사용.

    구조:
    {
        "user_query": "서울 고객 목록",
        "sql": "SELECT * FROM customers WHERE city='서울'",
        "result_summary": "5 rows returned",
        "success": True
    }
    """

    last_successful_query_context: Dict[str, Any] = {}
    """
    가장 최근 성공한 쿼리의 컨텍스트.
    실패한 쿼리를 건너뛰고 마지막으로 성공한 쿼리를 저장.
    "이전 성공한 쿼리 기준으로 수정해줘" 같은 요청에 사용.

    구조:
    {
        "user_query": "서울 고객 목록",
        "sql": "SELECT * FROM customers WHERE city='서울'",
        "result_summary": "5 rows returned",
        "success": True
    }
    """

    # ========================================
    # [12] 에러 상태 (Error State)
    # ========================================
    error: Optional[str] = None
    """현재 발생한 에러 메시지"""

    should_retry: bool = False
    """재시도 가능한 에러인지 여부"""

    failed_sql: Optional[str] = None
    """SQL 실행 실패 시 저장되는 실패한 SQL. 재시도 시 수정 참고용"""

    llm_error_analysis: str = ""
    """LLM이 분석한 에러 원인과 수정 힌트"""

    error_type: Optional[str] = None
    """에러 유형: 'execution_error', 'validation_error', 'schema_error' 등"""

    additional_search_hint: str = ""
    """SEARCH_SCHEMA 재시도 시 LLM이 제안한 추가 검색 키워드"""

    # ========================================
    # [13] 단계별 로깅 (Step Logging)
    # ========================================
    step_logger: Optional[Any] = None
    """StepLogger 인스턴스. 각 노드의 상세 실행 로그를 기록"""

    execution_log_id: Optional[str] = None
    """실행 로그 ID. 프론트엔드에서 로그 조회에 사용"""

    # ========================================
    # [14] Intent Stack (수정 의도 추적)
    # ========================================
    intent_stack: Dict[str, Any] = {}
    """
    누적된 수정 의도 스택 (직렬화된 IntentStack).

    연속적인 후속 질문에서 사용자의 수정 의도를 추적합니다.
    예: "속성 추가해줘" → "한 행으로 보여줘" 시 속성 추가 의도 유지

    구조:
    {
        "intents": [
            {"intent_type": "add_column", "description": "속성 추가", ...},
            {"intent_type": "change_aggregation", ...}
        ],
        "base_query": "25년 매출 프로젝트",
        "base_sql": "SELECT ...",
        "current_turn": 3
    }
    """

    extracted_intents: List[Dict[str, Any]] = []
    """
    현재 질문에서 추출된 의도들.
    query_rewrite_node에서 추출, query_generate_node에서 참조.
    """

    is_new_query_context: bool = False
    """
    현재 질문이 완전히 새로운 맥락인지 여부.
    True면 intent_stack이 초기화됨.
    """

    # ========================================
    # [15] ReAct 에이전트 연동 (Domain Context Override)
    # ========================================
    domain_context_override: Optional[str] = None
    """
    ReAct 에이전트에서 전달된 도메인 컨텍스트 오버라이드.
    ReAct의 search_glossary 도구가 이미 도메인 컨텍스트를 제공한 경우,
    glossary_pre_search_node를 스킵하고 이 컨텍스트를 직접 사용.

    예:
    "## 도메인 용어 정보
    ### RTF
    - 정의: 납기충족율 (Return To Forecast)
    - 수식: SUM(출하량) / SUM(계획량) * 100
    - 관련 테이블: rpt_shipment_plan, rpt_demand"
    """

    # ========================================
    # [16] 의미론적 유사도 및 대화 상태 (Phase 2)
    # ========================================
    query_similarity: float = 1.0
    """
    현재 질문과 이전 base_query 간의 의미론적 유사도 (0.0 ~ 1.0).
    - 높을수록 비슷한 주제 (후속 질문 가능성 높음)
    - 낮을수록 다른 주제 (새 질문 가능성 높음)

    NEW_QUERY 판단에 사용:
    - similarity < settings.similarity_threshold_hard (0.3): 무조건 새 질문
    - similarity < settings.similarity_threshold (0.5): 새 질문 후보
    """

    conversation_state: Dict[str, Any] = {}
    """
    대화 상태 머신 (직렬화된 ConversationStateMachine).

    대화 흐름 상태를 추적하여 NEW_QUERY 판단을 보조합니다.

    구조:
    {
        "current_state": "result_refinement",  # initial, data_exploration, etc.
        "state_history": ["initial", "data_exploration", "result_refinement"],
        "last_transition_reason": "결과 정제 모드"
    }
    """


def create_initial_state(
    user_query: str,
    session_id: Optional[str] = None,
    llm_model: Optional[str] = None,
    target_id: Optional[str] = None,
    domain_context_override: Optional[str] = None,
) -> Dict[str, Any]:
    """
    사용자 질문으로부터 초기 에이전트 상태를 생성합니다.

    이 함수는 그래프 실행 시작점에서 호출됩니다.
    모든 상태 필드를 기본값으로 초기화하고, 모든 노드의 진행 상황을 PENDING으로 설정합니다.

    Args:
        user_query: 사용자가 입력한 자연어 질문
        session_id: 선택적 세션 식별자
        llm_model: 사용할 LLM 모델명 (None이면 settings.llm_model 사용)
        target_id: 대상 데이터베이스 ID (None이면 기본 타겟 사용)
        domain_context_override: ReAct 에이전트에서 전달된 도메인 컨텍스트 (선택)

    Returns:
        Dict: AgentState 필드를 포함하는 딕셔너리

    Example:
        >>> state = create_initial_state("서울 고객 목록을 보여줘", llm_model="gpt-4o")
        >>> graph.invoke(state)
    """
    now = datetime.utcnow()

    # 모든 노드의 초기 진행 상태 생성 (ERROR_HANDLER 제외)
    # ERROR_HANDLER는 에러 발생 시에만 실행되므로 제외
    node_progress = [
        NodeProgress(node=NodeType.QUERY_REWRITE),
        NodeProgress(node=NodeType.GLOSSARY_PRE_SEARCH),  # NEW: 도메인 지식 검색
        NodeProgress(node=NodeType.SCHEMA_SEARCH),
        NodeProgress(node=NodeType.QUERY_GENERATE),
        NodeProgress(node=NodeType.QUERY_VALIDATE),
        NodeProgress(node=NodeType.QUERY_EXECUTE),
        NodeProgress(node=NodeType.RESULT_EVALUATE),
        NodeProgress(node=NodeType.VISUALIZE),
        NodeProgress(node=NodeType.RESPONSE_GENERATE),
    ]

    return {
        # LangGraph MessagesState 필수 필드
        "messages": [],

        # 입력
        "user_query": user_query,
        "session_id": session_id,
        "llm_model": llm_model,
        "target_id": target_id,

        # 질문 정제
        "rewritten_query": "",
        "is_followup_query": False,
        "rewrite_reasoning": "",

        # 도메인 지식 검색 (Glossary Pre-Search)
        "glossary_matches": [],
        "glossary_related_tables": [],
        "enhanced_search_query": "",

        # 스키마 검색
        "relevant_tables": [],
        "schema_context": "",

        # SQL 생성
        "generated_sql": "",
        "sql_explanation": "",

        # 검증
        "is_valid": False,
        "validation_errors": [],
        "is_safe": True,
        "safety_issues": [],

        # 실행
        "query_result": {},
        "execution_success": False,
        "execution_error": None,
        "execution_time_ms": 0,

        # 평가
        "llm_score": 0.0,
        "evaluation_feedback": "",

        # 시각화
        "chart_type": None,
        "chart_config": {},

        # 응답
        "final_response": "",

        # 진행 추적
        "current_node": None,
        "node_progress": node_progress,
        "retry_count": 0,
        "max_retries": 3,

        # Few-shot
        "similar_queries": [],

        # 대화 컨텍스트
        "conversation_context": "",
        "last_query_context": {},
        "last_successful_query_context": {},

        # 에러
        "error": None,
        "should_retry": False,
        "failed_sql": None,
        "llm_error_analysis": "",
        "error_type": None,
        "additional_search_hint": "",

        # 단계별 로깅
        "step_logger": None,
        "execution_log_id": None,

        # Intent Stack (수정 의도 추적)
        "intent_stack": {},
        "extracted_intents": [],
        "is_new_query_context": False,

        # 의미론적 유사도 및 대화 상태 (Phase 2)
        "query_similarity": 1.0,
        "conversation_state": {},

        # ReAct 에이전트 연동
        "domain_context_override": domain_context_override,
    }
