"""API endpoints for prompt management."""

import time
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.models.prompt import (
    PromptUpdate,
    PromptResponse,
    PromptListResponse,
    PromptHistoryListResponse,
    PromptTestRequest,
    PromptTestResponse,
    RollbackRequest,
)
from app.services.prompt_service import get_prompt_service

router = APIRouter(prefix="/api/prompts", tags=["prompts"])


@router.get("", response_model=PromptListResponse)
async def list_prompts(
    target_id: Optional[str] = Query(None, description="Target database ID for target-specific prompts"),
    include_inactive: bool = Query(False, description="Include inactive prompts"),
):
    """List prompts with target-specific preference.

    Returns one prompt per key:
    - If target_id is not provided: Returns global prompts only
    - If target_id is provided: Returns target-specific (if exists) or global (as fallback)
    """
    service = get_prompt_service(target_id=target_id)
    prompts = await service.list_prompts(include_inactive=include_inactive)
    return PromptListResponse(prompts=prompts, total=len(prompts))


@router.get("/{key}", response_model=PromptResponse)
async def get_prompt(
    key: str,
    target_id: Optional[str] = Query(None, description="Target database ID for target-specific lookup"),
):
    """Get a prompt by key with target-specific fallback.

    Lookup order:
    1. Target-specific prompt (if target_id is provided)
    2. Global prompt (target_id IS NULL)
    3. Default prompt from default_prompts.py
    """
    service = get_prompt_service(target_id=target_id)
    prompt = await service.get_prompt(key)
    if not prompt:
        raise HTTPException(status_code=404, detail=f"Prompt not found: {key}")
    return prompt


@router.put("/{key}", response_model=PromptResponse)
async def update_prompt(
    key: str,
    update: PromptUpdate,
    target_id: Optional[str] = Query(None, description="Target database ID for target-specific update"),
):
    """Update a prompt and create a new version in history.

    - If target_id is not provided: Updates global prompt
    - If target_id is provided: Updates target-specific prompt (creates if not exists)
    """
    service = get_prompt_service(target_id=target_id)
    prompt = await service.update_prompt(key, update)
    if not prompt:
        raise HTTPException(status_code=404, detail=f"Prompt not found: {key}")
    return prompt


@router.get("/{key}/history", response_model=PromptHistoryListResponse)
async def get_prompt_history(
    key: str,
    target_id: Optional[str] = Query(None, description="Target database ID for target-specific history"),
    limit: int = Query(50, ge=1, le=100, description="Maximum number of entries"),
):
    """Get version history for a prompt."""
    service = get_prompt_service(target_id=target_id)

    # First check if prompt exists
    prompt = await service.get_prompt(key)
    if not prompt:
        raise HTTPException(status_code=404, detail=f"Prompt not found: {key}")

    history = await service.get_prompt_history(key, limit=limit)
    return PromptHistoryListResponse(history=history, total=len(history))


@router.post("/{key}/rollback/{version}", response_model=PromptResponse)
async def rollback_prompt(
    key: str,
    version: int,
    target_id: Optional[str] = Query(None, description="Target database ID for target-specific rollback"),
    request: Optional[RollbackRequest] = None,
):
    """Rollback a prompt to a specific version.

    Creates a new version that is a copy of the target version.
    """
    service = get_prompt_service(target_id=target_id)

    change_reason = request.change_reason if request else None
    changed_by = request.changed_by if request else None

    prompt = await service.rollback_prompt(
        key,
        version,
        change_reason=change_reason,
        changed_by=changed_by,
    )

    if not prompt:
        raise HTTPException(
            status_code=404,
            detail=f"Prompt or version not found: {key} v{version}",
        )

    return prompt


@router.post("/{key}/test", response_model=PromptTestResponse)
async def test_prompt(
    key: str,
    request: PromptTestRequest,
    target_id: Optional[str] = Query(None, description="Target database ID for target-specific test"),
):
    """Test a prompt with sample input.

    Uses the provided prompt_content if specified, otherwise uses the current prompt.
    """
    from langchain_openai import ChatOpenAI
    from langchain_core.messages import HumanMessage
    from app.config import get_settings

    service = get_prompt_service(target_id=target_id)

    # Get prompt
    prompt = await service.get_prompt(key)
    if not prompt:
        raise HTTPException(status_code=404, detail=f"Prompt not found: {key}")

    # Use provided content or current content
    content = request.prompt_content if request.prompt_content else prompt.content
    temperature = request.temperature if request.temperature is not None else prompt.temperature

    # Prepare test input
    test_vars = request.test_input or {}

    # Add default test values for common variables
    default_test_vars = {
        "user_query": request.test_question or "가장 많이 팔린 상품은 무엇인가요?",
        "schema_context": "[Test schema: products(id, name, price), orders(id, product_id, quantity)]",
        "few_shot_examples": "",
        "conversation_section": "",
        "sql": "SELECT * FROM products LIMIT 10",
        "row_count": 10,
        "columns": ["id", "name", "price"],
        "sample_data": [{"id": 1, "name": "Product A", "price": 100}],
        "execution_time": 50,
    }

    # Merge with provided values
    test_vars = {**default_test_vars, **test_vars}

    try:
        # Format the prompt
        formatted_prompt = content.format(**test_vars)
    except KeyError as e:
        return PromptTestResponse(
            success=False,
            error=f"Missing variable in test input: {e}",
        )
    except Exception as e:
        return PromptTestResponse(
            success=False,
            error=f"Prompt formatting error: {str(e)}",
        )

    # Execute the prompt
    settings = get_settings()
    llm = ChatOpenAI(
        api_key=settings.openai_api_key,
        model=settings.llm_model,
        temperature=temperature,
    )

    start_time = time.time()
    try:
        response = await llm.ainvoke([HumanMessage(content=formatted_prompt)])
        execution_time_ms = int((time.time() - start_time) * 1000)

        # Estimate tokens (rough approximation)
        tokens_used = len(formatted_prompt.split()) + len(response.content.split())

        return PromptTestResponse(
            success=True,
            output=response.content,
            tokens_used=tokens_used,
            execution_time_ms=execution_time_ms,
        )
    except Exception as e:
        return PromptTestResponse(
            success=False,
            error=str(e),
            execution_time_ms=int((time.time() - start_time) * 1000),
        )
