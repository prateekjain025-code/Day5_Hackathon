"""Six configurable hyperparameters (+ infra settings). Override via env / .env."""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(ROOT / ".env"), extra="ignore")

    # --- 6 hyperparameters -------------------------------------------------
    chunk_size: int = 500            # 1. semantic chunk size (tokens)
    chunk_overlap: int = 50          # 1. overlap (tokens)
    max_hops: int = 2                # 2. graph traversal radius (1-3), SRE throttles to 1
    prune_top_k: int = 15            # 3. top-K weighted triples kept per seed entity
    rrf_k: int = 60                  # 4. RRF smoothing constant
    synthesis_temp: float = 0.0      # 5. deterministic clinical synthesis
    extraction_temp: float = 0.1     # 5. triple extraction
    cache_cosine_threshold: float = 0.94  # 6. semantic cache threshold

    # --- models ------------------------------------------------------------
    anthropic_api_key: str = ""
    synthesis_model: str = "claude-sonnet-5-5"
    fallback_model: str = "claude-haiku-5-5"
    embedding_model: str = "BAAI/bge-base-en-v1.5"

    # --- infra -------------------------------------------------------------
    redis_url: str = "redis://localhost:6379"
    hospital_tenant_id: str = "demo-hospital"
    use_mcp: bool = True
    mcp_timeout_s: float = 5.0
    azure_storage_connection_string: str = ""
    cosmos_endpoint: str = ""
    cosmos_key: str = ""
    data_dir: str = str(ROOT / "data")

    # --- SRE thresholds ----------------------------------------------------
    p95_threshold_ms: float = 2500.0
    sre_window: int = 50
    breaker_error_rate: float = 0.5
    breaker_cooldown_s: float = 10.0
    max_inflight: int = 64


settings = Settings()

HYPERPARAMETER_KEYS = [
    "chunk_size", "chunk_overlap", "max_hops", "prune_top_k", "rrf_k",
    "synthesis_temp", "extraction_temp", "cache_cosine_threshold",
]


def hyperparameters() -> dict:
    return {k: getattr(settings, k) for k in HYPERPARAMETER_KEYS}
