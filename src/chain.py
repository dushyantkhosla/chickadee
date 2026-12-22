"""Single FreeLLM provider — OpenAI-compatible gateway with internal pooling.

Usage:
    result = await call_with_fallback(
        system_prompt="...",
        user_prompt="...",
        output_type=MyModel,
        deps=my_deps,                 # optional
        deps_type=MyDeps,             # optional, required if deps is set
        setup=lambda agent: ...,      # optional, for @agent.instructions etc
    )
    if result is None:
        # FreeLLM call failed
"""

import logging
from typing import Any, Callable, Type, TypeVar

from pydantic import BaseModel
from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from src.config import settings

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


def get_model(model_name: str | None = None) -> OpenAIChatModel:
    """Build a FreeLLM model from settings (default: FREELLM_MODEL)."""
    provider = OpenAIProvider(
        base_url=settings.FREELLM_BASE_URL,
        api_key=settings.FREELLM_API_KEY,
    )
    return OpenAIChatModel(model_name or settings.FREELLM_MODEL, provider=provider)


def resolve_models() -> list[OpenAIChatModel]:
    """Primary plus configured fallbacks, deduped, as a model list."""
    names = [settings.FREELLM_MODEL] + [
        m.strip()
        for m in settings.FREELLM_FALLBACK_MODELS.split(",")
        if m.strip()
    ]
    return [get_model(name) for name in dict.fromkeys(names)]


async def call_with_fallback(
    system_prompt: str,
    user_prompt: str,
    output_type: Type[T],
    *,
    deps: Any = None,
    deps_type: type | None = None,
    setup: Callable[[Agent], None] | None = None,
    max_retries: int = 3,
) -> T | None:
    """Run a structured call against FreeLLM with model fallback.

    Tries FREELLM_MODEL first, then each of FREELLM_FALLBACK_MODELS in
    order. Returns the first successful output, or None if all fail.
    Never raises (except for deps/setup misuse).

    output_type is constrained to a Pydantic BaseModel subclass (never str);
    PydanticAI's default ToolOutput mode validates the response against the
    schema and retries up to max_retries on validation failure.

    deps and deps_type are paired: setting one requires the other.
    setup is an optional callback invoked after Agent construction but
    before run(); use it to attach @agent.instructions, @agent.tool, etc.
    """
    if deps is not None and deps_type is None:
        raise ValueError("deps provided without deps_type")
    if deps_type is not None and deps is None:
        raise ValueError("deps_type provided without deps")

    run_kwargs: dict = {}
    if deps is not None:
        run_kwargs["deps"] = deps

    for model in resolve_models():
        agent_kwargs: dict = {
            "model": model,
            "output_type": output_type,
            "instructions": system_prompt,
            "retries": max_retries,
        }
        if deps_type is not None:
            agent_kwargs["deps_type"] = deps_type

        agent = Agent(**agent_kwargs)

        if setup is not None:
            setup(agent)

        try:
            result = await agent.run(user_prompt, **run_kwargs)
            logger.info("FreeLLM call succeeded with model %s", model.model_name)
            return result.output
        except Exception as exc:
            logger.warning(
                "FreeLLM call failed with model %s: %s", model.model_name, exc
            )
    logger.error("FreeLLM call failed for all configured models")
    return None
