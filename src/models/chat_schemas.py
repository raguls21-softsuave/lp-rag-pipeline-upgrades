from pydantic import BaseModel, Field
from typing import Optional

class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=250)
    hybrid: Optional[bool] = False
    rerank: Optional[bool] = False
    embedding_model: Optional[str] = None
    top_k: Optional[int] = 5
    rerank_model: Optional[str] = None

class ChatResponse(BaseModel):
    question: str
    answer: str
    sources: Optional[list] = None