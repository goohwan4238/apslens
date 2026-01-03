"""FastAPI application entry point."""

import sys
import io
from contextlib import asynccontextmanager

# ============================================================================
# Windows cp949 인코딩 문제 해결 (가장 먼저 실행)
# ============================================================================
# Windows 콘솔은 기본적으로 cp949 인코딩을 사용하는데, LLM 라이브러리들이
# 이모지(✅, 🔴 등)를 출력할 때 UnicodeEncodeError가 발생합니다.
# stdout/stderr를 UTF-8로 래핑하여 이 문제를 해결합니다.

def setup_utf8_output():
    """stdout/stderr를 UTF-8로 설정합니다."""
    # 이미 TextIOWrapper인 경우 버퍼에 접근하여 재래핑
    if hasattr(sys.stdout, 'buffer'):
        sys.stdout = io.TextIOWrapper(
            sys.stdout.buffer,
            encoding='utf-8',
            errors='replace',
            line_buffering=True
        )
    if hasattr(sys.stderr, 'buffer'):
        sys.stderr = io.TextIOWrapper(
            sys.stderr.buffer,
            encoding='utf-8',
            errors='replace',
            line_buffering=True
        )

# 모든 import 전에 UTF-8 설정
setup_utf8_output()

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import chat, schema, query, health, feedback, prompts, logs, keyword_mappings, targets, standard_columns, domain_knowledge, deep_chat, deep_chat_v4
from app.config import get_settings
from app.services.database import init_db, close_db
from app.services.vector_store import init_vector_store, VectorStoreService
from app.services.prompt_service import get_prompt_service
from app.services.keyword_mapping_service import get_keyword_mapping_service
from app.services.schema_description_service import get_schema_description_service
from app.services.schema_sync import SchemaExtractor
from app.services.fk_relationship_service import get_fk_relationships
from app.utils.langsmith_utils import setup_langsmith_tracing


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager."""
    settings = get_settings()

    # LangSmith 트레이싱 설정
    if setup_langsmith_tracing():
        print("LangSmith tracing enabled")

    # Startup
    print(f"Starting APSLens in {settings.app_env} mode...")
    await init_db()
    await init_vector_store()

    # Initialize default prompts
    prompt_service = get_prompt_service()
    await prompt_service.initialize_default_prompts()

    # Initialize keyword mapping cache
    keyword_service = get_keyword_mapping_service()
    await keyword_service.ensure_cache_loaded()

    # Initialize schema description cache
    schema_desc_service = get_schema_description_service()
    await schema_desc_service.ensure_cache_loaded()

    # Auto-sync schema to vector store (needed for in-memory ChromaDB)
    try:
        extractor = SchemaExtractor()
        tables = await extractor.extract_all_tables()

        # Get user descriptions for vectorization
        user_descriptions = await schema_desc_service.get_descriptions_for_vectorization()

        vector_store = VectorStoreService()
        count = await vector_store.store_schema(tables, user_descriptions)
        print(f"Schema synced: {count} tables loaded to vector store (with {len(user_descriptions)} user descriptions)")
    except Exception as e:
        print(f"Warning: Schema sync failed: {e}")

    # Initialize FK relationship cache
    try:
        fk_rels = await get_fk_relationships()
        fk_count = sum(len(fks) for fks in fk_rels.values())
        print(f"FK relationships loaded: {fk_count} relationships for {len(fk_rels)} tables")
    except Exception as e:
        print(f"Warning: FK relationship cache failed: {e}")

    print("APSLens started successfully!")

    yield

    # Shutdown
    print("Shutting down APSLens...")
    await close_db()
    print("APSLens shutdown complete.")


def create_app() -> FastAPI:
    """Create and configure FastAPI application."""
    settings = get_settings()

    app = FastAPI(
        title="APSLens",
        description="Natural Language to SQL Query System with LangGraph",
        version="0.1.0",
        lifespan=lifespan,
    )

    # CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Include routers
    app.include_router(health.router, tags=["Health"])
    app.include_router(chat.router, prefix="/api", tags=["Chat"])
    app.include_router(schema.router, prefix="/api", tags=["Schema"])
    app.include_router(query.router, prefix="/api", tags=["Query"])
    app.include_router(feedback.router, prefix="/api", tags=["Feedback"])
    app.include_router(prompts.router, tags=["Prompts"])
    app.include_router(keyword_mappings.router, tags=["Keyword Mappings"])
    app.include_router(logs.router, tags=["Logs"])
    app.include_router(targets.router, tags=["Targets"])
    app.include_router(standard_columns.router, tags=["Standard Columns"])
    app.include_router(domain_knowledge.router, tags=["Domain Knowledge"])
    app.include_router(deep_chat.router, tags=["Deep Chat"])
    app.include_router(deep_chat_v4.router, tags=["Deep Chat V4"])

    # ========================================================================
    # 전역 예외 핸들러
    # ========================================================================
    # UnicodeEncodeError를 포함한 모든 예외를 안전하게 처리합니다.

    @app.exception_handler(UnicodeEncodeError)
    async def unicode_encode_error_handler(request: Request, exc: UnicodeEncodeError):
        """Windows cp949 인코딩 에러 처리."""
        # 에러 메시지 자체도 안전하게 처리
        try:
            safe_msg = f"Encoding error at position {exc.start}: character cannot be encoded"
        except Exception:
            safe_msg = "Encoding error occurred"
        return JSONResponse(
            status_code=500,
            content={"detail": safe_msg}
        )

    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        """모든 예외를 안전하게 처리."""
        try:
            # 먼저 예외 타입 확인
            if isinstance(exc, UnicodeEncodeError):
                safe_msg = f"Encoding error at position {exc.start}"
            else:
                error_msg = str(exc)
                # ASCII로 인코딩 가능한 문자만 유지
                safe_msg = error_msg.encode('ascii', errors='replace').decode('ascii')
        except Exception:
            safe_msg = "An unexpected error occurred"
        return JSONResponse(
            status_code=500,
            content={"detail": safe_msg}
        )

    return app


app = create_app()
