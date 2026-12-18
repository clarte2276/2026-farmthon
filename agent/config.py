"""OpenRouter LLM factory and LangSmith observability configuration."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, Optional

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from openai import OpenAI

from agent.llm_quota import reserve_openrouter_call

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

DEFAULT_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_OPENROUTER_MODEL = "openai/gpt-4o-mini"

_PLACEHOLDER_PREFIXES = (
    "sk-or-v1-your-",
    "lsv2_pt_your-",
    "your-",
    "changeme",
)


def resolve_project_path(env_key: str, default_rel: str) -> Path:
    raw = os.getenv(env_key, default_rel)
    p = Path(raw)
    return p if p.is_absolute() else (ROOT_DIR / p).resolve()


def _is_placeholder(value: str) -> bool:
    v = value.strip()
    if not v:
        return True
    return any(v.startswith(prefix) for prefix in _PLACEHOLDER_PREFIXES) or "your-langsmith" in v


def _local_agent_only() -> bool:
    return (os.getenv("PLANABLE_LOCAL_AGENT_ONLY") or "").strip().lower() == "true"


def has_valid_openrouter_key() -> bool:
    return not _local_agent_only() and not _is_placeholder(os.getenv("OPENROUTER_API_KEY") or "")


def get_openrouter_api_key() -> str:
    if _local_agent_only():
        raise RuntimeError("이 서버는 외부 LLM을 호출하지 않도록 설정되어 있습니다.")
    key = (os.getenv("OPENROUTER_API_KEY") or "").strip()
    if _is_placeholder(key):
        raise RuntimeError(
            "OPENROUTER_API_KEY가 설정되지 않았습니다. 프로젝트 루트의 .env 파일에 실제 OpenRouter API 키를 입력해 주세요."
        )
    return key


def get_openrouter_model(reasoning: bool = False) -> str:
    default_model = os.getenv("OPENROUTER_MODEL", DEFAULT_OPENROUTER_MODEL)
    if reasoning:
        return os.getenv("OPENROUTER_REASONING_MODEL") or default_model
    return default_model


def get_openrouter_llm(
    model: Optional[str] = None,
    temperature: float = 0.2,
    streaming: bool = True,
    reasoning: bool = False,
    max_output_tokens: int = 1536,
) -> ChatOpenAI:
    """Create a LangChain ChatOpenAI client routed through OpenRouter."""
    api_key = get_openrouter_api_key()
    base_url = os.getenv("OPENROUTER_BASE_URL", DEFAULT_OPENROUTER_BASE_URL)
    model_id = model or get_openrouter_model(reasoning=reasoning)
    reserve_openrouter_call()
    provider: dict[str, bool | str] = {"data_collection": "deny"}
    if os.getenv("OPENROUTER_REQUIRE_ZDR", "").strip().lower() == "true":
        provider["zdr"] = True

    return ChatOpenAI(
        model=model_id,
        api_key=api_key,
        base_url=base_url,
        temperature=temperature,
        streaming=streaming,
        timeout=40,
        max_retries=0,
        max_tokens=max_output_tokens,
        use_responses_api=False,
        extra_body={"provider": provider},
        default_headers={
            "HTTP-Referer": os.getenv("OPENROUTER_SITE_URL", "http://localhost:5173"),
            "X-Title": os.getenv("OPENROUTER_APP_NAME", "Planable-2026-Farmthon"),
        },
    )


def get_openrouter_openai_client() -> OpenAI:
    """Standalone OpenAI-compatible client pointed at OpenRouter (for direct tests)."""
    return OpenAI(
        api_key=get_openrouter_api_key(),
        base_url=os.getenv("OPENROUTER_BASE_URL", DEFAULT_OPENROUTER_BASE_URL),
        default_headers={
            "HTTP-Referer": os.getenv("OPENROUTER_SITE_URL", "http://localhost:5173"),
            "X-Title": os.getenv("OPENROUTER_APP_NAME", "Planable-2026-Farmthon"),
        },
    )


def get_langsmith_project() -> str:
    return (
        os.getenv("LANGSMITH_PROJECT")
        or os.getenv("LANGCHAIN_PROJECT")
        or "2026-farmthon-planable"
    )


def is_langsmith_enabled() -> bool:
    if _local_agent_only():
        return False
    tracing = (os.getenv("LANGSMITH_TRACING") or os.getenv("LANGCHAIN_TRACING_V2") or "").lower()
    api_key = (os.getenv("LANGSMITH_API_KEY") or os.getenv("LANGCHAIN_API_KEY") or "").strip()
    return tracing == "true" and not _is_placeholder(api_key)


def _configure_langsmith_env() -> None:
    """Disable SDK tracing when key is missing/placeholder to avoid 403 errors & shutdown hangs."""
    if not is_langsmith_enabled():
        os.environ["LANGSMITH_TRACING"] = "false"
        os.environ["LANGCHAIN_TRACING_V2"] = "false"
    else:
        project = get_langsmith_project()
        os.environ.setdefault("LANGSMITH_PROJECT", project)
        os.environ.setdefault("LANGCHAIN_PROJECT", project)


_configure_langsmith_env()


def build_runnable_config(
    session_id: str,
    intent_stage: str,
    sigungu_code: Optional[str] = None,
    disability_code: Optional[str] = None,
) -> Dict[str, Any]:
    """Build LangGraph RunnableConfig with LangSmith thread_id, run_name, tags, and metadata."""
    return {
        "configurable": {"thread_id": session_id},
        "run_name": f"planable_{intent_stage}",
        "tags": ["planable", intent_stage, disability_code or "unknown"],
        "metadata": {
            "session_id": session_id,
            "sigungu_code": sigungu_code,
            "disability_code": disability_code,
            "model": get_openrouter_model(reasoning=(intent_stage == "compose_plans")),
            "langsmith_project": get_langsmith_project(),
            "langsmith_enabled": is_langsmith_enabled(),
        },
    }
