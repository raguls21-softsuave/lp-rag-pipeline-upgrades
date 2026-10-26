from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"


class Settings(BaseSettings):
    # The defaults keep local retrieval usable even when only the optional
    # generation key is omitted from a development environment.
    GROQ_API_KEY: str = ""
    MODEL_NAME: str = "openai/gpt-oss-120b"
    EMBEDDING_MODEL: str = "BAAI/bge-small-en-v1.5"
    QDRANT_PATH: str = ".qdrant"
    COLLECTION_NAME: str = "legal_contracts"
    TOP_K: int = 5
    MIN_SCORE: float = 0.60
    RETRIEVAL_MODE: str = "vector"
    ENABLE_QUERY_REWRITE: bool = False
    ENABLE_HYDE: bool = False
    ENABLE_RERANK: bool = False
    ENABLE_MMR: bool = False
    MMR_LAMBDA: float = 0.70
    RRF_K: int = 60
    RETRIEVAL_CANDIDATES: int = 20

    # Optional: send every ask() to Langfuse Cloud for trace viewing.
    # Leave blank to disable - nothing is sent, nothing breaks.
    LANGFUSE_PUBLIC_KEY: str = ""
    LANGFUSE_SECRET_KEY: str = ""
    LANGFUSE_HOST: str = "https://cloud.langfuse.com"

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore"
    )


settings = Settings()
