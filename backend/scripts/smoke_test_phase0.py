"""Phase 0 smoke test: validates configuration and tests free LLM structured output."""

import sys
from pathlib import Path

from pydantic import BaseModel, Field

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402
from app.llm import get_llm_status, invoke_structured  # noqa: E402


class HiringIntakeSummary(BaseModel):
    """Sample structured output representing Phase 1 Hiring Request parsing."""

    role_title: str = Field(description="Normalized job title")
    seniority: str = Field(description="Junior, Mid, Senior, or Lead")
    must_have_skills: list[str] = Field(description="Top 3-5 required technical skills")
    recommended_min_applicants: int = Field(description="Target qualified applicant threshold")


def main() -> int:
    settings = get_settings()
    status = get_llm_status()

    print("=== Phase 0 Environment Check ===")
    print(f"App: {settings.app_name}")
    print(f"Database target: {settings.masked_database_url()}")
    print(f"Primary LLM: {status['primary_provider']} ({status['providers'][status['primary_provider']]['model']})")
    print(f"Fallback LLM: {status['fallback_provider']}")

    configured = [
        name for name, info in status["providers"].items() if info["configured"]
    ]
    if not configured:
        print("\n[INFO] No live API keys found in .env yet.")
        print("Copy .env.example to .env and add your free GOOGLE_API_KEY and/or GROQ_API_KEY to run the live LLM test.")
        return 0

    system_prompt = (
        "You are an HR Intake Strategist agent. Convert raw hiring requests into structured intake summaries."
    )
    user_prompt = (
        "We urgently need a mid-level Python backend engineer with FastAPI, PostgreSQL, and LangGraph experience."
    )

    failed = False
    for provider in configured:
        print(f"\nTesting live structured output on provider='{provider}'...")
        try:
            result, used = invoke_structured(
                schema=HiringIntakeSummary,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                provider=provider,
            )
            print(f"[OK] Provider '{used}' returned valid structured output:")
            print(result.model_dump_json(indent=2))
        except Exception as exc:  # noqa: BLE001
            failed = True
            print(f"[ERROR] Provider '{provider}' failed: {exc}")
            if provider == "groq":
                try:
                    from groq import Groq

                    models = [m.id for m in Groq(api_key=settings.groq_api_key).models.list().data]
                    print("Active Groq models on your API key:")
                    for m in sorted(models):
                        print(f"  - {m}")
                    print("Set GROQ_MODEL in .env to one of the chat models above (e.g. openai/gpt-oss-20b, openai/gpt-oss-120b, or qwen/qwen3.8-27b).")
                except Exception as list_exc:  # noqa: BLE001
                    print(f"(Could not list Groq models: {list_exc})")

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
