"""LangSmith 트레이싱 유틸리티.

Deep Agent V3의 LLM 호출을 모니터링하고 개선 기회를 식별하기 위한 유틸리티.

Features:
- LangSmith 환경변수 설정
- 트레이싱 콜백 생성
- 트레이싱이 적용된 LLM 인스턴스 생성
"""

import os
from typing import Any, Dict, List, Optional

from langchain_core.callbacks import BaseCallbackHandler
from langchain_openai import ChatOpenAI


def setup_langsmith_tracing() -> bool:
    """애플리케이션 시작 시 LangSmith 트레이싱 설정.

    Returns:
        bool: 트레이싱 활성화 여부
    """
    from app.config import get_settings

    settings = get_settings()

    if not settings.langsmith_enable_tracing:
        return False

    if not settings.langsmith_api_key:
        print("[LANGSMITH] Warning: tracing enabled but API key not set")
        return False

    # LangChain 환경변수 설정
    os.environ["LANGCHAIN_TRACING_V2"] = "true"
    os.environ["LANGCHAIN_API_KEY"] = settings.langsmith_api_key
    os.environ["LANGCHAIN_PROJECT"] = settings.langsmith_project

    if settings.langsmith_endpoint:
        os.environ["LANGCHAIN_ENDPOINT"] = settings.langsmith_endpoint

    print(f"[LANGSMITH] Tracing enabled for project: {settings.langsmith_project}")
    return True


def get_langsmith_callbacks(
    tags: Optional[List[str]] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> List[BaseCallbackHandler]:
    """LangSmith 콜백 핸들러 목록 생성.

    Args:
        tags: 트레이스에 추가할 태그 목록
        metadata: 트레이스에 추가할 메타데이터

    Returns:
        List[BaseCallbackHandler]: 콜백 핸들러 목록 (비활성화 시 빈 리스트)
    """
    from app.config import get_settings

    settings = get_settings()

    if not settings.langsmith_enable_tracing or not settings.langsmith_api_key:
        return []

    try:
        from langchain_core.tracers import LangChainTracer

        tracer = LangChainTracer(
            project_name=settings.langsmith_project,
            tags=tags or [],
        )
        # metadata는 run_name 또는 다른 방식으로 전달
        return [tracer]
    except ImportError:
        print("[LANGSMITH] Warning: LangChainTracer not available")
        return []
    except Exception as e:
        print(f"[LANGSMITH] Error creating tracer: {e}")
        return []


def create_traced_llm(
    model: Optional[str] = None,
    temperature: float = 0,
    node_name: str = "unknown",
    tags: Optional[List[str]] = None,
    metadata: Optional[Dict[str, Any]] = None,
    **kwargs,
) -> ChatOpenAI:
    """트레이싱이 적용된 ChatOpenAI 인스턴스 생성.

    Args:
        model: LLM 모델명 (None이면 설정에서 가져옴)
        temperature: 샘플링 온도
        node_name: 노드 이름 (트레이싱 태그용)
        tags: 추가 태그
        metadata: 추가 메타데이터
        **kwargs: ChatOpenAI에 전달할 추가 인자

    Returns:
        ChatOpenAI: 트레이싱이 적용된 LLM 인스턴스
    """
    from app.config import get_settings

    settings = get_settings()
    model = model or settings.llm_model

    # 태그 구성
    all_tags = ["deep-agent-v3", node_name]
    if tags:
        all_tags.extend(tags)

    # 콜백 생성
    callbacks = get_langsmith_callbacks(
        tags=all_tags,
        metadata=metadata or {"node": node_name, "model": model},
    )

    return ChatOpenAI(
        model=model,
        temperature=temperature,
        api_key=settings.openai_api_key,
        callbacks=callbacks if callbacks else None,
        **kwargs,
    )


def trace_run_name(node_name: str, session_id: Optional[str] = None) -> str:
    """트레이싱 run 이름 생성.

    Args:
        node_name: 노드 이름
        session_id: 세션 ID

    Returns:
        str: run 이름
    """
    if session_id:
        return f"{node_name}:{session_id[:8]}"
    return node_name
