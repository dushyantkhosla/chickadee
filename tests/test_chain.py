from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import BaseModel

from src.agent import TalkMetadata
from src.chain import call_with_fallback, get_model, resolve_models


class DummyOutput(BaseModel):
    value: str


class TestGetModel:
    def test_returns_single_freellm_model(self):
        model = get_model()
        assert model.model_name is not None

    def test_resolve_models_returns_one_element_list(self):
        models = resolve_models()
        assert len(models) == 1

    def test_resolve_models_includes_fallbacks_in_order(self):
        from types import SimpleNamespace

        stub = SimpleNamespace(
            FREELLM_BASE_URL="http://x:3001/v1",
            FREELLM_API_KEY="k",
            FREELLM_MODEL="primary",
            FREELLM_FALLBACK_MODELS="second, third,primary",
        )
        with patch("src.chain.settings", stub):
            models = resolve_models()
        assert [m.model_name for m in models] == ["primary", "second", "third"]


class TestCallWithFallback:
    @pytest.mark.asyncio
    async def test_returns_success(self):
        with patch("src.chain.Agent") as MockAgent:
            mock_result = MagicMock()
            mock_result.output = DummyOutput(value="ok")
            MockAgent.return_value.run = AsyncMock(return_value=mock_result)
            result = await call_with_fallback(
                system_prompt="test",
                user_prompt="test",
                output_type=DummyOutput,
            )
            assert result == DummyOutput(value="ok")

    @pytest.mark.asyncio
    async def test_returns_none_on_failure(self):
        with patch("src.chain.Agent") as MockAgent:
            MockAgent.return_value.run = AsyncMock(side_effect=Exception("fail"))
            result = await call_with_fallback(
                system_prompt="test",
                user_prompt="test",
                output_type=DummyOutput,
            )
            assert result is None

    @pytest.mark.asyncio
    async def test_tries_fallback_model_after_primary_failure(self):
        from types import SimpleNamespace

        stub = SimpleNamespace(
            FREELLM_BASE_URL="http://x:3001/v1",
            FREELLM_API_KEY="k",
            FREELLM_MODEL="primary",
            FREELLM_FALLBACK_MODELS="second",
        )
        with patch("src.chain.settings", stub), patch("src.chain.Agent") as MockAgent:
            MockAgent.return_value.run = AsyncMock(
                side_effect=[
                    Exception("primary down"),
                    MagicMock(output=DummyOutput(value="ok")),
                ]
            )
            result = await call_with_fallback(
                system_prompt="test",
                user_prompt="test",
                output_type=DummyOutput,
            )
            assert result == DummyOutput(value="ok")
            assert MockAgent.return_value.run.await_count == 2

    @pytest.mark.asyncio
    async def test_returns_none_when_all_models_fail(self):
        from types import SimpleNamespace

        stub = SimpleNamespace(
            FREELLM_BASE_URL="http://x:3001/v1",
            FREELLM_API_KEY="k",
            FREELLM_MODEL="primary",
            FREELLM_FALLBACK_MODELS="second",
        )
        with patch("src.chain.settings", stub), patch("src.chain.Agent") as MockAgent:
            MockAgent.return_value.run = AsyncMock(side_effect=Exception("all down"))
            result = await call_with_fallback(
                system_prompt="test",
                user_prompt="test",
                output_type=DummyOutput,
            )
            assert result is None
            assert MockAgent.return_value.run.await_count == 2

    @pytest.mark.asyncio
    async def test_raises_when_deps_set_without_deps_type(self):
        with pytest.raises(ValueError, match="deps provided without deps_type"):
            await call_with_fallback(
                "sp", "up", DummyOutput, deps="x"
            )

    @pytest.mark.asyncio
    async def test_raises_when_deps_type_set_without_deps(self):
        with pytest.raises(ValueError, match="deps_type provided without deps"):
            await call_with_fallback(
                "sp", "up", DummyOutput, deps_type=TalkMetadata
            )

    @pytest.mark.asyncio
    async def test_deps_passed_to_agent_run(self):
        deps = TalkMetadata(
            title="T", speaker="S", categories=[], upload_date=None
        )
        with patch("src.chain.Agent") as MockAgent:
            MockAgent.return_value.run = AsyncMock(
                return_value=MagicMock(output=DummyOutput(value="ok"))
            )
            await call_with_fallback(
                "sp", "up", DummyOutput,
                deps=deps, deps_type=TalkMetadata,
            )
            MockAgent.return_value.run.assert_awaited_with("up", deps=deps)

    @pytest.mark.asyncio
    async def test_no_deps_kwarg_when_deps_is_none(self):
        with patch("src.chain.Agent") as MockAgent:
            MockAgent.return_value.run = AsyncMock(
                return_value=MagicMock(output=DummyOutput(value="ok"))
            )
            await call_with_fallback("sp", "up", DummyOutput)
            MockAgent.return_value.run.assert_awaited_with("up")

    @pytest.mark.asyncio
    async def test_setup_callback_invoked_after_agent_construction(self):
        setup_called = []

        def my_setup(agent):
            setup_called.append(agent)

        with patch("src.chain.Agent") as MockAgent:
            MockAgent.return_value.run = AsyncMock(
                return_value=MagicMock(output=DummyOutput(value="ok"))
            )
            await call_with_fallback("sp", "up", DummyOutput, setup=my_setup)
            assert setup_called == [MockAgent.return_value]


from datetime import date

from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel


class TestSetupCallbackAttachesInstructions:
    @pytest.mark.asyncio
    async def test_metadata_reaches_system_instructions_via_setup(self):
        from pydantic_ai import Agent, RunContext

        captured_info = []

        def fn_model(messages: list[ModelMessage], info) -> ModelResponse:
            captured_info.append(info)
            return ModelResponse(parts=[TextPart('{"value": "ok"}')])

        deps = TalkMetadata(
            title="The Talk Title",
            speaker="Dr. Speaker",
            categories=["ai", "ml"],
            upload_date=date(2026, 1, 15),
        )

        def setup(agent: Agent) -> None:
            @agent.instructions
            def inject(ctx: RunContext[TalkMetadata]) -> str:
                d = ctx.deps
                return f"Title: {d.title}\nSpeaker: {d.speaker}"

        # Build a real Agent in the test so we can verify instructions land
        # in info.instructions via FunctionModel.
        agent = Agent(
            model=FunctionModel(fn_model),
            deps_type=TalkMetadata,
            output_type=DummyOutput,
            instructions="Static instructions",
        )
        setup(agent)
        await agent.run("transcript", deps=deps)

        assert len(captured_info) == 1
        combined = captured_info[0].instructions
        assert "The Talk Title" in combined
        assert "Dr. Speaker" in combined
        assert "Static instructions" in combined
