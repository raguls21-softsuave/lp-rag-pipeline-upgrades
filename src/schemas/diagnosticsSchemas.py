from pydantic import BaseModel, Field


class RetrievalOptions(BaseModel):
    mode: str | None = None
    top_k: int | None = Field(default=None, ge=1, le=100)
    min_score: float | None = None
    source: str | None = None
    query_rewrite: bool | None = None
    hyde: bool | None = None
    rerank: bool | None = None
    mmr: bool | None = None


class InspectionRequest(RetrievalOptions):
    question: str = Field(min_length=1, max_length=2000)
    include_answer: bool = True


class EvaluationRequest(BaseModel):
    cases: list[dict] = Field(min_length=1)
    top_k: int = Field(default=5, ge=1, le=100)
    before_mode: str = "vector"
    after_mode: str = "hybrid"
    options: RetrievalOptions = Field(default_factory=RetrievalOptions)
