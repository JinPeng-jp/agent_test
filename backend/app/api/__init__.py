from fastapi import APIRouter

from app.api import chat, documents, sessions

api_router = APIRouter()
api_router.include_router(sessions.router, prefix="/sessions", tags=["sessions"])
api_router.include_router(documents.router, prefix="/sessions", tags=["documents"])
api_router.include_router(chat.router, prefix="/chat", tags=["chat"])
