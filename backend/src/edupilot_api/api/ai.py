"""School-scoped AI assistant routes."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from edupilot_api.ai import AIProvider, AIProviderError
from edupilot_api.database import get_database_session
from edupilot_api.dependencies import require_school_membership
from edupilot_api.models import SchoolMembership
from edupilot_api.schemas import AIChatRequest, AIChatResponse
from edupilot_api.services.ai_assistant import answer_question

router = APIRouter(prefix="/schools/{school_id}/ai", tags=["AI assistant"])


@router.post("/chat", response_model=AIChatResponse)
async def chat(
    school_id: UUID,
    request: AIChatRequest,
    http_request: Request,
    membership: SchoolMembership = Depends(require_school_membership),
    session: Session = Depends(get_database_session),
) -> AIChatResponse:
    provider: AIProvider | None = getattr(http_request.app.state, "ai_provider", None)
    if provider is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "AI assistant is not configured; set AI_PROVIDER=openai and provide AI_API_KEY"
            ),
        )
    try:
        message = await answer_question(
            provider,
            session,
            school_id,
            membership.user_id,
            request,
        )
    except AIProviderError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI assistant is temporarily unavailable",
        ) from error
    return AIChatResponse(message=message, model=provider.model)
