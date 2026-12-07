"""Saari settings environment variables se aati hain (koi paid service nahi)."""
import os


class Settings:
    # rules  -> sirf deterministic regex/table rules (LLM ke baghair)
    # llm    -> sirf local LLM (Ollama)
    # auto   -> pehle rules, jo fields na milein unke liye LLM (agar Ollama chal raha ho)
    extractor_mode: str = os.getenv("EXTRACTOR_MODE", "auto")
    ollama_url: str = os.getenv("OLLAMA_URL", "http://localhost:11434")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "qwen2.5:3b-instruct")
    llm_timeout: float = float(os.getenv("LLM_TIMEOUT", "180"))
    llm_num_ctx: int = int(os.getenv("LLM_NUM_CTX", "16384"))
    llm_max_chars: int = int(os.getenv("LLM_MAX_CHARS", "20000"))
    max_retries: int = int(os.getenv("MAX_RETRIES", "2"))

    # PDF
    max_pages: int = int(os.getenv("MAX_PAGES", "200"))
    max_upload_mb: int = int(os.getenv("MAX_UPLOAD_MB", "25"))
    period_column: int = int(os.getenv("PERIOD_COLUMN", "0"))  # 0 = pehla numeric column (latest period)

    # Math validators ki tolerance (rounding ke liye)
    tol_abs: float = float(os.getenv("MATH_TOLERANCE_ABS", "1.0"))
    tol_rel: float = float(os.getenv("MATH_TOLERANCE_REL", "0.0001"))

    data_dir: str = os.getenv("DATA_DIR", "./data")


settings = Settings()
