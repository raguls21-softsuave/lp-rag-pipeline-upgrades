from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional, List

class Settings(BaseSettings):

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    OpenAI_api: Optional[str] = None
    OpenAI_Model: str = "gpt-4o-mini"

    HF_API_KEY: Optional[str] = None
    DEFAULT_EMBEDDING_MODEL: str = "sentence-transformers/all-mpnet-base-v2"
    RERANKER_DEFAULT_MODEL: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    # LLM failover as a comma-separated list e.g. 'openai,huggingface'
    LLM_FAILOVER: Optional[str] = None

    class Config:
        env_file = ".env"