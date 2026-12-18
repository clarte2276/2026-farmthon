"""Keep tests independent of the local database and external credentials."""

import os

os.environ.update(
    DATABASE_URL="sqlite+aiosqlite:///:memory:",
    OPENROUTER_API_KEY="",
    LANGSMITH_TRACING="false",
    LANGCHAIN_TRACING_V2="false",
)
