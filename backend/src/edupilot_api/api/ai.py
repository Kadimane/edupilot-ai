"""School-scoped AI assistant routes."""

import logging
from time import perf_counter
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status

from edupilot_api.ai import AIProvider, AIProviderError
from edupilot_api.dependencies import AISchoolContext, require_ai_school_context
from edupilot_api.schemas import AIChatRequest, AIChatResponse
from edupilot_api.services.ai_assistant import answer_question

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/schools/{school_id}/ai", tags=["AI assistant"])


@router.post("/chat", response_model=AIChatResponse)
async def chat(
    school_id: UUID,
    request: AIChatRequest,
    http_request: Request,
    context: AISchoolContext = Depends(require_ai_school_context),
) -> AIChatResponse:
    started_at = perf_counter()
    provider: AIProvider | None = getattr(http_request.app.state, "ai_provider", None)
    if provider is None:
        logger.warning(
            "AI assistant request failed",
            extra={
                "assistant_duration_ms": (perf_counter() - started_at) * 1000,
                "outcome": "error",
                "error_type": "AIProviderNotConfigured",
            },
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "AI assistant is not configured; set AI_PROVIDER=openai and provide AI_API_KEY"
            ),
        )
    try:
        message = await answer_question(
            provider,
            http_request.app.state.session_factory,
            context.school_id,
            context.user_id,
            request,
        )
    except AIProviderError as error:
        logger.warning(
            "AI assistant request failed",
            extra={
                "model": provider.model,
                "assistant_duration_ms": (perf_counter() - started_at) * 1000,
                "outcome": "error",
                "error_type": type(error).__name__,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI assistant is temporarily unavailable",
        ) from error
    logger.info(
        "AI assistant request completed",
        extra={
            "model": provider.model,
            "assistant_duration_ms": (perf_counter() - started_at) * 1000,
            "outcome": "success",
        },
    )
    return AIChatResponse(message=message, model=provider.model)
