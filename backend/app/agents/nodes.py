"""
LangGraph Agent Nodes.
======================

이 모듈은 SQL 에이전트 그래프의 각 노드(Node)를 구현합니다.

노드 개요
--------
LangGraph에서 노드는 그래프의 각 단계에서 실행되는 함수입니다.
각 노드는:
1. 현재 상태(state)를 입력으로 받습니다
2. 특정 작업을 수행합니다
3. 상태 업데이트를 딕셔너리로 반환합니다

노드 함수의 기본 구조:

    async def node_name(state: Dict[str, Any]) -> Dict[str, Any]:
        # 1. 현재 상태에서 필요한 데이터 추출
        data = state.get("some_field", default_value)

        # 2. 작업 수행
        result = do_something(data)

        # 3. 상태 업데이트 반환 (변경된 필드만)
        return {
            "updated_field": result,
            "current_node": NodeType.NEXT_NODE,
        }

노드 목록
--------
1. schema_search_node    : 관련 테이블 스키마 검색 (ChromaDB 벡터 검색)
2. query_generate_node   : SQL 쿼리 생성 (LLM 호출)
3. query_validate_node   : SQL 안전성/구문 검증
4. query_execute_node    : PostgreSQL에서 SQL 실행
5. result_evaluate_node  : 결과 품질 평가 (LLM 호출)
6. visualize_node        : 차트 타입 및 설정 생성
7. response_generate_node: 자연어 응답 생성 (LLM 호출)
8. error_handler_node    : 에러 처리 및 재시도 결정
"""

from datetime import datetime
from typing import Any, Dict, Optional

from langchain_core.messages import AIMessage, HumanMessage
from langchain_openai import ChatOpenAI

from app.agents.state import AgentState, ExecutionStatus, NodeType
from app.agents.intent_types import IntentType, ModificationIntent, IntentStack, should_reset_by_keywords
from app.agents.conversation_state import ConversationStateMachine
from app.agents.tools.schema_tools import format_schema_context
from app.config import get_settings
from app.services.vector_store import VectorStoreService
from app.services.database import execute_query, execute_query_on_target
from app.services.prompt_service import get_prompt_service
from app.services.step_logger import StepLogger, StepType, StepStatus
from app.services.feedback_service import get_feedback_service
from app.services.static_examples import find_relevant_examples, format_static_examples_for_prompt
from app.services.fk_relationship_service import get_referenced_tables_async
from app.services.domain_knowledge_service import get_domain_knowledge_service

import logging

logger = logging.getLogger(__name__)


# ============================================================================
# 안전한 콘솔 출력 헬퍼 함수 (Windows cp949 인코딩 호환)
# ============================================================================


def safe_print(msg: str) -> None:
    """
    Windows 콘솔(cp949)에서 Unicode 문자를 안전하게 출력합니다.
    인코딩 에러 발생 시 대체 문자로 변환합니다.
    """
    try:
        print(msg)
    except UnicodeEncodeError:
        # 인코딩 실패 시 ASCII로 변환 (이모지 등 제거)
        print(msg.encode('ascii', errors='replace').decode('ascii'))


# ============================================================================
# 의미론적 유사도 계산 함수
# ============================================================================


async def compute_query_similarity(current_query: str, previous_query: str) -> float:
    """
    현재 질문과 이전 질문 간의 의미론적 유사도를 계산합니다.

    OpenAI embedding을 사용하여 cosine similarity를 계산합니다.
    이 값은 NEW_QUERY 판단에 사용됩니다.

    Args:
        current_query: 현재 사용자 질문
        previous_query: 이전 base_query (Intent Stack의 시작 질문)

    Returns:
        float: 0.0 ~ 1.0 사이의 유사도 점수
               높을수록 비슷한 주제, 낮을수록 다른 주제

    Example:
        >>> sim = await compute_query_similarity(
        ...     "프로젝트 속성 추가해줘",
        ...     "25년 매출 프로젝트 보여줘"
        ... )
        >>> print(sim)  # 약 0.6~0.8 (비슷한 주제)

        >>> sim = await compute_query_similarity(
        ...     "직원 목록 보여줘",
        ...     "25년 매출 프로젝트 보여줘"
        ... )
        >>> print(sim)  # 약 0.3~0.5 (다른 주제)
    """
    import numpy as np
    from openai import OpenAI

    if not current_query or not previous_query:
        return 1.0  # 비교할 수 없으면 연속으로 간주

    settings = get_settings()

    try:
        client = OpenAI(api_key=settings.openai_api_key)

        # 두 쿼리를 한 번에 임베딩 (API 호출 최소화)
        response = client.embeddings.create(
            input=[current_query, previous_query],
            model=settings.embedding_model,  # text-embedding-3-small
        )

        emb1 = np.array(response.data[0].embedding)
        emb2 = np.array(response.data[1].embedding)

        # Cosine similarity 계산
        similarity = float(np.dot(emb1, emb2) / (np.linalg.norm(emb1) * np.linalg.norm(emb2)))

        safe_print(f"[SIMILARITY] Query similarity: {similarity:.3f}")
        safe_print(f"  Current: {current_query[:50]}...")
        safe_print(f"  Previous: {previous_query[:50]}...")

        return similarity

    except Exception as e:
        safe_print(f"[SIMILARITY] Error computing similarity: {e}")
        return 1.0  # 에러 시 연속으로 간주 (안전한 기본값)


# ============================================================================
# 단계별 로깅 헬퍼 함수
# ============================================================================


def get_step_logger(state: Dict[str, Any]) -> Optional[StepLogger]:
    """상태에서 StepLogger를 안전하게 가져옵니다."""
    return state.get("step_logger")


# ============================================================================
# 진행 상태 업데이트 헬퍼 함수
# ============================================================================


def update_node_progress(
    state: Dict[str, Any],
    node_type: NodeType,
    status: ExecutionStatus,
    message: str = None,
) -> None:
    """
    특정 노드의 진행 상태를 업데이트합니다.

    이 함수는 프론트엔드의 실시간 진행 표시를 위해
    각 노드의 상태를 추적합니다.

    Args:
        state: 현재 에이전트 상태
        node_type: 업데이트할 노드 타입
        status: 새로운 실행 상태 (RUNNING, COMPLETED, FAILED 등)
        message: 사용자에게 표시할 상태 메시지

    Example:
        >>> update_node_progress(state, NodeType.SCHEMA_SEARCH,
        ...                      ExecutionStatus.RUNNING, "Searching schema...")
        >>> # ... 작업 수행 ...
        >>> update_node_progress(state, NodeType.SCHEMA_SEARCH,
        ...                      ExecutionStatus.COMPLETED, "Found 3 tables")
    """
    now = datetime.utcnow()

    # node_progress 리스트에서 해당 노드 찾아 업데이트
    for progress in state.get("node_progress", []):
        if progress.node == node_type:
            progress.status = status
            progress.message = message

            # 실행 시작 시간 기록
            if status == ExecutionStatus.RUNNING:
                progress.started_at = now
            # 완료 또는 실패 시간 기록
            elif status in [ExecutionStatus.COMPLETED, ExecutionStatus.FAILED]:
                progress.completed_at = now
            break


# ============================================================================
# 노드 0: 도메인 지식 사전 검색 (Glossary Pre-Search)
# ============================================================================


def _build_glossary_context_for_rewrite(matches: list) -> str:
    """Glossary 매칭 결과를 LLM 컨텍스트로 변환"""
    if not matches:
        return ""

    lines = ["## 인식된 도메인 용어:"]
    for g in matches:
        # DomainGlossaryResponse 또는 dict 둘 다 지원
        term = g.term if hasattr(g, 'term') else g.get('term', '')
        full_name = g.full_name if hasattr(g, 'full_name') else g.get('full_name')
        definition = g.definition if hasattr(g, 'definition') else g.get('definition', '')
        related_tables = g.related_tables if hasattr(g, 'related_tables') else g.get('related_tables', [])
        formula = g.formula if hasattr(g, 'formula') else g.get('formula')

        line = f"- **{term}**"
        if full_name:
            line += f" ({full_name})"
        line += f": {definition}"
        lines.append(line)
        if related_tables:
            lines.append(f"  - 관련 테이블: {', '.join(related_tables)}")
        if formula:
            lines.append(f"  - 수식: {formula}")

    return "\n".join(lines)


async def _enhance_query_with_llm(user_query: str, glossary_context: str, llm_model: str = None) -> str:
    """LLM을 활용하여 검색 쿼리 개선"""
    if not glossary_context:
        return user_query

    settings = get_settings()
    model = llm_model or settings.llm_model

    llm = ChatOpenAI(
        model=model,
        temperature=0.0,
        api_key=settings.openai_api_key,
    )

    prompt = f"""사용자 쿼리를 분석하고 데이터베이스 스키마 검색에 최적화된 형태로 개선하세요.

{glossary_context}

원본 쿼리: {user_query}

아래 작업을 수행하세요:
1. 도메인 용어가 있다면 관련 테이블명을 쿼리에 자연스럽게 추가
2. 약어나 전문 용어를 풀어서 표현
3. 검색에 유용한 핵심 키워드만 남기기

응답: 개선된 검색 쿼리만 출력 (설명 없이, 한 줄로)
"""

    try:
        response = await llm.ainvoke(prompt)
        enhanced = response.content.strip()
        # 빈 응답이나 너무 긴 응답 방지
        if enhanced and len(enhanced) < 500:
            return enhanced
        return user_query
    except Exception as e:
        safe_print(f"[WARNING] Query enhancement failed: {e}")
        return user_query


async def glossary_pre_search_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Schema Search 전에 도메인 용어집(Glossary)을 검색합니다.

    이 노드의 목적:
    1. 사용자 쿼리에서 도메인 용어 매칭 (RTF, PSI, BOH 등)
    2. 매칭된 용어의 관련 테이블(related_tables) 추출
    3. LLM을 활용하여 검색 쿼리 개선 (도메인 컨텍스트 반영)

    이 정보는 schema_search_node에 전달되어 더 정확한 테이블 검색을 지원합니다.

    ReAct 에이전트 연동:
    - domain_context_override가 제공된 경우, 검색을 스킵하고 바로 반환합니다.
    - ReAct의 search_glossary 도구가 이미 도메인 컨텍스트를 구축했기 때문입니다.
    """
    user_query = state.get("user_query", "")
    target_id = state.get("target_id")
    llm_model = state.get("llm_model")
    step_logger = get_step_logger(state)
    domain_context_override = state.get("domain_context_override")

    safe_print("\n" + "=" * 60)
    safe_print("[GLOSSARY PRE-SEARCH] Domain knowledge lookup")
    safe_print("=" * 60)
    safe_print(f"  User query: {user_query}")

    # Step logger 시작
    if step_logger:
        step_logger.start_step(
            StepType.GLOSSARY_PRE_SEARCH,
            input_data={
                "user_query": user_query,
                "target_id": target_id,
                "has_domain_context_override": bool(domain_context_override),
            }
        )

    # ==========================================================================
    # ReAct 에이전트에서 domain_context_override를 제공한 경우 검색 스킵
    # ==========================================================================
    if domain_context_override:
        safe_print("  [SKIP] Using domain_context_override from ReAct agent")
        safe_print(f"  Context preview: {domain_context_override[:200]}...")

        if step_logger:
            step_logger.end_step(
                status=StepStatus.SUCCESS,
                output_data={
                    "skipped": True,
                    "reason": "domain_context_override provided by ReAct agent",
                },
                details={
                    "domain_context_override_length": len(domain_context_override),
                }
            )

        return {
            "glossary_matches": [],
            "glossary_related_tables": [],
            "enhanced_search_query": user_query,
            # domain_context_override는 이미 state에 있으므로 전달 불필요
        }

    # 초기값
    glossary_matches = []
    glossary_related_tables = []
    enhanced_search_query = user_query
    matched_terms_info = []  # 상세 정보를 위한 리스트

    try:
        # 1. Glossary 키워드 검색
        domain_service = get_domain_knowledge_service(target_id=target_id)
        matched_glossary = await domain_service.search_glossary(
            query=user_query,
            limit=10
        )

        if matched_glossary:
            # dict 형태로 변환하여 저장 (serializable)
            glossary_matches = [
                g.model_dump() if hasattr(g, 'model_dump') else g
                for g in matched_glossary
            ]

            # 2. 관련 테이블 추출 및 상세 정보 수집
            for entry in matched_glossary:
                term = entry.term if hasattr(entry, 'term') else entry.get('term', '')
                definition = entry.definition if hasattr(entry, 'definition') else entry.get('definition', '')
                related = entry.related_tables if hasattr(entry, 'related_tables') else entry.get('related_tables', [])
                formula = entry.formula if hasattr(entry, 'formula') else entry.get('formula', '')

                matched_terms_info.append({
                    "term": term,
                    "definition": definition[:100] + "..." if len(definition) > 100 else definition,
                    "related_tables": related or [],
                    "formula": formula,
                })

                if related:
                    glossary_related_tables.extend(related)

            # 중복 제거
            glossary_related_tables = list(set(glossary_related_tables))

            # 3. LLM Query Enhancement
            glossary_context = _build_glossary_context_for_rewrite(matched_glossary)
            enhanced_search_query = await _enhance_query_with_llm(
                user_query,
                glossary_context,
                llm_model
            )

            # 상세 로깅
            safe_print(f"\n  [MATCHED TERMS] Found {len(matched_glossary)} glossary matches:")
            for i, info in enumerate(matched_terms_info):
                safe_print(f"    [{i+1}] {info['term']}")
                safe_print(f"        Definition: {info['definition']}")
                if info['related_tables']:
                    safe_print(f"        Related tables: {info['related_tables']}")
                if info['formula']:
                    safe_print(f"        Formula: {info['formula']}")

            safe_print(f"\n  [TABLES TO INCLUDE] {glossary_related_tables}")
            safe_print(f"  [ORIGINAL QUERY] {user_query}")
            safe_print(f"  [ENHANCED QUERY] {enhanced_search_query}")
        else:
            safe_print("  No glossary matches found for this query")

        # Step logger 성공
        if step_logger:
            step_logger.end_step(
                status=StepStatus.SUCCESS,
                output_data={
                    "matched_terms_count": len(matched_terms_info),
                    "matched_terms": [t["term"] for t in matched_terms_info],
                    "related_tables": glossary_related_tables,
                    "query_enhanced": enhanced_search_query != user_query,
                },
                details={
                    "matched_terms_info": matched_terms_info,
                    "original_query": user_query,
                    "enhanced_query": enhanced_search_query,
                    "glossary_related_tables": glossary_related_tables,
                }
            )

    except Exception as e:
        safe_print(f"  [WARNING] Glossary pre-search failed: {e}")
        # Step logger 에러
        if step_logger:
            step_logger.end_step(
                status=StepStatus.ERROR,
                error=str(e)
            )
        # 실패해도 계속 진행 (원본 쿼리 사용)

    safe_print("=" * 60 + "\n")

    return {
        "glossary_matches": glossary_matches,
        "glossary_related_tables": glossary_related_tables,
        "enhanced_search_query": enhanced_search_query,
        "current_node": NodeType.SCHEMA_SEARCH,
    }


# ============================================================================
# 노드 1: 스키마 검색 (Schema Search)
# ============================================================================


async def schema_search_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    사용자 질문과 관련된 데이터베이스 스키마를 검색합니다.

    additional_search_hint가 있으면 (에러 핸들러에서 제공) 검색 쿼리에 포함합니다.
    후속 질문에서 reuse_schema=True면 이전 검색 결과를 재사용합니다.
    """
    # ========================================================================
    # 스키마 캐싱 체크 (후속 질문 시 재검색 스킵)
    # ========================================================================
    reuse_schema = state.get("reuse_schema", False)
    cached_tables = state.get("relevant_tables", [])
    cached_context = state.get("schema_context", "")

    if reuse_schema and cached_tables and cached_context:
        safe_print("[SCHEMA] Reusing cached schema (follow-up query)")
        safe_print(f"[SCHEMA] Cached tables: {[t.get('table_name', t) if isinstance(t, dict) else t for t in cached_tables[:5]]}")
        update_node_progress(state, NodeType.SCHEMA_SEARCH, ExecutionStatus.COMPLETED,
                             "Reused cached schema")
        return {
            "relevant_tables": cached_tables,
            "schema_context": cached_context,
            "current_node": NodeType.QUERY_REWRITE,
        }

    # 진행 상태를 "실행 중"으로 업데이트
    update_node_progress(state, NodeType.SCHEMA_SEARCH, ExecutionStatus.RUNNING,
                         "Searching schema...")

    user_query = state["user_query"]
    additional_hint = state.get("additional_search_hint", "")  # LLM 에러 분석에서 제공한 힌트
    step_logger = get_step_logger(state)

    # ========================================================================
    # Glossary Pre-Search 결과 활용
    # ========================================================================
    # glossary_pre_search_node에서 추출한 정보 가져오기
    glossary_related_tables = state.get("glossary_related_tables", [])
    enhanced_search_query = state.get("enhanced_search_query", "")

    # 검색 쿼리 결정: enhanced_query > user_query
    base_query = enhanced_search_query if enhanced_search_query else user_query

    # 추가 힌트가 있으면 검색 쿼리에 포함
    search_query = base_query
    if additional_hint:
        search_query = f"{base_query} {additional_hint}"
        safe_print(f"[SCHEMA_SEARCH] Using additional hint from error analysis: {additional_hint}")

    # Glossary 관련 정보 상세 로깅
    safe_print("\n" + "=" * 60)
    safe_print("[SCHEMA SEARCH] Starting schema search")
    safe_print("=" * 60)
    safe_print(f"  Original query: {user_query}")
    if enhanced_search_query and enhanced_search_query != user_query:
        safe_print(f"  Enhanced query: {enhanced_search_query}")
    safe_print(f"  Final search query: {search_query}")
    if glossary_related_tables:
        safe_print(f"  Glossary tables to force-include: {glossary_related_tables}")
    else:
        safe_print("  No glossary tables to force-include")
    if additional_hint:
        safe_print(f"  Additional hint: {additional_hint}")

    # 단계별 로그 시작
    if step_logger:
        step_logger.start_step(
            StepType.SEARCH_SCHEMA,
            input_data={
                "user_query": user_query,
                "enhanced_query": enhanced_search_query if enhanced_search_query != user_query else None,
                "search_query": search_query,
                "glossary_tables_to_include": glossary_related_tables if glossary_related_tables else None,
                "additional_hint": additional_hint if additional_hint else None,
            }
        )

    try:
        # ========================================================================
        # Tri-Hybrid 검색 수행 (Glossary + Keyword + Vector)
        # 우선순위: Glossary (0.4) > Keyword (0.3) >= Vector (0.3)
        # ========================================================================
        from app.services.keyword_mapping_service import get_keyword_mapping_service

        target_id = state.get("target_id")
        keyword_service = get_keyword_mapping_service()
        hybrid_results = await keyword_service.hybrid_search(
            query=search_query,  # 힌트가 포함된 검색 쿼리 사용
            glossary_weight=0.4,  # Glossary 테이블 가중치 (최우선)
            keyword_weight=0.3,  # 키워드 매핑 가중치
            vector_weight=0.3,  # 벡터 유사도 가중치
            top_k=7 if additional_hint else 5,  # 재시도 시 더 많은 결과
            target_id=target_id,  # 타겟별 벡터 검색
            glossary_tables=glossary_related_tables,  # Glossary에서 추출한 관련 테이블
        )

        # 하이브리드 결과를 기존 format_schema_context 형식으로 변환
        results = [
            {
                "table_name": r.table_name,
                "content": r.content or f"Table: {r.table_name}",
                "similarity": r.combined_score,  # combined_score를 similarity로 사용
                "metadata": {
                    "glossary_score": r.glossary_score,
                    "keyword_score": r.keyword_score,
                    "vector_score": r.vector_score,
                    "matched_keywords": r.matched_keywords,
                    "is_glossary_match": r.is_glossary_match,
                },
            }
            for r in hybrid_results
        ]

        # Tri-Hybrid 검색 결과 상세 로깅
        safe_print(f"\n  [TRI-HYBRID SEARCH RESULTS] Found {len(results)} tables:")
        safe_print(f"    Weights: Glossary={0.4}, Keyword={0.3}, Vector={0.3}")
        for i, r in enumerate(results):
            gloss_score = r["metadata"].get("glossary_score", 0)
            kw_score = r["metadata"].get("keyword_score", 0)
            vec_score = r["metadata"].get("vector_score", 0)
            is_gloss = r["metadata"].get("is_glossary_match", False)
            matched_kw = r["metadata"].get("matched_keywords", [])
            gloss_marker = " [GLOSSARY]" if is_gloss else ""
            safe_print(f"    [{i+1}] {r['table_name']}{gloss_marker} (score: {r['similarity']:.3f}, gloss: {gloss_score:.3f}, kw: {kw_score:.3f}, vec: {vec_score:.3f})")
            if matched_kw:
                safe_print(f"        Matched keywords: {matched_kw}")

        # ========================================================================
        # FK 참조 테이블 자동 포함 (Auto-include referenced tables for FK joins)
        # ========================================================================
        # 검색된 테이블에서 FK로 참조하는 다른 테이블의 스키마도 가져옴
        # 이를 통해 LLM이 JOIN 시 정확한 컬럼명을 사용할 수 있음
        primary_table_names = [r["table_name"] for r in results]
        safe_print(f"\n  [FK LOOKUP] Primary tables: {primary_table_names}")

        referenced_table_names = await get_referenced_tables_async(primary_table_names)
        safe_print(f"[FK-DEBUG] Referenced tables from FK lookup: {referenced_table_names}")

        # 이미 검색된 테이블은 제외
        new_referenced_tables = [
            t for t in referenced_table_names
            if t not in primary_table_names
        ]
        safe_print(f"[FK-DEBUG] New referenced tables (excluding primary): {new_referenced_tables}")

        if new_referenced_tables:
            # VectorStore에서 참조 테이블 스키마 가져오기
            # target_id에서 target_name 조회 (없으면 default target 사용)
            from app.services.target_database_service import get_target_database_service
            target_service = get_target_database_service()
            if target_id:
                target = await target_service.get_target(target_id)
            else:
                target = await target_service.get_default_target()
            target_name = target.name if target else None
            vector_service = VectorStoreService(target_name=target_name)
            referenced_results = await vector_service.get_tables_by_names(new_referenced_tables)

            # 참조 테이블임을 표시하고 결과에 추가
            for ref_result in referenced_results:
                ref_result["metadata"]["is_fk_referenced"] = True
                results.append(ref_result)

            safe_print(f"[STEP] [FK-REF] Added {len(referenced_results)} referenced tables: {new_referenced_tables}")

        # NOTE: Glossary 관련 테이블은 이제 tri-hybrid search에서 자동으로 처리됨
        # glossary_tables 파라미터를 통해 hybrid_search에 전달되어 점수 계산에 반영

        # 검색 결과를 LLM 프롬프트용 문자열로 포맷팅
        schema_context = format_schema_context(results)

        # ========================================================================
        # Golden Examples 조회 (Few-shot Learning with Semantic Similarity)
        # ========================================================================
        # 사용자 질문과 의미적으로 유사한 Golden Examples만 선택
        # corrected_sql이 있으면 그것을 사용하여 더 정확한 SQL 생성
        similar_queries = []
        try:
            feedback_service = get_feedback_service()
            # 의미적 유사도 검색으로 관련 있는 예시만 선택
            similar_queries = await feedback_service.get_similar_golden_examples(
                user_query=user_query,
                limit=3,  # 최대 3개의 유사한 예시 사용
                min_similarity=0.5,  # 최소 50% 유사도 필요 (낮으면 노이즈)
            )
        except Exception as e:
            # Golden examples 조회 실패해도 계속 진행
            import logging
            logging.getLogger(__name__).warning(f"Failed to get similar golden examples: {e}")

        # 진행 상태를 "완료"로 업데이트
        update_node_progress(state, NodeType.SCHEMA_SEARCH, ExecutionStatus.COMPLETED,
                             f"Found {len(results)} relevant tables")

        # 단계별 로그 종료 (Few-shot 정보 포함)
        if step_logger:
            table_names = [r.get("table_name", "unknown") for r in results]

            # 참조 테이블과 주요 테이블 구분
            primary_tables = [
                r.get("table_name", "unknown") for r in results
                if not r.get("metadata", {}).get("is_fk_referenced")
                and not r.get("metadata", {}).get("is_glossary_referenced")
            ]
            fk_referenced_tables = [
                r.get("table_name", "unknown") for r in results
                if r.get("metadata", {}).get("is_fk_referenced")
            ]
            glossary_referenced_tables = [
                r.get("table_name", "unknown") for r in results
                if r.get("metadata", {}).get("is_glossary_referenced")
            ]

            # Few-shot 예시 정보 구성
            few_shot_info = []
            for sq in similar_queries:
                reason = sq.get("correction_reason")
                few_shot_info.append({
                    "question": sq["user_query"][:60] + "..." if len(sq["user_query"]) > 60 else sq["user_query"],
                    "similarity": f"{sq.get('similarity', 0):.1%}",
                    "is_corrected": sq.get("is_corrected", False),
                    "correction_reason": reason[:40] + "..." if reason and len(reason) > 40 else reason,
                })

            step_logger.end_step(
                status=StepStatus.SUCCESS,
                output_data={
                    "tables_found": len(results),
                    "table_names": table_names,
                    "primary_tables": primary_tables,
                    "fk_referenced_tables": fk_referenced_tables,
                    "glossary_referenced_tables": glossary_referenced_tables,
                    "few_shot_count": len(similar_queries),
                },
                details={
                    "search_query": search_query,  # enhanced_query 포함된 실제 검색 쿼리
                    "original_query": user_query,
                    "enhanced_query": enhanced_search_query if enhanced_search_query else None,
                    "glossary_related_tables": glossary_related_tables if glossary_related_tables else None,
                    "top_k": 5,
                    "tables": table_names,
                    "primary_tables": primary_tables,
                    "fk_referenced_tables": fk_referenced_tables,
                    "glossary_referenced_tables": glossary_referenced_tables,
                    "few_shot_examples": few_shot_info,
                }
            )

            # Few-shot 예시 로그 출력
            if similar_queries:
                safe_print(f"[STEP] [FEW-SHOT] Found {len(similar_queries)} similar golden examples:")
                for i, info in enumerate(few_shot_info):
                    corrected_mark = "[CORRECTED]" if info["is_corrected"] else "[AUTO]"
                    reason_text = f" | {info['correction_reason']}" if info.get("correction_reason") else ""
                    safe_print(f"[STEP]   [{i+1}] {info['similarity']} {corrected_mark} {info['question']}{reason_text}")
            else:
                safe_print("[STEP] [FEW-SHOT] No similar golden examples found")

        return {
            "relevant_tables": results,
            "schema_context": schema_context,
            "similar_queries": similar_queries,  # Semantically similar golden examples
            "current_node": NodeType.QUERY_GENERATE,
        }

    except Exception as e:
        # 에러 발생 시 진행 상태를 "실패"로 업데이트
        update_node_progress(state, NodeType.SCHEMA_SEARCH, ExecutionStatus.FAILED, str(e))

        # 단계별 로그 에러
        if step_logger:
            step_logger.end_step(
                status=StepStatus.ERROR,
                error=str(e)
            )

        return {
            "error": f"Schema search failed: {str(e)}",
            "current_node": NodeType.ERROR_HANDLER,
        }


# ============================================================================
# 노드 2: 질문 정제 (Query Rewrite)
# ============================================================================


async def query_rewrite_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    대화 맥락을 반영하여 사용자 질문을 정제하고 Intent를 추출합니다.

    이 노드는:
    1. 이전 대화 컨텍스트가 있을 때 모호한 질문을 명확하게 정제
    2. 사용자의 수정 의도(Intent)를 추출하여 Intent Stack에 누적

    예시:
    - 원본: "속성도 추가해줘"
    - 정제: "이전 SQL에 프로젝트 속성 컬럼을 추가해주세요"
    - Intent: ADD_COLUMN (프로젝트 속성 추가)
    """
    update_node_progress(state, NodeType.QUERY_REWRITE, ExecutionStatus.RUNNING,
                         "Analyzing context and extracting intents...")

    step_logger = get_step_logger(state)
    user_query = state["user_query"]
    conversation_context = state.get("conversation_context", "")
    last_query_context = state.get("last_query_context", {})

    # Intent Stack 로드
    intent_stack_data = state.get("intent_stack", {})
    intent_stack = IntentStack.from_dict(intent_stack_data) if intent_stack_data else IntentStack()
    intent_stack.current_turn += 1

    # 이전 쿼리 성공/실패 상태
    prev_success = last_query_context.get('success', True) if last_query_context else True

    # 단계별 로그 시작
    if step_logger:
        step_logger.start_step(
            StepType.REWRITE_QUERY,
            input_data={
                "user_query": user_query,
                "has_conversation_context": bool(conversation_context),
                "has_last_query": bool(last_query_context),
                "last_query_success": prev_success if last_query_context else None,
            }
        )

    try:
        # 이전 대화가 없으면 정제 없이 원본 질문 사용 + 새 Intent Stack 시작
        if not conversation_context and not last_query_context:
            safe_print(f"[STEP] [REWRITE] No previous context, starting new query context")

            # 새 질문으로 Intent Stack 초기화
            intent_stack.clear()
            intent_stack.base_query = user_query

            if step_logger:
                step_logger.end_step(
                    status=StepStatus.SUCCESS,
                    output_data={
                        "is_followup": False,
                        "rewritten_query": user_query,
                        "reason": "No previous conversation context",
                        "intent_stack_cleared": True,
                    }
                )

            update_node_progress(state, NodeType.QUERY_REWRITE, ExecutionStatus.COMPLETED,
                                 "No context needed")

            # Phase 2: 새 대화 시작 시 상태 머신 초기화 및 전이
            new_state_machine = ConversationStateMachine()
            # 첫 질문 시에도 상태 전이 수행 (INITIAL → DATA_EXPLORATION)
            new_state_machine.transition(
                intent_type=None,
                is_new_query_llm=False,
                semantic_similarity=1.0,
            )

            return {
                "rewritten_query": user_query,
                "is_followup_query": False,
                "rewrite_reasoning": "새로운 대화 시작 - 정제 불필요",
                "intent_stack": intent_stack.to_dict(),
                "extracted_intents": [],
                "is_new_query_context": True,
                "current_node": NodeType.QUERY_GENERATE,
                # Phase 2: 첫 질문 후 DATA_EXPLORATION 상태
                "query_similarity": 1.0,
                "conversation_state": new_state_machine.to_dict(),
            }

        # LLM을 사용하여 질문 정제
        settings = get_settings()
        model_name = state.get("llm_model") or settings.llm_model

        llm = ChatOpenAI(
            model=model_name,
            api_key=settings.openai_api_key,
            temperature=0.0,  # 정확한 분석을 위해 낮은 temperature
        )

        # 이전 SQL 정보 구성
        prev_sql = last_query_context.get('sql', '') if last_query_context else ''
        prev_query = last_query_context.get('user_query', '') if last_query_context else ''
        prev_result = last_query_context.get('result_summary', '') if last_query_context else ''
        prev_success = last_query_context.get('success', True) if last_query_context else True

        # 마지막 성공한 쿼리 정보
        last_successful_query_context = state.get("last_successful_query_context", {})
        last_success_sql = last_successful_query_context.get('sql', '') if last_successful_query_context else ''
        last_success_query = last_successful_query_context.get('user_query', '') if last_successful_query_context else ''
        last_success_result = last_successful_query_context.get('result_summary', '') if last_successful_query_context else ''

        # 직전 쿼리 상태 섹션 구성
        if prev_sql:
            if prev_success:
                prev_status_section = f"""### 직전 쿼리 (✅ 성공):
- 이전 질문: {prev_query}
- 이전 SQL:
```sql
{prev_sql}
```
- 이전 결과: {prev_result}
- 상태: **성공** - 이 SQL을 기반으로 수정 가능"""
            else:
                prev_status_section = f"""### 직전 쿼리 (❌ 실패):
- 이전 질문: {prev_query}
- 이전 SQL (실패한 쿼리):
```sql
{prev_sql}
```
- 이전 결과: {prev_result}
- 상태: **실패** - ⚠️ 이 SQL은 오류가 있어서 실패했습니다! 참조하지 마세요!"""

                # 마지막 성공 쿼리가 있으면 추가
                if last_success_sql:
                    prev_status_section += f"""

### 마지막 성공한 쿼리 (✅ 참조용):
- 질문: {last_success_query}
- SQL:
```sql
{last_success_sql}
```
- 결과: {last_success_result}
- 상태: **성공** - 후속 질문이면 이 SQL을 기반으로 수정하세요!"""
        else:
            prev_status_section = "### 직전 쿼리: 없음 (새 대화)"

        # 기존 Intent Stack의 컨텍스트 문자열
        existing_intents_str = ""
        if not intent_stack.is_empty():
            existing_intents_str = f"""
### 현재 누적된 수정 의도 (Intent Stack):
{intent_stack.to_context_string()}
"""

        rewrite_prompt = f"""당신은 대화 맥락을 분석하여 사용자 질문을 정제하고 수정 의도(Intent)를 추출하는 전문가입니다.

### 이전 대화 기록:
{conversation_context}

{prev_status_section}
{existing_intents_str}

### 현재 사용자 질문:
"{user_query}"

### 분석 지침:

1. **새 질문 vs 후속 질문 판단**:
   - 새 질문: 이전 맥락과 무관한 완전히 새로운 질문 (예: "직원 목록 보여줘")
   - 후속 질문: 이전 SQL 결과를 수정/보완하는 질문 (예: "속성도 추가해줘", "한줄로 보여줘")

2. **후속 질문인 경우 Intent 추출**:
   수정 요청을 다음 Intent 타입으로 분류하세요:
   - **add_column**: 컬럼 추가 ("속성도 보여줘", "부서도 추가해")
   - **remove_column**: 컬럼 제거 ("부서는 빼줘")
   - **change_aggregation**: GROUP BY 변경 ("프로젝트별로 한 행으로", "월별로 묶어줘")
   - **add_filter**: WHERE 조건 추가 ("서울만", "2024년만")
   - **remove_filter**: 조건 제거 ("전체 다", "필터 없이")
   - **change_format**: 포맷 변경 ("천단위 구분점", "소수점 두자리")
   - **change_sort**: 정렬 변경 ("매출 순으로", "내림차순")
   - **change_limit**: LIMIT 변경 ("상위 10개만")

3. **[중요] 기존 Intent Stack 유지**:
   - 새로운 Intent를 추출할 때, 기존 누적된 의도들은 그대로 유지됩니다
   - 예: 이전에 "속성 추가" Intent가 있고 "한줄로" 요청하면, 둘 다 적용해야 함

4. **직전 쿼리가 실패한 경우**:
   - 실패한 쿼리(❌)를 기반으로 수정하면 안 됨
   - 마지막 성공한 쿼리(✅)를 기반으로 정제

### 출력 형식 (JSON):
```json
{{
  "is_new_query": true/false,
  "is_followup": true/false,
  "reasoning": "판단 근거 1-2문장",
  "extracted_intents": [
    {{
      "intent_type": "add_column",
      "description": "프로젝트 속성(타입, 부서) 추가",
      "parameters": {{"columns": ["project_type", "department"]}},
      "confidence": 0.95
    }}
  ],
  "rewritten_query": "정제된 질문 (이전 의도들도 포함)"
}}
```

### 예시:

**예시 1 - 컬럼 추가:**
- 이전 SQL: SELECT project_name, SUM(revenue) FROM projects GROUP BY project_name
- 현재 질문: "프로젝트 타입도 추가해줘"
```json
{{
  "is_new_query": false,
  "is_followup": true,
  "reasoning": "이전 결과에 컬럼 추가 요청",
  "extracted_intents": [
    {{"intent_type": "add_column", "description": "프로젝트 타입 컬럼 추가", "parameters": {{"columns": ["project_type"]}}, "confidence": 0.95}}
  ],
  "rewritten_query": "이전 SQL에서 project_type 컬럼을 추가해주세요."
}}
```

**예시 2 - 집계 변경 (기존 Intent 유지):**
- 기존 Intent Stack: [add_column: project_type, department]
- 현재 질문: "프로젝트별로 한 행으로 보여줘"
```json
{{
  "is_new_query": false,
  "is_followup": true,
  "reasoning": "집계 방식 변경. 기존에 추가된 project_type, department 컬럼은 유지",
  "extracted_intents": [
    {{"intent_type": "change_aggregation", "description": "프로젝트별 단일 행으로 집계", "parameters": {{"group_by": "project", "remove_monthly": true}}, "confidence": 0.9}}
  ],
  "rewritten_query": "프로젝트별 한 행으로 집계하되, 기존에 추가된 project_type, department 컬럼도 반드시 포함해주세요."
}}
```

**예시 3 - 완전히 새로운 질문:**
- 이전: "25년 프로젝트 매출"
- 현재: "직원 목록 보여줘"
```json
{{
  "is_new_query": true,
  "is_followup": false,
  "reasoning": "이전 맥락(프로젝트 매출)과 무관한 새로운 질문(직원 목록)",
  "extracted_intents": [],
  "rewritten_query": "직원 목록 보여줘"
}}
```

지금 분석하고 JSON으로 응답하세요."""

        response = await llm.ainvoke([HumanMessage(content=rewrite_prompt)])
        response_text = response.content.strip()

        # JSON 파싱
        import json
        import re

        # JSON 블록 추출
        json_match = re.search(r'```json\s*(.*?)\s*```', response_text, re.DOTALL)
        if json_match:
            json_str = json_match.group(1)
        else:
            # JSON 블록이 없으면 전체 응답 시도
            json_str = response_text

        try:
            result = json.loads(json_str)
            is_new_query = result.get("is_new_query", False)
            is_followup = result.get("is_followup", not is_new_query)
            reasoning = result.get("reasoning", "")
            extracted_intents_raw = result.get("extracted_intents", [])
            rewritten = result.get("rewritten_query", user_query)
        except json.JSONDecodeError:
            # 파싱 실패 시 원본 사용
            safe_print(f"[STEP] [REWRITE] JSON parse failed, using original query")
            is_new_query = False
            is_followup = False
            reasoning = "JSON 파싱 실패 - 원본 사용"
            extracted_intents_raw = []
            rewritten = user_query

        # 키워드 기반 초기화 체크
        if should_reset_by_keywords(user_query):
            is_new_query = True
            safe_print(f"[STEP] [REWRITE] Reset keyword detected, treating as new query")

        # ========================================
        # Phase 2: 의미론적 유사도 + 상태 머신 통합 판단
        # ========================================
        query_similarity = 1.0
        conversation_state_data = state.get("conversation_state", {})
        state_machine = ConversationStateMachine.from_dict(conversation_state_data)

        # 의미론적 유사도 계산 (이전 base_query가 있는 경우)
        if intent_stack.base_query and not is_new_query:
            query_similarity = await compute_query_similarity(user_query, intent_stack.base_query)
            safe_print(f"[STEP] [REWRITE] Semantic similarity: {query_similarity:.3f}")

            # 유사도 기반 NEW_QUERY 판단
            settings = get_settings()
            if query_similarity < settings.similarity_threshold_hard:
                is_new_query = True
                safe_print(f"[STEP] [REWRITE] Very low similarity ({query_similarity:.2f} < {settings.similarity_threshold_hard}) → NEW_QUERY")
            elif query_similarity < settings.similarity_threshold and is_new_query:
                # LLM도 새 질문으로 판단하고 유사도도 낮으면 확정
                safe_print(f"[STEP] [REWRITE] Low similarity + LLM judgment → confirmed NEW_QUERY")

        # 상태 머신 전이 (상세 로깅 포함)
        primary_intent = extracted_intents_raw[0].get("intent_type") if extracted_intents_raw else None
        safe_print(f"[STATE] Before transition: {state_machine.current_state.value}")
        safe_print(f"[STATE] Input - intent: {primary_intent}, is_new_query_llm: {is_new_query}, similarity: {query_similarity:.3f}")

        transition = state_machine.transition(
            intent_type=primary_intent,
            is_new_query_llm=is_new_query,
            semantic_similarity=query_similarity,
            similarity_threshold=settings.similarity_threshold if 'settings' in dir() else 0.5,
            similarity_threshold_hard=settings.similarity_threshold_hard if 'settings' in dir() else 0.3,
        )

        # 상태 전이 결과 로깅
        safe_print(f"[STATE] After transition: {state_machine.current_state.value}")
        safe_print(f"[STATE] Transition: {transition.from_state.value} -> {transition.to_state.value}")
        safe_print(f"[STATE] Should clear stack: {transition.should_clear_stack}")
        safe_print(f"[STATE] Reason: {transition.reason}")

        # 상태 머신 판단에 따라 is_new_query 업데이트
        if transition.should_clear_stack and not is_new_query:
            is_new_query = True
            safe_print(f"[STATE] State machine override: {transition.reason} -> NEW_QUERY")

        safe_print(f"[STEP] [REWRITE] Conversation state: {state_machine.current_state.value} ({transition.reason})")

        # Intent 파싱 및 스택 관리
        extracted_intents = []
        for intent_data in extracted_intents_raw:
            try:
                intent_type_str = intent_data.get("intent_type", "")
                intent = ModificationIntent(
                    intent_type=IntentType(intent_type_str),
                    description=intent_data.get("description", ""),
                    parameters=intent_data.get("parameters", {}),
                    confidence=intent_data.get("confidence", 0.9),
                    turn_number=intent_stack.current_turn,
                )
                extracted_intents.append(intent)
            except (KeyError, ValueError) as e:
                safe_print(f"[STEP] [REWRITE] Skipping invalid intent: {e}")

        # Intent Stack 업데이트
        if is_new_query:
            # 새 질문: 스택 초기화
            safe_print(f"[STEP] [REWRITE] NEW QUERY - clearing intent stack")
            intent_stack.clear()
            intent_stack.base_query = user_query
        else:
            # 후속 질문: 새 Intent 추가
            for intent in extracted_intents:
                intent_stack.push(intent)
                safe_print(f"[STEP] [REWRITE] Added intent: {intent.intent_type.value} - {intent.description}")

        # base_sql 설정 (첫 성공 SQL 기준)
        if not intent_stack.base_sql and last_query_context.get('success') and prev_sql:
            intent_stack.base_sql = prev_sql

        safe_print(f"[STEP] [REWRITE] Is new query: {is_new_query}")
        safe_print(f"[STEP] [REWRITE] Is followup: {is_followup}")
        safe_print(f"[STEP] [REWRITE] Reasoning: {reasoning}")
        safe_print(f"[STEP] [REWRITE] Extracted intents: {len(extracted_intents)}")
        safe_print(f"[STEP] [REWRITE] Total stack intents: {len(intent_stack.intents)}")
        if is_followup:
            safe_print(f"[STEP] [REWRITE] Original: {user_query}")
            safe_print(f"[STEP] [REWRITE] Rewritten: {rewritten[:200]}...")

        if step_logger:
            step_logger.end_step(
                status=StepStatus.SUCCESS,
                output_data={
                    "is_new_query": is_new_query,
                    "is_followup": is_followup,
                    "reasoning": reasoning,
                    "original_query": user_query,
                    "rewritten_query": rewritten[:500],
                    "extracted_intents_count": len(extracted_intents),
                    "total_stack_intents": len(intent_stack.intents),
                },
                details={
                    "model": model_name,
                    "had_previous_context": bool(conversation_context),
                    "had_previous_sql": bool(prev_sql),
                    "intent_stack_summary": intent_stack.to_summary(),
                }
            )

        update_node_progress(state, NodeType.QUERY_REWRITE, ExecutionStatus.COMPLETED,
                             f"Extracted {len(extracted_intents)} intents" if is_followup else "New query")

        return {
            "rewritten_query": rewritten,
            "is_followup_query": is_followup,
            "rewrite_reasoning": reasoning,
            "intent_stack": intent_stack.to_dict(),
            "extracted_intents": [i.to_dict() for i in extracted_intents],
            "is_new_query_context": is_new_query,
            "current_node": NodeType.QUERY_GENERATE,
            # Phase 2: 유사도 및 대화 상태
            "query_similarity": query_similarity,
            "conversation_state": state_machine.to_dict(),
            # 후속 질문 시 스키마 재사용 가능 플래그
            "reuse_schema": not is_new_query,
        }

    except Exception as e:
        safe_print(f"[STEP] [REWRITE] Error: {str(e)}, using original query")

        if step_logger:
            step_logger.end_step(
                status=StepStatus.ERROR,
                error=str(e),
                output_data={
                    "fallback": True,
                    "rewritten_query": user_query,
                }
            )

        update_node_progress(state, NodeType.QUERY_REWRITE, ExecutionStatus.COMPLETED,
                             "Fallback to original")

        # 에러 발생 시에도 원본 질문으로 계속 진행, Intent Stack 유지
        # Phase 2: 에러 시 기존 상태 유지
        error_conversation_state = state.get("conversation_state", {})
        error_query_similarity = state.get("query_similarity", 1.0)

        return {
            "rewritten_query": user_query,
            "is_followup_query": False,
            "rewrite_reasoning": f"정제 실패 (원본 사용): {str(e)}",
            "intent_stack": intent_stack.to_dict(),
            "extracted_intents": [],
            "is_new_query_context": False,
            "current_node": NodeType.QUERY_GENERATE,
            # Phase 2: 에러 시에도 기존 상태 유지
            "query_similarity": error_query_similarity,
            "conversation_state": error_conversation_state,
        }


# ============================================================================
# 노드 3: SQL 쿼리 생성 (Query Generate)
# ============================================================================


async def query_generate_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    LLM을 사용하여 사용자 질문에 맞는 SQL 쿼리를 생성합니다.
    """
    update_node_progress(state, NodeType.QUERY_GENERATE, ExecutionStatus.RUNNING,
                         "Generating SQL...")

    step_logger = get_step_logger(state)

    # 단계별 로그 시작
    if step_logger:
        # Similar queries 포맷팅
        similar_queries_preview = state.get("similar_queries", [])
        similar_queries_formatted = []
        for sq in similar_queries_preview[:5]:  # 최대 5개
            similar_queries_formatted.append({
                "user_query": sq.get("user_query", "")[:200],
                "sql": sq.get("generated_sql", "")[:500],
                "similarity": sq.get("similarity", 0),
                "is_corrected": sq.get("is_corrected", False),
            })

        step_logger.start_step(
            StepType.GENERATE_SQL,
            input_data={
                "user_query": state["user_query"],
                "schema_context_length": len(state.get("schema_context", "")),
                "similar_queries_count": len(state.get("similar_queries", [])),
                # 디버깅용 전체 데이터 (팝업에서 볼 수 있도록)
                "full_schema_context": state.get("schema_context", ""),
                "full_similar_queries": similar_queries_formatted,
            }
        )

    # 설정에서 LLM 모델 정보 가져오기
    settings = get_settings()

    # state에서 모델 선택 확인 (없으면 settings 기본값 사용)
    model_name = state.get("llm_model") or settings.llm_model

    # 프롬프트 서비스에서 동적 프롬프트 로드 (target_id로 target-specific prompt 사용)
    target_id = state.get("target_id")
    prompt_service = get_prompt_service(target_id=target_id)
    prompt_data = await prompt_service.get_prompt("query_generation")
    temperature = prompt_data.temperature if prompt_data else 0.0

    # 디버그 로그: 프롬프트 로딩 확인
    if prompt_data:
        safe_print(f"[DEBUG] Loaded prompt 'query_generation': id={prompt_data.id}, target_id={prompt_data.target_id}, version={prompt_data.current_version}, temp={prompt_data.temperature}")
    else:
        safe_print("[DEBUG] No prompt_data loaded, using fallback")
    safe_print(f"[DEBUG] Using LLM model: {model_name}")

    llm = ChatOpenAI(
        model=model_name,
        api_key=settings.openai_api_key,
        temperature=temperature,
    )

    # 정제된 질문이 있으면 사용, 없으면 원본 사용
    original_query = state["user_query"]
    rewritten_query = state.get("rewritten_query", "")
    is_followup = state.get("is_followup_query", False)

    # SQL 생성에는 정제된 질문 사용 (있는 경우)
    user_query = rewritten_query if rewritten_query else original_query

    if is_followup and rewritten_query:
        safe_print(f"[DEBUG] Using rewritten query for SQL generation")
        safe_print(f"[DEBUG] Original: {original_query}")
        safe_print(f"[DEBUG] Rewritten: {rewritten_query[:200]}...")

    schema_context = state.get("schema_context", "")
    similar_queries = state.get("similar_queries", [])
    conversation_context = state.get("conversation_context", "")
    last_query_context = state.get("last_query_context", {})
    last_successful_query_context = state.get("last_successful_query_context", {})

    # ========================================================================
    # 도메인 지식 컨텍스트 구성 (Domain Knowledge Context)
    # ========================================================================
    # 사용자 쿼리에서 관련 도메인 용어를 검색하고, 사용되는 테이블의
    # 컬럼 값 코드를 가져와 SQL 생성 프롬프트에 주입합니다.
    #
    # ReAct 에이전트 연동:
    # - domain_context_override가 제공된 경우, 해당 컨텍스트를 우선 사용합니다.
    # - ReAct의 search_glossary 도구가 이미 도메인 컨텍스트를 구축했기 때문입니다.
    domain_knowledge_context = ""
    domain_context_override = state.get("domain_context_override")

    # ReAct에서 domain_context_override를 제공한 경우
    if domain_context_override:
        domain_knowledge_context = f"""
### ⚠️ [CRITICAL] 도메인 지식 - 반드시 우선 참조 (ReAct Agent 제공)
아래 도메인 용어와 컬럼 매핑은 Few-Shot 예제보다 우선합니다.
매칭된 용어의 관련 컬럼을 반드시 SQL에 사용하세요.

{domain_context_override}
"""
        safe_print("\n" + "=" * 60)
        safe_print("[DOMAIN KNOWLEDGE] Using domain_context_override from ReAct agent")
        safe_print("=" * 60)
        safe_print(f"  Context length: {len(domain_context_override)} chars")
        safe_print(f"  Preview: {domain_context_override[:300]}...")
        safe_print("=" * 60 + "\n")
    else:
        # 기존 로직: 도메인 서비스에서 컨텍스트 빌드
        try:
            # 스키마 컨텍스트에서 사용되는 테이블명 추출
            schema_tables = []
            if schema_context:
                import re
                # 테이블명 패턴 매칭 (format_schema_context에서 사용하는 형식)
                # 형식: **Table: table_name** (relevance: 0.xx) 또는 **Table: table_name** (FK 참조)
                table_matches = re.findall(r'\*\*Table: (\w+)\*\*', schema_context)
                if table_matches:
                    schema_tables = list(set(table_matches))  # 중복 제거

            # glossary_pre_search_node에서 이미 검색한 glossary 결과 가져오기
            # (중복 검색 방지)
            from app.models.domain_knowledge import DomainGlossaryResponse
            pre_matched_glossary = None
            state_glossary_matches = state.get("glossary_matches", [])
            if state_glossary_matches:
                # dict를 DomainGlossaryResponse 객체로 변환
                pre_matched_glossary = [
                    DomainGlossaryResponse(**g) if isinstance(g, dict) else g
                    for g in state_glossary_matches
                ]
                safe_print(f"[DOMAIN KNOWLEDGE] Using {len(pre_matched_glossary)} pre-matched glossary entries")

            # 도메인 지식 서비스 호출 (pre_matched_glossary로 중복 검색 방지)
            domain_service = get_domain_knowledge_service(target_id=target_id)
            domain_context_result = await domain_service.build_domain_context(
                query=user_query,
                schema_tables=schema_tables,
                include_glossary=True,
                include_column_codes=True,
                glossary_limit=5,
                pre_matched_glossary=pre_matched_glossary,  # 이미 검색된 glossary 재사용
            )

            if domain_context_result.context:
                # CRITICAL 마킹: Few-Shot 예제보다 도메인 지식 우선 적용 지시
                domain_knowledge_context = f"""
### ⚠️ [CRITICAL] 도메인 지식 - 반드시 우선 참조
아래 도메인 용어와 컬럼 매핑은 Few-Shot 예제보다 우선합니다.
매칭된 용어의 관련 컬럼을 반드시 SQL에 사용하세요.

{domain_context_result.context}
"""
                safe_print("\n" + "=" * 60)
                safe_print("[DOMAIN KNOWLEDGE] Context added to prompt with CRITICAL marker")
                safe_print("=" * 60)
                safe_print(f"  Schema tables extracted: {schema_tables}")
                if domain_context_result.matched_glossary:
                    safe_print(f"  Matched glossary terms: {[g.term for g in domain_context_result.matched_glossary]}")
                if domain_context_result.matched_column_codes:
                    safe_print(f"  Matched column codes: {len(domain_context_result.matched_column_codes)} codes for columns:")
                    # Group by table.column
                    code_cols = set(f"{c.table_name}.{c.column_name}" for c in domain_context_result.matched_column_codes)
                    for col in code_cols:
                        safe_print(f"    - {col}")
                safe_print("=" * 60 + "\n")

        except Exception as e:
            safe_print(f"[WARNING] Failed to build domain knowledge context: {e}")

    # 대화 컨텍스트 디버그 로그
    if conversation_context:
        safe_print("\n" + "=" * 60)
        safe_print("[CONVERSATION CONTEXT] Previous conversation detected")
        safe_print("=" * 60)
        if last_query_context:
            success_status = "[OK]" if last_query_context.get('success') else "[FAILED]"
            safe_print(f"  Last query: {last_query_context.get('user_query', 'N/A')[:50]}... {success_status}")
            safe_print(f"  Last SQL: {last_query_context.get('sql', 'N/A')[:80]}...")
        if last_successful_query_context and last_successful_query_context != last_query_context:
            safe_print(f"  Last success query: {last_successful_query_context.get('user_query', 'N/A')[:50]}...")
            safe_print(f"  Last success SQL: {last_successful_query_context.get('sql', 'N/A')[:80]}...")
        safe_print(f"  Current query: {user_query}")
        safe_print("=" * 60 + "\n")

    # ========================================================================
    # 실행 에러 정보 (SQL 수정을 위한 에러 컨텍스트)
    # ========================================================================
    execution_error = state.get("execution_error")
    failed_sql = state.get("failed_sql")
    llm_error_analysis = state.get("llm_error_analysis", "")  # LLM 에러 분석 결과
    error_correction_section = ""

    if execution_error and failed_sql:
        safe_print("\n" + "=" * 60)
        safe_print("[SQL CORRECTION] Building error context for retry")
        safe_print("=" * 60)
        safe_print(f"  Failed SQL: {failed_sql[:200]}...")
        safe_print(f"  Error: {str(execution_error)[:300]}")
        if llm_error_analysis:
            safe_print(f"  LLM Error Analysis: {llm_error_analysis[:300]}...")
        safe_print("-" * 60)
        safe_print("  [DEBUG] This error context will be included in the LLM prompt")
        safe_print("  [DEBUG] Check step log 'full_error_correction_section' for complete content")
        safe_print("=" * 60 + "\n")

        # LLM 분석 결과가 있으면 포함
        llm_analysis_section = ""
        if llm_error_analysis:
            llm_analysis_section = f"""
**🔍 AI 에러 분석 결과:**
{llm_error_analysis}

"""

        error_correction_section = f"""
### [CRITICAL] 이전 SQL 실행 오류 - 수정 필요 (Previous SQL Error - Correction Required):

**실패한 SQL:**
```sql
{failed_sql}
```

**오류 메시지:**
```
{execution_error}
```
{llm_analysis_section}
**수정 지침 (Correction Instructions):**
1. 위 오류 메시지를 분석하여 원인을 파악하세요
2. 일반적인 오류 원인:
   - ⛔ **존재하지 않는 테이블/컬럼 이름** -> 반드시 스키마에서 정확한 이름 확인 후 사용!
   - 잘못된 SQL 문법 -> PostgreSQL 문법 확인
   - 타입 불일치 -> CAST 또는 올바른 연산자 사용
   - NULL 처리 오류 -> COALESCE 또는 IS NULL 확인
   - 그룹화 오류 -> GROUP BY에 모든 비집계 컬럼 포함
3. **[중요] 컬럼 오류 시**: 스키마 컨텍스트에서 해당 테이블의 실제 컬럼 목록을 확인하고, 가장 유사한 컬럼을 찾아 사용하세요
4. 수정된 SQL만 출력하세요 (기존 SQL의 의도는 유지)

"""

    # ========================================================================
    # Few-shot 예시 구성 (Golden Examples + Static Examples)
    # ========================================================================
    # 1. 먼저 의미적으로 유사한 Golden Examples 사용
    # 2. Golden Examples가 없거나 부족하면 Static Examples로 보충
    # 3. 유사도가 높은 예시(>0.7)는 HIGH PRIORITY로 표시하여 우선 참조하도록 함
    # corrected_sql이 있으면 그것을 사용하여 더 정확한 SQL 생성

    few_shot_examples = ""
    static_examples_used = []
    high_priority_example = None  # 유사도가 가장 높은 예시

    if similar_queries:
        # 유사도 순으로 정렬 (이미 정렬되어 있지만 확실히 하기 위해)
        sorted_queries = sorted(similar_queries, key=lambda x: x.get('similarity', 0), reverse=True)

        # 가장 유사도가 높은 예시 확인
        top_similarity = sorted_queries[0].get('similarity', 0) if sorted_queries else 0

        safe_print("\n" + "=" * 60)
        safe_print("[FEW-SHOT] EXAMPLES PROVIDED TO LLM")
        safe_print("=" * 60)
        safe_print(f"User Query: {user_query}")
        safe_print(f"Top Similarity: {top_similarity:.1%}")
        safe_print("-" * 60)

        # 가장 유사한 예시의 정보
        top_example = sorted_queries[0]
        is_user_corrected = top_example.get('is_corrected', False)

        # HIGH PRIORITY 모드: 유사도가 높고 사용자가 수정한 경우에만 적용
        # 자동 생성된 SQL은 신뢰도가 낮으므로 강하게 참조하지 않음
        use_high_priority = (
            (top_similarity >= 0.9 and is_user_corrected) or  # 90%+ 유사도 + 사용자 수정
            (top_similarity >= 0.7 and is_user_corrected)     # 70%+ 유사도 + 사용자 수정
        )

        if use_high_priority:
            high_priority_example = top_example
            few_shot_examples = f"""
### ⚠️ [HIGH PRIORITY] 사용자가 수정한 유사 질문이 발견되었습니다! (유사도: {top_similarity:.1%})

**[CRITICAL INSTRUCTION]** 아래 예시는 현재 질문과 매우 유사하며, **사용자가 직접 수정한 정답**입니다.
이 예시의 SQL 패턴을 **반드시 우선 참조**하여 SQL을 생성하세요.

**참조 질문:** {high_priority_example['user_query']}
**참조 SQL:**
```sql
{high_priority_example['generated_sql']}
```
"""
            if high_priority_example.get('correction_reason'):
                few_shot_examples += f"**수정 이유:** {high_priority_example['correction_reason']}\n"

            few_shot_examples += """
**[적용 가이드]**
1. 위 SQL의 테이블 구조와 JOIN 패턴을 그대로 따르세요
2. WHERE 조건과 필터링 방식을 참조하세요
3. 컬럼 선택과 별칭(alias) 패턴을 따르세요
4. 집계 함수와 GROUP BY 패턴을 참조하세요
5. 현재 질문에 맞게 조건만 수정하세요

"""
            safe_print(f"\n[HIGH PRIORITY - USER CORRECTED] Found highly similar corrected example")
            safe_print(f"  Similarity: {top_similarity:.1%}")
            safe_print(f"  Question: {high_priority_example['user_query'][:80]}...")
            safe_print(f"  Source: [USER CORRECTED]")

            # 나머지 예시도 추가 (보조 참조)
            remaining_examples = sorted_queries[1:3]
            if remaining_examples:
                few_shot_examples += "\n### Additional Similar Queries (보조 참조):\n"
                for sq in remaining_examples:
                    few_shot_examples += f"Question: {sq['user_query']}\n"
                    few_shot_examples += f"SQL: {sq['generated_sql']}\n\n"

        elif top_similarity >= 0.7:
            # 유사도는 높지만 자동 생성된 경우 - 참고만 하도록 안내
            high_priority_example = top_example
            few_shot_examples = f"""
### ℹ️ [REFERENCE] 유사한 질문이 발견되었습니다 (유사도: {top_similarity:.1%})

**[NOTE]** 아래 예시는 유사하지만 **자동 생성된 SQL**입니다 (사용자 검증 없음).
참고용으로만 사용하고, 현재 질문에 맞는 최적의 SQL을 새로 생성하세요.

**참조 질문:** {high_priority_example['user_query']}
**참조 SQL (참고용):**
```sql
{high_priority_example['generated_sql']}
```

**[주의사항]**
- 이 SQL은 자동 생성되어 검증되지 않았습니다
- 테이블과 컬럼 선택을 다시 검토하세요
- schema_context에 제공된 테이블 정보를 우선 참조하세요

"""
            safe_print(f"\n[REFERENCE - AUTO GENERATED] Found similar but uncorrected example")
            safe_print(f"  Similarity: {top_similarity:.1%} (high but NOT user-corrected)")
            safe_print(f"  Question: {high_priority_example['user_query'][:80]}...")
            safe_print(f"  Source: [AUTO] - Using as reference only, not as priority")

            # 나머지 예시도 추가 (보조 참조)
            remaining_examples = sorted_queries[1:3]
            if remaining_examples:
                few_shot_examples += "\n### Additional Similar Queries (보조 참조):\n"
                for sq in remaining_examples:
                    few_shot_examples += f"Question: {sq['user_query']}\n"
                    few_shot_examples += f"SQL: {sq['generated_sql']}\n\n"

        else:
            # 일반적인 Few-shot (유사도 < 0.7)
            few_shot_examples = "\n### Similar Successful Queries (Few-shot Examples):\n"

            for i, sq in enumerate(sorted_queries[:3]):  # 최대 3개만 사용
                similarity = sq.get('similarity', 0)
                is_corrected = sq.get('is_corrected', False)
                correction_reason = sq.get('correction_reason', None)
                sql_to_use = sq['generated_sql']

                # 로그 출력
                safe_print(f"\n[Example {i+1}] Similarity: {similarity:.1%}")
                safe_print(f"  Question: {sq['user_query'][:80]}...")
                safe_print(f"  SQL: {sql_to_use[:100]}...")
                safe_print(f"  Source: {'[CORRECTED] User Corrected' if is_corrected else '[AUTO] LLM Generated'}")
                if correction_reason:
                    safe_print(f"  Reason: {correction_reason[:60]}...")

                # 유사도에 따른 우선순위 표시
                priority_marker = ""
                if similarity >= 0.5:
                    priority_marker = f"[PRIORITY - 유사도 {similarity:.0%}] "
                if is_corrected:
                    priority_marker += "[USER CORRECTED] "

                # 프롬프트에 추가 (correction_reason이 있으면 포함)
                few_shot_examples += f"{priority_marker}Question: {sq['user_query']}\n"
                few_shot_examples += f"SQL: {sql_to_use}\n"
                if correction_reason:
                    few_shot_examples += f"Note: {correction_reason}\n"
                few_shot_examples += "\n"

        safe_print("=" * 60 + "\n")
    else:
        # Golden Examples가 없으면 Static Examples 사용
        safe_print("\n[FEW-SHOT] No similar golden examples found, using static examples from guide\n")
        static_examples_used = find_relevant_examples(user_query, max_examples=3)

        if static_examples_used:
            few_shot_examples = format_static_examples_for_prompt(static_examples_used)
            safe_print("[FEW-SHOT] Static examples found:")
            for i, ex in enumerate(static_examples_used):
                safe_print(f"  [{i+1}] Score: {ex.get('keyword_score', 0)} | Category: {ex.get('category', 'N/A')} | Q: {ex['question'][:50]}...")
        else:
            safe_print("[FEW-SHOT] No relevant static examples found either\n")

    # ========================================================================
    # 대화 컨텍스트 구성 (Conversation Context)
    # ========================================================================
    # 이전 대화가 있으면 프롬프트에 포함하여 후속 질문 이해에 활용
    # 예: "그 중에서 최근 주문한 고객은?" -> 이전 쿼리 결과 참조

    conversation_section = ""
    if conversation_context:
        conversation_section = f"""
{conversation_context}

### 대화 맥락 이해 규칙 (Conversation Context Rules):

**[CRITICAL] 핵심 원칙: 수정/보완 요청 시 이전 쿼리를 기반으로 수정하세요!**

**1. 컬럼 추가/누락 수정** (가장 중요!):
- "XX가 빠졌어", "XX도 추가해", "XX도 보여줘" -> 이전 SQL의 모든 컬럼을 유지하고 + 해당 컬럼만 추가
- "XX 말고 YY로", "XX가 아니라 YY였어" -> 이전 SQL에서 XX만 YY로 교체, 나머지는 유지
- "XX합계를 표시해달라는 거였어" -> 이전 SQL에서 XX 컬럼을 SUM(XX)로 수정, 나머지는 유지

  [WARNING] 절대로 다른 컬럼들을 제거하지 마세요! 사용자는 전체 결과에서 일부만 수정하려는 것입니다.

**2. 명시적 참조 처리**:
- "그것", "그 중에서", "위의 결과", "them", "those" -> 이전 쿼리 결과 참조
- "다시", "수정해서", "바꿔서", "대신" -> 이전 SQL 수정

**3. 암묵적 후속 질문 처리**:
- 현재 질문이 불완전하거나 맥락이 필요해 보이면, 이전 대화를 참조하세요
- 예: "12월 세부 현황" -> 이전에 특정 대상(인력, 프로젝트 등)을 조회했다면 그 대상의 12월 세부 현황
- 예: "월별로 보여줘" -> 이전 질문의 대상을 월별로 GROUP BY
- 예: "더 자세히" -> 이전 쿼리에서 더 많은 컬럼 또는 상세 데이터 추가

**4. 후속 질문 판단 기준**:
- 주어가 생략된 경우 -> 이전 질문의 주어 사용
- 시간/조건만 언급된 경우 -> 이전 쿼리에 조건 추가
- 관련 테이블이 불명확한 경우 -> 이전 쿼리에서 사용한 테이블 우선 고려

**5. SQL 수정 패턴**:
- 컬럼 추가: 이전 SQL SELECT에 새 컬럼 추가 (기존 컬럼 유지)
- 컬럼 수정: 이전 SQL에서 특정 컬럼만 변경 (기존 컬럼 유지)
- 필터 추가: 이전 SQL의 WHERE 절에 조건 추가
- 기간 변경: 이전 SQL의 날짜 조건 수정
- 상세 조회: 이전 SQL의 GROUP BY 제거 또는 세부 컬럼 추가
"""
        # 이전 쿼리가 있으면 참조 정보 추가
        if last_query_context:
            prev_sql = last_query_context.get('sql', 'N/A')
            is_last_success = last_query_context.get('success', False)

            # HIGH PRIORITY 사용자 수정 예제가 있으면 이전 SQL을 숨김 (충돌 방지)
            has_corrected_priority = (
                high_priority_example and
                high_priority_example.get('is_corrected', False) and
                high_priority_example.get('similarity', 0) >= 0.9
            )

            if has_corrected_priority:
                # 사용자 수정 피드백이 있으면 이전 SQL 대신 경고 표시
                conversation_section += f"""
### ⚠️ [OVERRIDE NOTICE] 직전 쿼리 vs 사용자 수정 피드백
- 직전 질문: {last_query_context.get('user_query', 'N/A')}
- 직전 결과: {last_query_context.get('result_summary', 'N/A')}

**[CRITICAL]** 위의 **[HIGH PRIORITY]** 섹션에 사용자가 직접 수정한 정답 SQL이 있습니다!
**직전 쿼리의 SQL 패턴을 무시하고, 반드시 [HIGH PRIORITY] 섹션의 수정된 SQL을 그대로 사용하세요.**
사용자가 피드백으로 올바른 SQL을 알려줬으므로, 그 패턴을 정확히 따라야 합니다.
"""
            else:
                # 기존 동작: 이전 SQL 표시
                conversation_section += f"""
### 직전 쿼리 참조 (Previous Query Reference):
- 상태: {"[SUCCESS]" if is_last_success else "[FAILED]"}
- 이전 질문: {last_query_context.get('user_query', 'N/A')}
- 이전 SQL:
```sql
{prev_sql}
```
- 이전 결과: {last_query_context.get('result_summary', 'N/A')}
"""
                # 직전 쿼리가 실패했고, 마지막 성공 쿼리가 있으면 추가
                if not is_last_success and last_successful_query_context:
                    success_sql = last_successful_query_context.get('sql', 'N/A')
                    conversation_section += f"""
### [LAST SUCCESS] 마지막 성공 쿼리 (Last Successful Query):
- 질문: {last_successful_query_context.get('user_query', 'N/A')}
- SQL:
```sql
{success_sql}
```
- 결과: {last_successful_query_context.get('result_summary', 'N/A')}

[IMPORTANT] 직전 쿼리가 실패했습니다. 사용자가 "이전 쿼리 기준으로", "성공한 쿼리에서" 등을 언급하면
위의 마지막 성공 쿼리를 기준으로 수정하세요.
"""

                conversation_section += f"""
[CRITICAL] **수정/보완 요청 처리 방법**:
1. 현재 질문이 이전 결과에 대한 수정/보완이면 -> {"마지막 성공 SQL" if not is_last_success else "위 SQL"}을 복사한 후 필요한 부분만 수정
2. 컬럼 추가 요청 -> SELECT 절에 컬럼 추가, 기존 컬럼 모두 유지
3. 컬럼 수정 요청 -> 해당 컬럼만 수정, 다른 컬럼은 그대로 유지
4. 새로운 독립 질문인 경우에만 완전히 새 SQL 작성
"""

    # ========================================================================
    # Intent Stack 컨텍스트 구성 (누적된 수정 의도)
    # ========================================================================
    intent_stack_section = ""
    intent_stack_data = state.get("intent_stack", {})

    if intent_stack_data and intent_stack_data.get("intents"):
        intent_stack = IntentStack.from_dict(intent_stack_data)

        if not intent_stack.is_empty():
            safe_print("\n" + "=" * 60)
            safe_print("[INTENT STACK] Applying accumulated intents to SQL generation")
            safe_print("=" * 60)
            safe_print(f"  Base Query: {intent_stack.base_query[:80]}..." if intent_stack.base_query else "  Base Query: (none)")
            safe_print(f"  Base SQL: {intent_stack.base_sql[:80]}..." if intent_stack.base_sql else "  Base SQL: (none)")
            safe_print(f"  Total Intents: {len(intent_stack.intents)}")
            for i, intent in enumerate(intent_stack.intents):
                safe_print(f"    [{i+1}] {intent.intent_type.value}: {intent.description}")
            safe_print("=" * 60 + "\n")

            base_sql_section = ""
            if intent_stack.base_sql:
                base_sql_section = f"""
**기준 SQL (Base SQL to Modify):**
```sql
{intent_stack.base_sql}
```
"""

            intent_stack_section = f"""
### [CRITICAL] 누적된 수정 의도 (Accumulated Modification Intents)

**⚠️ 아래 모든 의도를 SQL에 반드시 반영하세요!**

{intent_stack.to_context_string()}
{base_sql_section}
"""

    # ========================================================================
    # LLM 프롬프트 구성 (동적 프롬프트 사용)
    # ========================================================================
    prompt_template = prompt_data.content if prompt_data else """You are a SQL expert. Generate a PostgreSQL query for the following request.

{schema_context}
{domain_knowledge_context}
{few_shot_examples}{conversation_section}{intent_stack_section}{error_correction_section}
### User Request:
{user_query}

### Instructions:

#### ⛔ [CRITICAL] 컬럼 사용 규칙 (Column Usage Rules):
**절대로 스키마에 없는 컬럼을 사용하지 마세요!**
1. SQL을 작성하기 전에 반드시 위 스키마에서 사용 가능한 컬럼을 확인하세요
2. 스키마에 정의된 컬럼만 사용하세요 - 추측하거나 만들어내지 마세요
3. 비슷한 이름의 컬럼이 있더라도 정확한 컬럼명을 사용하세요
   - 예: 'employee_name' 대신 'name'이 스키마에 있다면 'name'을 사용
   - 예: 'dept_name' 대신 'department_name'이 스키마에 있다면 'department_name' 사용
4. 컬럼이 어떤 테이블에 속하는지 확인하고 정확한 테이블 별칭을 사용하세요
5. **사용자가 요청한 정보가 스키마에 없으면, 관련된 다른 컬럼을 사용하거나 없다고 알려주세요**

#### SQL 작성 규칙:
1. Write a valid PostgreSQL SELECT query
2. Include appropriate JOINs if needed
3. IMPORTANT - LIMIT rules:
   - For superlatives like "가장 많은", "가장 적은", "최고", "최저", "최대", "최소", "1위", "꼴찌" -> use LIMIT 1
   - For "상위 N개", "하위 N개", "top N", "N명", "N개" -> use LIMIT N
   - For lists/all results without specific count -> use LIMIT 100 for safety
4. Use clear column aliases for readability
5. For aggregation questions (가장 많은, 평균, 합계 등), ensure proper GROUP BY and ORDER BY

#### ⚠️ [MANDATORY] ID 컬럼 표시 규칙 - 반드시 준수!

**🚫 절대 _id, _ID로 끝나는 컬럼을 그대로 SELECT 하지 마세요!**
**✅ 항상 FK 관계의 참조 테이블에서 표시명(name, title 등)을 JOIN하여 조회하세요!**

**규칙 1: codes 테이블 참조 컬럼** (스키마의 "코드 참조" 섹션 확인):
- *_id가 codes 테이블을 참조하면 반드시 LEFT JOIN으로 code_name 표시
- 예시:
  ```sql
  -- ❌ 잘못된 예: ID만 표시
  SELECT winning_rate_id FROM projects

  -- ✅ 올바른 예: 표시명으로 변환
  SELECT c.code_name AS 수주확도
  FROM projects p
  LEFT JOIN codes c ON p.winning_rate_id = c.id
  ```

**규칙 2: 일반 FK 참조 컬럼** (스키마의 "Foreign Keys" 섹션 확인):
- *_id가 다른 테이블을 참조하면 반드시 LEFT JOIN으로 표시명 조회
- 참조 테이블에서 name, title, description 등 사람이 읽을 수 있는 컬럼 선택
- 예시:
  ```sql
  -- ❌ 잘못된 예: ID만 표시
  SELECT resource_id, manager_id, department_id FROM projects

  -- ✅ 올바른 예: 표시명으로 변환
  SELECT
      r.name AS 담당자,
      m.name AS 관리자,
      d.name AS 부서명
  FROM projects p
  LEFT JOIN resources r ON p.resource_id = r.id
  LEFT JOIN users m ON p.manager_id = m.id
  LEFT JOIN departments d ON p.department_id = d.id
  ```

**규칙 3: 표시명 컬럼 우선순위**:
1. name (가장 일반적)
2. title (제목이 있는 경우)
3. code_name (codes 테이블)
4. description (설명이 있는 경우)
5. 없으면 ID와 함께 관련 정보 조합

**[CRITICAL]** ID 숫자만 반환하면 사용자가 이해할 수 없습니다!
예: "resource_id = 42" ❌ → "담당자 = 홍길동" ✅

#### 🌳 [IMPORTANT] 계층 구조 데이터 처리 규칙

**자기 참조(Self-referencing) 테이블 인식**:
- parent_id, parent_organization_id, parent_category_id 등 자기 테이블을 참조하는 FK가 있으면 계층 구조입니다
- 예: organizations.parent_id → organizations.id (조직 계층)
- 예: categories.parent_category_id → categories.id (카테고리 계층)

**계층 구조 쿼리 규칙**:
- "A 조직의 인원", "A 부서 직원", "A 카테고리 상품" 등 특정 노드 하위 데이터 요청 시
- **반드시 해당 노드 + 모든 하위 노드를 포함**해야 합니다
- PostgreSQL의 재귀 CTE(WITH RECURSIVE) 사용

**재귀 CTE 패턴**:
```sql
-- 예: "개발본부 소속 인원" 조회 (하위 조직 포함)
WITH RECURSIVE org_tree AS (
    -- 기준점: 시작 조직
    SELECT id, org_name, parent_id
    FROM organizations
    WHERE org_name = '개발본부'

    UNION ALL

    -- 재귀: 하위 조직들
    SELECT o.id, o.org_name, o.parent_id
    FROM organizations o
    INNER JOIN org_tree ot ON o.parent_id = ot.id
)
SELECT r.name AS 이름, o.org_name AS 소속
FROM resources r
JOIN org_tree o ON r.organization_id = o.id
WHERE r.is_active = true;
```

**적용 대상 판단**:
1. 스키마에서 parent_* 컬럼이 있는 테이블 확인
2. "소속", "하위", "산하", "포함" 등 계층 포함 의미가 있으면 재귀 CTE 사용
3. 명시적으로 "직속만", "해당 조직만" 언급 시에만 단일 레벨 조회

### SQL Query:
```sql
"""

    # 변수 치환
    prompt = prompt_template.format(
        schema_context=schema_context,
        domain_knowledge_context=domain_knowledge_context,
        few_shot_examples=few_shot_examples,
        conversation_section=conversation_section,
        intent_stack_section=intent_stack_section,
        error_correction_section=error_correction_section,
        user_query=user_query,
    )

    try:
        # ====================================================================
        # LLM 호출
        # ====================================================================
        messages = [HumanMessage(content=prompt)]
        response = await llm.ainvoke(messages)

        # ====================================================================
        # 응답에서 SQL 추출
        # ====================================================================
        # LLM 응답은 보통 ```sql ... ``` 형태로 SQL을 포함
        sql_text = response.content

        # 마크다운 코드 블록에서 SQL 추출
        if "```sql" in sql_text:
            sql_text = sql_text.split("```sql")[1].split("```")[0]
        elif "```" in sql_text:
            sql_text = sql_text.split("```")[1].split("```")[0]

        sql = sql_text.strip()

        update_node_progress(state, NodeType.QUERY_GENERATE, ExecutionStatus.COMPLETED,
                             "SQL generated")

        # 단계별 로그 성공
        if step_logger:
            # Few-shot 예시 소스 결정
            example_source = "none"
            example_count = 0
            if similar_queries:
                example_source = "golden_examples"
                example_count = len(similar_queries[:3])
            elif static_examples_used:
                example_source = "static_guide"
                example_count = len(static_examples_used)

            step_logger.end_step(
                status=StepStatus.SUCCESS,
                output_data={
                    "generated_sql": sql,
                    "sql_length": len(sql),
                },
                details={
                    "model": model_name,
                    "temperature": temperature,
                    "prompt_loaded": prompt_data is not None,
                    "few_shot_source": example_source,
                    "few_shot_count": example_count,
                    # LLM 컨텍스트 디버깅용 - 전체 내용 로깅
                    "has_domain_knowledge": bool(domain_knowledge_context),
                    "has_error_correction": bool(error_correction_section),
                    "has_conversation": bool(conversation_section),
                    "has_intent_stack": bool(intent_stack_section),
                    "full_domain_knowledge_context": domain_knowledge_context if domain_knowledge_context else None,
                    "full_error_correction_section": error_correction_section if error_correction_section else None,
                    "full_conversation_section": conversation_section if conversation_section else None,
                    "full_intent_stack_section": intent_stack_section if intent_stack_section else None,
                    "full_prompt": prompt,  # LLM에 전달된 전체 프롬프트
                }
            )

        return {
            "generated_sql": sql,
            "sql_explanation": response.content,
            "current_node": NodeType.QUERY_EXECUTE,  # CHANGED: validation 제거, 바로 실행
            # 대화 히스토리에 메시지 추가
            "messages": state.get("messages", []) + [
                HumanMessage(content=user_query),
                AIMessage(content=sql),
            ],
        }

    except Exception as e:
        update_node_progress(state, NodeType.QUERY_GENERATE, ExecutionStatus.FAILED, str(e))

        # 단계별 로그 에러
        if step_logger:
            step_logger.end_step(
                status=StepStatus.ERROR,
                error=str(e)
            )

        return {
            "error": f"Query generation failed: {str(e)}",
            "current_node": NodeType.ERROR_HANDLER,
        }


# ============================================================================
# 노드 3: SQL 검증 (Query Validate)
# ============================================================================


async def query_validate_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    생성된 SQL 쿼리의 안전성, 구문, 컬럼 존재 여부를 검증합니다.
    """
    update_node_progress(state, NodeType.QUERY_VALIDATE, ExecutionStatus.RUNNING,
                         "Validating query...")

    sql = state.get("generated_sql", "")
    schema_context = state.get("schema_context", "")
    step_logger = get_step_logger(state)

    # 단계별 로그 시작
    if step_logger:
        step_logger.start_step(
            StepType.VALIDATE_QUERY,
            input_data={"sql": sql}
        )

    # 검증 함수 import (순환 참조 방지를 위해 함수 내에서 import)
    from app.agents.tools.query_tools import (
        check_sql_safety,
        check_sql_syntax,
        check_column_existence,
    )

    # 안전성 및 구문 검사 수행
    is_safe, safety_issues = check_sql_safety(sql)
    is_valid_syntax, syntax_errors = check_sql_syntax(sql)

    # ========================================================================
    # 컬럼 존재 여부 검증 (NEW)
    # ========================================================================
    is_columns_valid, column_errors, invalid_columns = check_column_existence(sql, schema_context)

    if column_errors:
        safe_print("\n" + "=" * 60)
        safe_print("[VALIDATION] Column existence check failed!")
        safe_print("=" * 60)
        for err in column_errors:
            safe_print(f"  ❌ {err}")
        safe_print("=" * 60 + "\n")

    # 최종 검증 결과: 안전성, 구문, 컬럼 존재 여부 모두 통과해야 함
    is_valid = is_safe and is_valid_syntax and is_columns_valid
    all_errors = safety_issues + syntax_errors + column_errors

    if is_valid:
        update_node_progress(state, NodeType.QUERY_VALIDATE, ExecutionStatus.COMPLETED,
                             "Validation passed")

        # 단계별 로그 성공
        if step_logger:
            step_logger.end_step(
                status=StepStatus.SUCCESS,
                output_data={
                    "is_valid": True,
                    "is_safe": True,
                },
                details={
                    "safety_check": "passed",
                    "syntax_check": "passed",
                    "column_check": "passed",
                }
            )

        return {
            "is_valid": True,
            "is_safe": True,
            "validation_errors": [],
            "current_node": NodeType.QUERY_EXECUTE,
        }
    else:
        update_node_progress(state, NodeType.QUERY_VALIDATE, ExecutionStatus.FAILED,
                             f"Validation failed: {', '.join(all_errors)}")

        # 단계별 로그 실패
        if step_logger:
            step_logger.end_step(
                status=StepStatus.ERROR,
                output_data={
                    "is_valid": False,
                    "is_safe": is_safe,
                    "errors": all_errors,
                },
                details={
                    "safety_issues": safety_issues,
                    "syntax_errors": syntax_errors,
                    "column_errors": column_errors,
                    "invalid_columns": invalid_columns,
                }
            )

        # ====================================================================
        # 검증 실패 시 에러 정보를 query_generate_node에 전달
        # ====================================================================
        # 컬럼 에러가 있으면 validation_error로 분류하여 query_generate_node로 전달
        error_type = "validation_error" if column_errors else "safety_error" if not is_safe else "syntax_error"

        # 컬럼 에러 메시지를 LLM이 이해하기 쉬운 형식으로 구성
        llm_error_analysis = ""
        if column_errors:
            llm_error_analysis = "[검증 오류] 존재하지 않는 컬럼 사용:\n"
            for err in column_errors:
                llm_error_analysis += f"  - {err}\n"
            llm_error_analysis += "\n위 컬럼들을 스키마에서 확인하고 올바른 컬럼명으로 수정하세요."

        return {
            "is_valid": False,
            "is_safe": is_safe,
            "validation_errors": all_errors,
            "safety_issues": safety_issues,
            "retry_count": state.get("retry_count", 0) + 1,  # 재시도 횟수 증가
            "should_retry": state.get("retry_count", 0) < state.get("max_retries", 3),
            # 에러 정보를 query_generate_node에 전달
            "error_type": error_type,
            "execution_error": "\n".join(column_errors) if column_errors else "\n".join(all_errors),
            "failed_sql": sql,
            "llm_error_analysis": llm_error_analysis,
            # 컬럼 에러는 query_generate_node로, 안전성 에러는 error_handler로
            "current_node": NodeType.QUERY_GENERATE if (column_errors or syntax_errors) else NodeType.ERROR_HANDLER,
        }


# ============================================================================
# 노드 4: SQL 실행 (Query Execute)
# ============================================================================


async def query_execute_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    검증된 SQL 쿼리를 PostgreSQL 데이터베이스에서 실행합니다.
    """
    update_node_progress(state, NodeType.QUERY_EXECUTE, ExecutionStatus.RUNNING,
                         "Executing query...")

    sql = state.get("generated_sql", "")
    step_logger = get_step_logger(state)

    # 단계별 로그 시작
    if step_logger:
        step_logger.start_step(
            StepType.EXECUTE_QUERY,
            input_data={"sql": sql}
        )

    try:
        import time

        start_time = time.time()
        # Use target-specific connection (get default target if not provided)
        target_id = state.get("target_id")
        if not target_id:
            from app.services.target_database_service import get_target_database_service
            target_service = get_target_database_service()
            default_target = await target_service.get_default_target()
            if default_target:
                target_id = str(default_target.id)

        if target_id:
            result = await execute_query_on_target(sql, target_id)
        else:
            # Fallback to meta database (should not happen normally)
            result = await execute_query(sql)
        execution_time_ms = int((time.time() - start_time) * 1000)

        update_node_progress(state, NodeType.QUERY_EXECUTE, ExecutionStatus.COMPLETED,
                             f"Returned {result['row_count']} rows in {execution_time_ms}ms")

        # 단계별 로그 성공
        if step_logger:
            columns = [c["name"] if isinstance(c, dict) else c for c in result.get("columns", [])]
            step_logger.end_step(
                status=StepStatus.SUCCESS,
                output_data={
                    "row_count": result["row_count"],
                    "columns": columns,
                    "sample_data": result.get("data", [])[:3],  # 샘플 3개
                },
                details={
                    "execution_time_ms": execution_time_ms,
                    "column_count": len(columns),
                }
            )

        return {
            "query_result": result,
            "execution_success": True,
            "execution_time_ms": execution_time_ms,
            "current_node": NodeType.RESULT_EVALUATE,
        }

    except Exception as e:
        update_node_progress(state, NodeType.QUERY_EXECUTE, ExecutionStatus.FAILED, str(e))

        # 단계별 로그 에러
        if step_logger:
            step_logger.end_step(
                status=StepStatus.ERROR,
                error=str(e),
                details={"sql": sql}
            )

        return {
            "execution_success": False,
            "execution_error": str(e),
            "error_type": "execution_error",  # SQL 실행 에러 표시
            "failed_sql": sql,  # 실패한 SQL 저장 (수정 참고용)
            "should_retry": state.get("retry_count", 0) < state.get("max_retries", 3),
            "current_node": NodeType.ERROR_HANDLER,
        }


# ============================================================================
# 노드 5: 결과 평가 (Result Evaluate)
# ============================================================================


async def result_evaluate_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    LLM을 사용하여 쿼리 결과의 품질을 평가합니다.
    """
    update_node_progress(state, NodeType.RESULT_EVALUATE, ExecutionStatus.RUNNING,
                         "Evaluating results...")

    step_logger = get_step_logger(state)

    # 단계별 로그 시작
    if step_logger:
        step_logger.start_step(
            StepType.EVALUATE_RESULTS,
            input_data={
                "user_query": state["user_query"],
                "row_count": state.get("query_result", {}).get("row_count", 0),
            }
        )

    settings = get_settings()

    # state에서 모델 선택 확인 (없으면 settings 기본값 사용)
    model_name = state.get("llm_model") or settings.llm_model

    # 프롬프트 서비스에서 동적 프롬프트 로드 (target_id로 target-specific prompt 사용)
    target_id = state.get("target_id")
    prompt_service = get_prompt_service(target_id=target_id)
    prompt_data = await prompt_service.get_prompt("result_evaluation")
    temperature = prompt_data.temperature if prompt_data else 0.0

    llm = ChatOpenAI(
        model=model_name,
        api_key=settings.openai_api_key,
        temperature=temperature,
    )

    user_query = state["user_query"]
    sql = state.get("generated_sql", "")
    result = state.get("query_result", {})
    row_count = result.get("row_count", 0)
    columns = result.get("columns", [])
    sample_data = result.get("data", [])[:5]  # 평가용 샘플 (최대 5행)

    # ========================================================================
    # 평가 프롬프트 구성 (동적 프롬프트 사용)
    # ========================================================================
    prompt_template = prompt_data.content if prompt_data else """Evaluate this SQL query result for the user's question.

User Question: {user_query}

Generated SQL: {sql}

Result: {row_count} rows with columns: {columns}
Sample data: {sample_data}

Rate the query quality from 0.0 to 1.0 and provide brief feedback.
Consider:
1. Does the query answer the user's question?
2. Is the result set reasonable (not empty when data expected)?
3. Are the right columns selected?

Respond in JSON format:
{{"score": 0.0-1.0, "feedback": "brief explanation"}}
"""

    # 변수 치환
    prompt = prompt_template.format(
        user_query=user_query,
        sql=sql,
        row_count=row_count,
        columns=columns,
        sample_data=sample_data,
    )

    try:
        response = await llm.ainvoke([HumanMessage(content=prompt)])

        # ====================================================================
        # JSON 응답 파싱 (마크다운 코드 블록 처리 포함)
        # ====================================================================
        import json
        import re

        raw_content = response.content.strip()
        score = 0.5
        feedback = ""

        try:
            # 1. 마크다운 코드 블록 제거 (```json ... ``` 또는 ``` ... ```)
            json_match = re.search(r'```(?:json)?\s*([\s\S]*?)```', raw_content)
            if json_match:
                json_str = json_match.group(1).strip()
            else:
                # 2. JSON 객체 직접 추출 시도
                json_obj_match = re.search(r'\{[^{}]*"score"[^{}]*\}', raw_content)
                if json_obj_match:
                    json_str = json_obj_match.group(0)
                else:
                    json_str = raw_content

            eval_result = json.loads(json_str)
            score = float(eval_result.get("score", 0.5))
            feedback = eval_result.get("feedback", "")

            # Score 범위 검증 (0.0 ~ 1.0)
            score = max(0.0, min(1.0, score))

        except (json.JSONDecodeError, ValueError, AttributeError) as parse_error:
            # JSON 파싱 실패 시 텍스트에서 숫자 추출 시도
            score_match = re.search(r'(?:score|점수)[:\s]*([0-9]*\.?[0-9]+)', raw_content, re.IGNORECASE)
            if score_match:
                try:
                    extracted_score = float(score_match.group(1))
                    # 0-1 범위가 아니면 0-100으로 간주하여 변환
                    score = extracted_score if extracted_score <= 1.0 else extracted_score / 100.0
                    score = max(0.0, min(1.0, score))
                except ValueError:
                    pass
            feedback = raw_content
            logger.warning(f"JSON parse failed, extracted score: {score}, error: {parse_error}")

        update_node_progress(state, NodeType.RESULT_EVALUATE, ExecutionStatus.COMPLETED,
                             f"Score: {score:.2f}")

        # 단계별 로그 성공
        if step_logger:
            step_logger.end_step(
                status=StepStatus.SUCCESS,
                output_data={
                    "score": score,
                    "feedback": feedback[:200] if len(feedback) > 200 else feedback,
                },
                details={
                    "model": model_name,
                    "row_count": row_count,
                }
            )

        return {
            "llm_score": score,
            "evaluation_feedback": feedback,
            "current_node": NodeType.VISUALIZE,
        }

    except Exception as e:
        # 평가 실패해도 워크플로우는 계속 진행
        update_node_progress(state, NodeType.RESULT_EVALUATE, ExecutionStatus.COMPLETED,
                             "Evaluation skipped due to error")

        # 단계별 로그 (경고 - 계속 진행)
        if step_logger:
            step_logger.end_step(
                status=StepStatus.SUCCESS,  # 에러여도 계속 진행하므로 성공 처리
                output_data={
                    "score": 0.5,
                    "skipped": True,
                },
                details={
                    "warning": f"Evaluation error: {str(e)}",
                }
            )

        return {
            "llm_score": 0.5,
            "evaluation_feedback": f"Evaluation error: {str(e)}",
            "current_node": NodeType.VISUALIZE,
        }


# ============================================================================
# 노드 6: 시각화 (Visualize)
# ============================================================================


def _detect_explicit_chart_request(user_query: str) -> Optional[str]:
    """
    사용자 요청에서 명시적인 차트 타입 요청을 감지합니다.

    Returns:
        chart_type: 명시된 차트 타입 또는 None
    """
    query_lower = user_query.lower()

    # 명시적 차트 타입 키워드 매핑
    explicit_patterns = {
        'stacked_bar': ['누적 막대', '누적막대', '스택 막대', '스택막대', 'stacked bar', 'stacked_bar'],
        'bar': ['막대 차트', '막대차트', '막대 그래프', '막대그래프', 'bar chart', '막대로'],
        'line': ['선 차트', '선차트', '꺾은선', '라인 차트', '라인차트', 'line chart', '선으로', '선그래프', '선 그래프'],
        'pie': ['파이 차트', '파이차트', '원형 차트', '원형차트', 'pie chart', '파이로', '원그래프', '원형으로'],
        'scatter': ['산점도', '분포도', '산포도', 'scatter', 'scatter plot'],
        'table': ['표로', '테이블로', '표 형식', '테이블 형식', '목록으로'],
    }

    # stacked_bar를 먼저 체크 (bar보다 더 구체적)
    for chart_type in ['stacked_bar', 'bar', 'line', 'pie', 'scatter', 'table']:
        patterns = explicit_patterns[chart_type]
        for pattern in patterns:
            if pattern in query_lower:
                return chart_type

    return None


def _detect_grouping_intent(user_query: str, columns: list) -> Optional[Dict[str, str]]:
    """
    사용자 요청에서 그룹핑 의도를 감지합니다.
    예: "psi_type별로 멀티라인" → {"group_column": "psi_type"}

    Args:
        user_query: 사용자 질문
        columns: 쿼리 결과의 컬럼 목록

    Returns:
        그룹핑 정보 딕셔너리 또는 None
    """
    import re

    query_lower = user_query.lower()

    # 한국어 패턴: "X별로", "타입별", "각 X"
    # 한글 + 영문 + 숫자 + 언더스코어 매칭을 위해 유니코드 문자 클래스 사용
    # [가-힣\w_]+ 로 한글, 영문, 숫자, 언더스코어 매칭
    WORD = r'[가-힣a-zA-Z0-9_]+'
    WORD_SPACE = r'[가-힣a-zA-Z0-9_\s]+'

    korean_patterns = [
        rf'({WORD})\s*별로',        # 장비그룹별로, psi_type 별로
        rf'({WORD_SPACE}?)\s*별로', # 장비 그룹 별로 (공백 포함)
        rf'({WORD})별\s',           # 장비그룹별 (뒤에 공백)
        rf'({WORD})별[^로]',        # 장비그룹별월 (별로가 아닌 경우)
        rf'각\s*({WORD})',          # 각 타입
        rf'({WORD})\s*기준으?로',   # 타입 기준으로
        # 추가: "따로", "별도", "각각" 패턴
        rf'({WORD})[를을]?\s*따로',              # psi_type를 따로, type 따로
        rf'({WORD})[를을]?\s*별도',              # psi_type를 별도로
        rf'({WORD})[를을]?\s*각각',              # psi_type를 각각
        rf'({WORD_SPACE}?)[를을]?\s*따로\s*라인',   # p, s, i를 따로 라인
        rf'({WORD_SPACE}?)[를을]?\s*별도\s*라인',   # p, s, i를 별도 라인
        rf'({WORD_SPACE}?)[를을]?\s*따로\s*표시',   # p, s, i를 따로 표시
    ]

    # 영어 패턴
    english_patterns = [
        r'\bby\s+([\w_]+)',           # by psi_type
        r'for\s+each\s+([\w_]+)',     # for each type
        r'per\s+([\w_]+)',            # per category
        r'grouped?\s+by\s+([\w_]+)',  # grouped by type
        r'separate\s+lines?\s+(?:for\s+)?([\w_]+)',  # separate lines for type
    ]

    # 패턴 매칭
    for pattern in korean_patterns + english_patterns:
        match = re.search(pattern, query_lower)
        if match:
            candidate = match.group(1).strip()  # 공백 제거
            # 공백을 언더스코어로 변환하여 매칭 시도
            candidate_normalized = candidate.replace(' ', '_')
            group_col = _match_column_name(candidate_normalized, columns)
            if not group_col:
                # 원본으로도 시도
                group_col = _match_column_name(candidate, columns)
            if group_col:
                safe_print(f"[VIZ] Detected grouping intent: {candidate} -> {group_col}")
                return {"group_column": group_col}

    return None


def _match_column_name(candidate: str, columns: list) -> Optional[str]:
    """
    후보 문자열을 실제 컬럼명과 매칭합니다.

    Args:
        candidate: 사용자가 언급한 컬럼명 후보
        columns: 실제 컬럼 목록

    Returns:
        매칭된 컬럼명 또는 None
    """
    candidate_lower = candidate.lower().replace('_', '').replace(' ', '')

    for col in columns:
        col_normalized = col.lower().replace('_', '').replace(' ', '')
        # 완전 일치 또는 부분 일치
        if candidate_lower == col_normalized:
            return col
        if candidate_lower in col_normalized or col_normalized in candidate_lower:
            return col

    return None


async def _recommend_chart_with_llm(
    user_query: str,
    columns: list,
    column_types: list,
    data: list,
    llm_model: str = "gpt-4o-mini"
) -> Dict[str, Any]:
    """
    LLM을 사용하여 데이터와 사용자 의도에 맞는 최적의 차트 타입과 그룹핑 컬럼을 추천합니다.

    Returns:
        Dict containing:
        - chart_type: 'bar', 'line', 'pie', 'scatter', 'stacked_bar', 'table' 중 하나
        - group_column: 그룹핑할 컬럼명 또는 None
    """
    import json

    # 명시적 차트 타입 힌트 확인 (LLM에 힌트로 전달)
    explicit_type = _detect_explicit_chart_request(user_query)
    if explicit_type:
        safe_print(f"[VIZ] Detected explicit chart type hint: {explicit_type}")

    settings = get_settings()
    llm = ChatOpenAI(
        model=llm_model,
        temperature=0,
        api_key=settings.openai_api_key,
    )

    # 컬럼 정보 구성
    column_info = []
    for i, col in enumerate(columns):
        col_type = column_types[i] if i < len(column_types) else "unknown"
        column_info.append(f"- {col} ({col_type})")

    # 샘플 데이터 (최대 5행)
    sample_data = data[:5] if data else []
    sample_str = json.dumps(sample_data, ensure_ascii=False, indent=2, default=str)

    prompt = f"""당신은 데이터 시각화 전문가입니다. 사용자의 질문과 쿼리 결과를 분석하여 가장 적합한 차트 타입을 추천해주세요.

## 사용자 질문
{user_query}

## 쿼리 결과 컬럼
{chr(10).join(column_info)}

## 샘플 데이터 (총 {len(data)}건 중 최대 5건)
{sample_str}

## 차트 타입 선택 가이드

### 1. bar (막대 차트)
- 카테고리별 값 비교에 적합
- 예: 부서별 매출, 제품별 판매량, 팀별 성과
- X축: 카테고리 (이름, 구분 등), Y축: 수치

### 2. stacked_bar (누적 막대 차트)
- 여러 항목의 합계 및 각 구성요소 비율을 동시에 표시
- 예: 연도별 제품군별 매출 비교, 지역별 카테고리별 판매량
- 여러 수치 컬럼이 있고 합계 비교가 필요할 때 적합
- X축: 카테고리, Y축: 각 시리즈의 누적 값

### 3. line (선 차트)
- **시계열 데이터의 추이/변화 표시에 필수**
- 예: 연도별 매출 추이, 월별 방문자 수, 분기별 성장률
- **연도, 월, 분기, 날짜 등 시간 순서가 있는 데이터는 반드시 line 차트 사용**
- X축: 시간(연도, 월, 일 등), Y축: 수치

### 4. pie (파이 차트)
- 전체 대비 비율/구성 표시
- 예: 점유율, 비중, 분포
- 2~6개 카테고리일 때 적합

### 5. scatter (산점도)
- 두 수치 변수 간의 상관관계 분석
- 예: 키와 몸무게 관계, 가격과 판매량 관계
- **시계열 데이터에는 사용하지 않음**

### 6. table (표)
- 상세 목록, 다수의 컬럼, ID/코드 포함 데이터
- 차트로 표현하기 어려운 복잡한 데이터

## 중요 규칙
1. "연도별", "월별", "분기별", "추이", "변화" 등의 키워드가 있으면 → **line**
2. "비교", "대비" + 카테고리 데이터 → **bar**
3. "누적", "스택", "합계 비교" + 여러 수치 컬럼 → **stacked_bar**
4. "비율", "비중", "구성", "점유율" → **pie**
5. 두 수치 컬럼 간 관계 분석 → **scatter**
6. 데이터 행이 20개 초과하거나 컬럼이 5개 이상 → **table**
7. ID, 코드 등 식별자가 주요 컬럼이면 → **table**

## 그룹핑 (멀티시리즈) 분석

사용자가 특정 컬럼의 값별로 별도 라인/시리즈로 표시하길 원하는지 분석하세요.

### 핵심 패턴: "A별 B별 C" 형태
- **"장비그룹별 월별 가동율"** → group_column: 장비그룹 (시리즈), X축: 월, Y축: 가동율
- **"제품별 연도별 매출"** → group_column: 제품, X축: 연도, Y축: 매출
- **"지역별 분기별 실적"** → group_column: 지역, X축: 분기, Y축: 실적
- **규칙**: 첫 번째 "~별"이 group_column(시리즈), 두 번째 "~별"이 X축

### 그룹핑 의도 예시:
- "psi_type별로 따로 라인으로" → group_column: psi_type
- "p, s, i를 각각 라인으로" → 샘플 데이터에서 p,s,i 값을 가진 컬럼 찾기
- "제품별로 시리즈 분리" → group_column: product_name
- "카테고리마다 별도 표시" → group_column: category
- "타입을 따로 표시" → group_column: type 또는 *_type 컬럼

### 그룹핑 판단 기준:
1. "A별 B별" 패턴이 있으면 첫 번째(A)가 group_column
2. 사용자가 특정 컬럼 값들을 "따로", "별도", "각각", "별로" 표시 요청
3. 해당 컬럼이 categorical (문자열, 적은 고유값)
4. 샘플 데이터에서 해당 값들을 포함하는 컬럼 식별

## 응답 형식 (JSON)
반드시 다음 JSON 형식으로만 응답하세요:
{{"chart_type": "bar|stacked_bar|line|pie|scatter|table", "group_column": "컬럼명 또는 null"}}

예시:
{{"chart_type": "line", "group_column": "psi_type"}}
{{"chart_type": "bar", "group_column": null}}"""

    try:
        response = await llm.ainvoke([HumanMessage(content=prompt)])
        response_text = response.content.strip()

        # JSON 파싱 시도
        try:
            # JSON 블록 추출 (```json ... ``` 형태 처리)
            if "```" in response_text:
                import re
                json_match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', response_text, re.DOTALL)
                if json_match:
                    response_text = json_match.group(1)

            result = json.loads(response_text)
            chart_type = result.get("chart_type", "table").lower()
            group_column = result.get("group_column")

            # null 문자열 처리
            if group_column in [None, "null", "None", ""]:
                group_column = None

            # group_column이 실제 컬럼에 있는지 확인
            if group_column and group_column not in columns:
                # 대소문자 무시하고 매칭 시도
                matched_col = None
                for col in columns:
                    if col.lower() == group_column.lower():
                        matched_col = col
                        break
                group_column = matched_col

        except json.JSONDecodeError:
            # JSON 파싱 실패시 기존 방식으로 차트 타입만 추출
            safe_print(f"[VIZ] JSON parsing failed, extracting chart type from: {response_text[:100]}")
            chart_type = response_text.lower()
            group_column = None

        # 유효한 차트 타입인지 확인
        valid_types = ['bar', 'stacked_bar', 'line', 'pie', 'scatter', 'table']
        if chart_type not in valid_types:
            # 응답에서 유효한 타입 추출 시도
            for vt in valid_types:
                if vt in chart_type:
                    chart_type = vt
                    break
            else:
                safe_print(f"[VIZ] Invalid chart type from LLM: {chart_type}, defaulting to table")
                chart_type = "table"

        safe_print(f"[VIZ] LLM recommendation: chart_type={chart_type}, group_column={group_column}")
        return {"chart_type": chart_type, "group_column": group_column}

    except Exception as e:
        safe_print(f"[VIZ] LLM recommendation failed: {e}, falling back to heuristics")
        # 폴백: 기존 휴리스틱 사용
        from app.agents.tools.viz_tools import recommend_chart
        fallback_type = recommend_chart.invoke({"columns": columns, "data": data})
        return {"chart_type": fallback_type, "group_column": None}


async def _summarize_chart_title(
    user_query: str,
    chart_type: str,
    columns: list,
    llm_model: str = "gpt-4o-mini"
) -> str:
    """
    LLM을 사용하여 사용자 질문을 간결한 차트 제목으로 요약합니다.

    Args:
        user_query: 원본 사용자 질문
        chart_type: 결정된 차트 타입
        columns: 데이터 컬럼 목록
        llm_model: 사용할 LLM 모델

    Returns:
        str: 20자 이내의 간결한 차트 제목
    """
    safe_print(f"[VIZ-TITLE] Input query: '{user_query}' (len={len(user_query)})")

    # 질문이 이미 충분히 짧으면 그대로 사용
    if len(user_query) <= 25:
        safe_print(f"[VIZ-TITLE] Query is short enough, using as-is")
        return user_query

    try:
        settings = get_settings()
        llm = ChatOpenAI(
            model=llm_model,
            temperature=0,
            api_key=settings.openai_api_key,
        )

        prompt = f"""다음 데이터 분석 요청에 대한 간결한 차트 제목을 생성하세요.

요청: {user_query}
차트 유형: {chart_type}
데이터 컬럼: {', '.join(columns[:5])}

규칙:
- 20자 이내로 작성
- 핵심 키워드만 포함
- 기간이 있으면 간략히 표시 (예: 2024년 1월~6월 → 2024 상반기)
- "보여줘", "알려줘", "해줘" 등 요청 어투 제거
- 따옴표 없이 제목만 출력

제목:"""

        response = await llm.ainvoke([HumanMessage(content=prompt)])
        chart_title = response.content.strip().strip('"').strip("'")

        # 제목이 너무 길면 자르기
        if len(chart_title) > 30:
            chart_title = chart_title[:27] + "..."

        return chart_title

    except Exception as e:
        safe_print(f"[VIZ] Title summarization failed: {e}, using truncated query")
        # 폴백: 간단히 자르기
        if len(user_query) > 25:
            return user_query[:22] + "..."
        return user_query


async def visualize_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    쿼리 결과에 적합한 차트 타입과 설정을 생성합니다.
    LLM을 사용하여 사용자 의도와 데이터 특성을 분석하여 최적의 시각화를 추천합니다.
    """
    update_node_progress(state, NodeType.VISUALIZE, ExecutionStatus.RUNNING,
                         "Creating visualization...")

    result = state.get("query_result", {})
    step_logger = get_step_logger(state)
    user_query = state.get("rewritten_query") or state.get("user_query", "")
    llm_model = state.get("llm_model") or "gpt-4o-mini"  # Handle None value

    # 컬럼 이름 추출 (dict 또는 string 형태 모두 처리)
    columns_raw = result.get("columns", [])
    columns = [c["name"] if isinstance(c, dict) else c for c in columns_raw]
    column_types = [c.get("type", "unknown") if isinstance(c, dict) else "unknown" for c in columns_raw]
    data = result.get("data", [])

    # 단계별 로그 시작
    if step_logger:
        step_logger.start_step(
            StepType.CREATE_VISUALIZATION,
            input_data={
                "columns": columns,
                "row_count": len(data),
                "user_query": user_query,
            }
        )

    # 시각화 도구 import
    from app.agents.tools.viz_tools import generate_chart_config

    try:
        # LLM을 사용하여 차트 타입 및 그룹핑 컬럼 추천
        recommendation = await _recommend_chart_with_llm(
            user_query=user_query,
            columns=columns,
            column_types=column_types,
            data=data[:10],  # 샘플 데이터만 전달
            llm_model=llm_model
        )
        chart_type = recommendation["chart_type"]
        group_column = recommendation.get("group_column")
        safe_print(f"[VIZ] LLM recommended chart type: {chart_type}, group_column: {group_column}")

        # 차트 제목 요약 생성 (LLM 사용)
        # 후속 질문의 경우 base_query (원래 질문)를 사용하여 데이터 내용을 반영한 제목 생성
        is_followup = state.get("is_followup_query", False)
        intent_stack_data = state.get("intent_stack", {})
        base_query = intent_stack_data.get("base_query", "") if intent_stack_data else ""

        # 후속 질문이고 base_query가 있으면 그것을 사용, 아니면 현재 질문 사용
        if is_followup and base_query:
            title_source_query = base_query
            safe_print(f"[VIZ-TITLE] Using base_query for title (follow-up query)")
        else:
            title_source_query = state.get("user_query", "Query Results")
            safe_print(f"[VIZ-TITLE] Using user_query for title (new query)")

        title_preview = title_source_query[:50] + "..." if len(title_source_query) > 50 else title_source_query
        safe_print(f"[VIZ-TITLE] Title source: '{title_preview}' (len={len(title_source_query)})")

        chart_title = await _summarize_chart_title(
            user_query=title_source_query,
            chart_type=chart_type,
            columns=columns,
            llm_model=llm_model
        )
        safe_print(f"[VIZ] Chart title: {chart_title}")

        # LLM이 감지한 그룹핑 컬럼을 사용하여 grouping_info 생성
        grouping_info = None
        if group_column:
            grouping_info = {"group_column": group_column}
            safe_print(f"[VIZ] Grouping info from LLM: {grouping_info}")

        chart_config = generate_chart_config(
            chart_type=chart_type,
            columns=columns,
            data=data,
            title=chart_title,
            grouping_info=grouping_info,
        )
        safe_print(f"[VIZ] Chart config generated successfully")

        update_node_progress(state, NodeType.VISUALIZE, ExecutionStatus.COMPLETED,
                             f"Chart type: {chart_type}")

        # 단계별 로그 성공
        if step_logger:
            step_logger.end_step(
                status=StepStatus.SUCCESS,
                output_data={
                    "chart_type": chart_type,
                    "group_column": group_column,
                    "multi_series": group_column is not None,
                    "recommendation_method": "llm",
                },
                details={
                    "columns_analyzed": columns,
                    "data_rows": len(data),
                    "user_query": user_query,
                    "llm_model": llm_model,
                    "grouping_info": grouping_info,
                }
            )

        return {
            "chart_type": chart_type,
            "chart_config": chart_config,
            "current_node": NodeType.RESPONSE_GENERATE,
        }

    except Exception as e:
        # 시각화 실패 시 테이블로 폴백
        safe_print(f"[VIZ] ERROR: {type(e).__name__}: {str(e)}")
        import traceback
        traceback.print_exc()

        update_node_progress(state, NodeType.VISUALIZE, ExecutionStatus.COMPLETED,
                             "Table view (visualization error)")

        # 단계별 로그 (폴백)
        if step_logger:
            step_logger.end_step(
                status=StepStatus.SUCCESS,
                output_data={
                    "chart_type": "table",
                    "fallback": True,
                },
                details={
                    "warning": f"Visualization error: {str(e)}",
                }
            )

        return {
            "chart_type": "table",
            "chart_config": {"type": "table", "columns": columns, "data": data},
            "current_node": NodeType.RESPONSE_GENERATE,
        }


# ============================================================================
# 노드 7: 응답 생성 (Response Generate)
# ============================================================================


async def response_generate_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    사용자에게 보여줄 최종 자연어 응답을 생성합니다.
    """
    update_node_progress(state, NodeType.RESPONSE_GENERATE, ExecutionStatus.RUNNING,
                         "Generating response...")

    step_logger = get_step_logger(state)

    # 단계별 로그 시작
    if step_logger:
        step_logger.start_step(
            StepType.GENERATE_RESPONSE,
            input_data={
                "user_query": state["user_query"],
                "row_count": state.get("query_result", {}).get("row_count", 0),
            }
        )

    settings = get_settings()

    # state에서 모델 선택 확인 (없으면 settings 기본값 사용)
    model_name = state.get("llm_model") or settings.llm_model

    # 프롬프트 서비스에서 동적 프롬프트 로드 (target_id로 target-specific prompt 사용)
    target_id = state.get("target_id")
    prompt_service = get_prompt_service(target_id=target_id)
    prompt_data = await prompt_service.get_prompt("response_generation")
    temperature = prompt_data.temperature if prompt_data else 0.3

    llm = ChatOpenAI(
        model=model_name,
        api_key=settings.openai_api_key,
        temperature=temperature,
    )

    user_query = state["user_query"]
    result = state.get("query_result", {})
    row_count = result.get("row_count", 0)
    execution_time = state.get("execution_time_ms", 0)
    sample_data = result.get("data", [])[:3]

    # ========================================================================
    # 응답 생성 프롬프트 구성 (동적 프롬프트 사용)
    # ========================================================================
    prompt_template = prompt_data.content if prompt_data else """Generate a brief, friendly response summarizing these query results.

User Question: {user_query}
Results: {row_count} rows returned in {execution_time}ms
Sample: {sample_data}

Keep it concise (2-3 sentences). Mention key insights from the data.
"""

    # 변수 치환
    prompt = prompt_template.format(
        user_query=user_query,
        row_count=row_count,
        execution_time=execution_time,
        sample_data=sample_data,
    )

    try:
        response = await llm.ainvoke([HumanMessage(content=prompt)])
        final_response = response.content

        update_node_progress(state, NodeType.RESPONSE_GENERATE, ExecutionStatus.COMPLETED,
                             "Done")

        # 단계별 로그 성공
        if step_logger:
            step_logger.end_step(
                status=StepStatus.SUCCESS,
                output_data={
                    "response_length": len(final_response),
                    "response_preview": final_response[:200] if len(final_response) > 200 else final_response,
                },
                details={
                    "model": model_name,
                    "temperature": temperature,
                }
            )

        return {
            "final_response": final_response,
        }

    except Exception as e:
        # LLM 실패 시 기본 응답 반환
        update_node_progress(state, NodeType.RESPONSE_GENERATE, ExecutionStatus.COMPLETED,
                             "Done")

        # 단계별 로그 (폴백)
        if step_logger:
            step_logger.end_step(
                status=StepStatus.SUCCESS,
                output_data={
                    "fallback": True,
                },
                details={
                    "warning": f"Response generation error: {str(e)}",
                }
            )

        return {
            "final_response": f"Query completed. Found {row_count} results.",
        }


# ============================================================================
# 노드 8: 에러 핸들러 (Error Handler)
# ============================================================================


async def error_handler_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    에러 발생 시 LLM이 분석하여 최적의 재시도 전략을 결정합니다.

    이 노드는 워크플로우의 다른 노드에서 에러가 발생했을 때
    호출되어 LLM이 에러를 분석하고 다음 행동을 결정합니다.

    LLM 분석 결과에 따른 액션:
    ------------------------
    - SEARCH_SCHEMA: 테이블/컬럼 누락 → 스키마 재검색
    - RETRY_SQL: SQL 문법/로직 문제 → 에러 컨텍스트로 재생성
    - GIVE_UP: 재시도 불가능한 에러 → 사용자에게 에러 응답

    입력 상태:
    ----------
    - error / execution_error: 발생한 에러 메시지
    - error_type: 에러 유형 ("execution_error" 등)
    - failed_sql: 실패한 SQL (실행 에러 시)
    - schema_context: 현재 스키마 컨텍스트
    - should_retry: 재시도 가능 플래그
    - retry_count: 현재 재시도 횟수
    - max_retries: 최대 재시도 횟수

    출력 상태 (RETRY_SQL):
    --------------------
    - retry_count: 증가된 재시도 횟수
    - should_retry: True
    - error_type: "execution_error" 유지
    - llm_error_analysis: LLM 분석 결과
    - current_node: QUERY_GENERATE

    출력 상태 (SEARCH_SCHEMA):
    ------------------------
    - retry_count: 증가된 재시도 횟수
    - should_retry: True
    - additional_search_hint: LLM이 제안한 추가 검색 키워드
    - current_node: SCHEMA_SEARCH

    출력 상태 (GIVE_UP):
    ------------------
    - final_response: 에러 메시지를 포함한 사용자 응답
    - execution_success: False
    """
    error = state.get("error") or state.get("execution_error", "Unknown error")
    error_type = state.get("error_type", "unknown")
    retry_count = state.get("retry_count", 0)
    max_retries = state.get("max_retries", 3)
    failed_sql = state.get("failed_sql", "")
    schema_context = state.get("schema_context", "")
    user_query = state.get("user_query", "")

    safe_print(f"[ERROR_HANDLER] Error type: {error_type}, Retry: {retry_count}/{max_retries}")
    safe_print(f"[ERROR_HANDLER] Error message: {str(error)[:200]}")

    # ========================================================================
    # 재시도 가능 여부 확인 (retry_count만 체크, should_retry는 LLM이 결정)
    # ========================================================================
    if retry_count >= max_retries:
        safe_print(f"[ERROR_HANDLER] Max retries ({max_retries}) reached. Generating error response.")
        return {
            "final_response": f"쿼리 실행 중 오류가 발생했습니다: {error}",
            "execution_success": False,
            "should_retry": False,
        }

    # ========================================================================
    # LLM을 사용하여 에러 분석 및 다음 액션 결정
    # ========================================================================
    settings = get_settings()
    model_name = state.get("llm_model") or settings.llm_model

    llm = ChatOpenAI(
        model=model_name,
        api_key=settings.openai_api_key,
        temperature=0.0,
    )

    analysis_prompt = f"""You are a database error analyst. Analyze the following SQL execution error and decide the best recovery action.

## Error Information
**User Query:** {user_query}
**Failed SQL:**
```sql
{failed_sql}
```
**Error Message:** {error}

## Available Schema (currently loaded):
{schema_context[:3000]}...

## Your Task
Analyze the error and respond with EXACTLY ONE of these actions:

1. **RETRY_SQL** - Use this when (MOST COMMON - prefer this option):
   - "column does not exist" errors → Check the schema above, find the correct column name or remove the column if not needed
   - SQL syntax error that can be fixed with the current schema
   - Wrong column name/alias/typo → Fix using the schema above
   - Missing GROUP BY clause
   - Type casting issues
   - Aggregation errors
   - A filter condition uses a non-existent column (e.g., is_active) → Simply remove that WHERE condition
   - The error can be fixed by modifying the SQL without needing more schema information

2. **SEARCH_SCHEMA** - Use this ONLY when:
   - "relation does not exist" or "table not found" errors → Need to find the correct table
   - The user query explicitly requires data that is NOT in the current schema
   - We need to JOIN with additional tables that aren't loaded yet
   - The required information definitely exists but in a different table we haven't searched

3. **GIVE_UP** - Use this when:
   - The error indicates a fundamental problem that can't be fixed
   - Permission denied errors
   - Connection errors
   - The user query is asking for data that clearly doesn't exist in the database

## Important Decision Guidelines:
- If "column X does not exist" and column X is NOT essential to answer the user's question (like is_active, created_at filters) → **RETRY_SQL** (remove the column)
- If "column X does not exist" and the correct column name exists in the schema → **RETRY_SQL** (fix the column name)
- Only use SEARCH_SCHEMA when you truly need more tables/columns not in the current schema

## Response Format (JSON only, no markdown):
{{"action": "RETRY_SQL" or "SEARCH_SCHEMA" or "GIVE_UP", "reason": "Brief explanation", "hint": "For SEARCH_SCHEMA: keywords to search, For RETRY_SQL: what to fix"}}
"""

    try:
        messages = [HumanMessage(content=analysis_prompt)]
        response = await llm.ainvoke(messages)

        # JSON 파싱
        import json
        response_text = response.content.strip()
        # 마크다운 코드 블록 제거
        if "```json" in response_text:
            response_text = response_text.split("```json")[1].split("```")[0]
        elif "```" in response_text:
            response_text = response_text.split("```")[1].split("```")[0]

        analysis = json.loads(response_text.strip())
        action = analysis.get("action", "RETRY_SQL")
        reason = analysis.get("reason", "")
        hint = analysis.get("hint", "")

        safe_print(f"[ERROR_HANDLER] LLM Analysis: action={action}, reason={reason}")

        # ====================================================================
        # RETRY_SQL: 기존 스키마로 SQL만 재생성
        # ====================================================================
        if action == "RETRY_SQL":
            safe_print(f"[ERROR_HANDLER] LLM decided: RETRY_SQL - {reason}")
            return {
                "retry_count": retry_count + 1,
                "should_retry": True,
                "error_type": "execution_error",
                "execution_error": error,  # 에러 메시지 전달 (query_generate_node에서 사용)
                "failed_sql": failed_sql,  # 실패한 SQL 전달 (query_generate_node에서 수정 참고)
                "llm_error_analysis": f"[LLM 분석] {reason}. 수정 힌트: {hint}",
                "current_node": NodeType.QUERY_GENERATE,
            }

        # ====================================================================
        # SEARCH_SCHEMA: 스키마 재검색 후 다시 시도
        # ====================================================================
        elif action == "SEARCH_SCHEMA":
            safe_print(f"[ERROR_HANDLER] LLM decided: SEARCH_SCHEMA - {reason}, hint: {hint}")
            return {
                "retry_count": retry_count + 1,
                "error": None,
                "error_type": None,
                "execution_error": None,
                "failed_sql": None,
                "should_retry": True,
                "additional_search_hint": hint,  # 스키마 검색에 힌트 전달
                "llm_error_analysis": f"[LLM 분석] {reason}. 추가 검색: {hint}",
                "current_node": NodeType.SCHEMA_SEARCH,
            }

        # ====================================================================
        # GIVE_UP: 재시도 불가
        # ====================================================================
        else:
            safe_print(f"[ERROR_HANDLER] LLM decided: GIVE_UP - {reason}")
            return {
                "final_response": f"쿼리 실행 중 오류가 발생했습니다: {error}\n\n[분석] {reason}",
                "execution_success": False,
                "should_retry": False,
            }

    except Exception as e:
        # LLM 분석 실패 시 기존 로직으로 폴백
        safe_print(f"[ERROR_HANDLER] LLM analysis failed: {e}, falling back to default logic")

        if error_type == "execution_error":
            return {
                "retry_count": retry_count + 1,
                "should_retry": True,
                "error_type": "execution_error",
                "execution_error": error,  # 에러 메시지 전달
                "failed_sql": failed_sql,  # 실패한 SQL 전달
                "current_node": NodeType.QUERY_GENERATE,
            }
        else:
            return {
                "retry_count": retry_count + 1,
                "error": None,
                "error_type": None,
                "should_retry": True,
                "current_node": NodeType.SCHEMA_SEARCH,
            }
