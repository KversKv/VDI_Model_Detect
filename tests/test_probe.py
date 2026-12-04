import io
import json

import pytest
import requests

from vdi_model_detect.core.probe import (
    ModelInfo,
    OpenAIProbeClient,
    SupportState,
    normalize_base_url,
)
from vdi_model_detect.core.report import export_results


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []
        self.trust_env = True

    def request(self, method, url, **kwargs):
        self.requests.append((method, url, kwargs))
        return self.responses.pop(0)


def make_response(status: int, payload, raw: bytes | None = None) -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response.encoding = "utf-8"
    response.headers["Content-Type"] = "application/json"
    response._content = raw if raw is not None else json.dumps(payload).encode("utf-8")
    response.raw = io.BytesIO(response._content)
    return response


def test_normalize_base_url():
    assert normalize_base_url(" http://localhost:8000/v1/ ") == "http://localhost:8000/v1"
    with pytest.raises(ValueError):
        normalize_base_url("localhost:8000/v1")
    with pytest.raises(ValueError):
        normalize_base_url("")


def test_list_models_and_authentication():
    session = FakeSession(
        [
            make_response(
                200,
                {
                    "data": [
                        {"id": "z-model", "owned_by": "local"},
                        {"id": "a-model", "created": 123},
                    ]
                },
            )
        ]
    )
    client = OpenAIProbeClient("http://localhost:8000/v1", "secret", session=session)
    models = client.list_models()

    assert [model.id for model in models] == ["a-model", "z-model"]
    assert models[1].owned_by == "local"
    method, url, kwargs = session.requests[0]
    assert method == "GET"
    assert url == "http://localhost:8000/v1/models"
    assert kwargs["headers"]["Authorization"] == "Bearer secret"
    assert kwargs["timeout"] == 30.0
    assert session.trust_env is False


def test_chat_probe_and_json_export_does_not_contain_key(tmp_path):
    session = FakeSession(
        [
            make_response(
                200,
                {"choices": [{"message": {"role": "assistant", "content": "OK"}}]},
            )
        ]
    )
    client = OpenAIProbeClient("http://localhost:8000/v1", "secret", session=session)
    result = client.probe_model(ModelInfo("demo"), capabilities=("chat",))

    assert result.capabilities["chat"].state == SupportState.SUPPORTED
    assert result.capabilities["vision"].state == SupportState.NOT_TESTED
    output = tmp_path / "report.json"
    export_results(output, client.base_url, [result])
    content = output.read_text(encoding="utf-8")
    assert "secret" not in content
    assert json.loads(content)["results"][0]["model"]["id"] == "demo"


def test_stream_probe():
    stream = (
        b'data: {"choices":[{"delta":{"role":"assistant"}}]}\n\n'
        b'data: {"choices":[{"delta":{"content":"OK"}}]}\n\n'
        b"data: [DONE]\n\n"
    )
    session = FakeSession([make_response(200, {}, raw=stream)])
    client = OpenAIProbeClient("http://localhost:8000/v1", session=session)
    result = client.probe_model(ModelInfo("demo"), capabilities=("stream",))

    assert result.capabilities["stream"].state == SupportState.SUPPORTED
    assert session.requests[0][2]["stream"] is True


def test_unsupported_capability():
    session = FakeSession(
        [make_response(400, {"error": {"message": "tools are not supported"}})]
    )
    client = OpenAIProbeClient("http://localhost:8000/v1", session=session)
    result = client.probe_model(ModelInfo("demo"), capabilities=("tools",))

    assert result.capabilities["tools"].state == SupportState.UNSUPPORTED
    assert "tools are not supported" in result.capabilities["tools"].detail
