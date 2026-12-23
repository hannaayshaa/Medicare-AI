from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import get_optional_user
from app.models.medical_record import ChatbotConversation
from app.models.user import User
from app.schemas.advanced import ChatbotMessageResponse, ChatbotQueryRequest
from app.services.ai_service import handle_chat_query

router = APIRouter(prefix="/api/chatbot", tags=["AI Healthcare Assistant"])


@router.post("/message", response_model=ChatbotMessageResponse)
async def api_chatbot_message(
    payload: ChatbotQueryRequest,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    return await handle_chat_query(
        db,
        message=payload.message,
        session_id=payload.session_id,
        hospital_id=payload.hospital_id,
        current_user=current_user,
    )


@router.get("/history/{session_id}")
def api_chatbot_history(
    session_id: str,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    conv = (
        db.query(ChatbotConversation)
        .filter(ChatbotConversation.session_id == session_id)
        .first()
    )
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    if conv.user_id is not None and (not current_user or current_user.id != conv.user_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")

    return {
        "session_id": conv.session_id,
        "messages": [
            {
                "id": m.id,
                "sender": m.sender,
                "message_text": m.message_text,
                "structured_payload": m.structured_payload,
                "provider_used": m.provider_used,
                "created_at": m.created_at,
            }
            for m in conv.messages
        ],
    }
