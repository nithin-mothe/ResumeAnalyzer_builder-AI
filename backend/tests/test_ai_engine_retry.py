from types import SimpleNamespace

import pytest

from ai_engine import FALLBACK_MODELS, AIEngine
from models import ResumeAnalysisResponse
from utils.errors import AppError


class FakeCompletions:
    def __init__(self, replies):
        self.replies = dict(replies)
        self.calls = []

    def create(self, *, model, messages, temperature):
        self.calls.append(model)
        reply = self.replies.get(model, "")
        if isinstance(reply, Exception):
            raise reply
        message = SimpleNamespace(content=reply)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def make_engine(replies):
    engine = AIEngine.__new__(AIEngine)
    engine.settings = SimpleNamespace(ai_model="primary-model")
    completions = FakeCompletions(replies)
    engine.client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    return engine, completions


VALID = '{"score": 82, "strengths": ["Clear projects"], "problems": [], "suggestions": ["Add metrics"]}'


def test_malformed_json_moves_to_next_model():
    engine, completions = make_engine({
        "primary-model": "Sure! Here is the review: {score: 82,",
        FALLBACK_MODELS[0]: VALID,
    })
    result = engine._sync_complete_json([], ResumeAnalysisResponse)
    assert result.score == 82
    assert completions.calls == ["primary-model", FALLBACK_MODELS[0]]


def test_schema_failure_moves_to_next_model():
    engine, completions = make_engine({
        "primary-model": '{"score": 140, "strengths": [], "problems": [], "suggestions": []}',
        FALLBACK_MODELS[0]: VALID,
    })
    result = engine._sync_complete_json([], ResumeAnalysisResponse)
    assert result.score == 82
    assert completions.calls == ["primary-model", FALLBACK_MODELS[0]]


def test_all_models_bad_json_raises_last_output_error():
    replies = {model: "not json at all" for model in ("primary-model", *FALLBACK_MODELS)}
    engine, completions = make_engine(replies)
    with pytest.raises(AppError) as exc_info:
        engine._sync_complete_json([], ResumeAnalysisResponse)
    assert exc_info.value.code == "ai_invalid_json"
    assert len(completions.calls) == 1 + len(FALLBACK_MODELS)


def test_provider_errors_only_raise_request_failed():
    replies = {model: RuntimeError("rate limited") for model in ("primary-model", *FALLBACK_MODELS)}
    engine, _ = make_engine(replies)
    with pytest.raises(AppError) as exc_info:
        engine._sync_complete_json([], ResumeAnalysisResponse)
    assert exc_info.value.code == "ai_request_failed"
