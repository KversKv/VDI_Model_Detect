import json
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Iterable
from urllib.parse import urlsplit

import requests


CAPABILITY_ORDER = ("chat", "stream", "tools", "json", "vision", "embeddings")
CAPABILITY_LABELS = {
    "chat": "对话",
    "stream": "流式输出",
    "tools": "工具调用",
    "json": "JSON 输出",
    "vision": "视觉输入",
    "embeddings": "向量嵌入",
}
DEFAULT_CAPABILITIES = CAPABILITY_ORDER
_UNSUPPORTED_HTTP_STATUSES = {400, 404, 409, 422, 501}
_TINY_PNG = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8A"
    "AQUBAScY42YAAAAASUVORK5CYII="
)


class SupportState(str, Enum):
    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"
    UNKNOWN = "unknown"
    ERROR = "error"
    SKIPPED = "skipped"
    NOT_TESTED = "not_tested"


@dataclass
class CapabilityResult:
    state: SupportState
    detail: str = ""
    latency_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "state": self.state.value,
            "detail": self.detail,
            "latency_ms": self.latency_ms,
        }


@dataclass
class ModelInfo:
    id: str
    owned_by: str = ""
    created: int | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "owned_by": self.owned_by,
            "created": self.created,
            "metadata": self.raw,
        }


@dataclass
class ModelProbeResult:
    model: ModelInfo
    capabilities: dict[str, CapabilityResult]
    elapsed_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "model": self.model.to_dict(),
            "elapsed_ms": self.elapsed_ms,
            "capabilities": {
                name: result.to_dict() for name, result in self.capabilities.items()
            },
        }


class ApiError(Exception):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class UnexpectedResponse(Exception):
    pass


def normalize_base_url(value: str) -> str:
    base_url = value.strip().rstrip("/")
    if not base_url:
        raise ValueError("请输入 API 基础地址")
    parsed = urlsplit(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("API 地址须为完整的 http:// 或 https:// 地址")
    if parsed.query or parsed.fragment:
        raise ValueError("API 基础地址不能包含查询参数或片段")
    if parsed.username or parsed.password:
        raise ValueError("请勿在 API 地址中写入账号或密码")
    return base_url


class OpenAIProbeClient:
    def __init__(
        self,
        base_url: str,
        api_key: str = "",
        timeout: float = 30.0,
        verify_tls: bool = True,
        session: requests.Session | None = None,
    ):
        self.base_url = normalize_base_url(base_url)
        self.timeout = min(300.0, max(1.0, float(timeout)))
        self.verify_tls = verify_tls
        self.session = session or requests.Session()
        self.session.trust_env = False
        self.headers = {"Accept": "application/json"}
        if api_key.strip():
            self.headers["Authorization"] = f"Bearer {api_key.strip()}"

    def list_models(self) -> list[ModelInfo]:
        payload = self._json_request("GET", "/models")
        items = payload.get("data")
        if not isinstance(items, list):
            raise UnexpectedResponse("/models 响应缺少 data 数组")
        models = []
        for item in items:
            if not isinstance(item, dict) or not str(item.get("id", "")).strip():
                continue
            created = item.get("created")
            models.append(
                ModelInfo(
                    id=str(item["id"]),
                    owned_by=str(item.get("owned_by") or ""),
                    created=created if isinstance(created, int) else None,
                    raw=item,
                )
            )
        return sorted(models, key=lambda model: model.id.lower())

    def probe_model(
        self,
        model: ModelInfo,
        capabilities: Iterable[str] = DEFAULT_CAPABILITIES,
        cancel_event: threading.Event | None = None,
    ) -> ModelProbeResult:
        selected = {name for name in capabilities if name in CAPABILITY_ORDER}
        results = {
            name: CapabilityResult(SupportState.NOT_TESTED)
            for name in CAPABILITY_ORDER
        }
        started = time.perf_counter()
        for name in CAPABILITY_ORDER:
            if name not in selected:
                continue
            if cancel_event and cancel_event.is_set():
                results[name] = CapabilityResult(SupportState.SKIPPED, "已取消")
                continue
            results[name] = self._probe_capability(model.id, name)
        elapsed_ms = round((time.perf_counter() - started) * 1000)
        return ModelProbeResult(model, results, elapsed_ms)

    def _probe_capability(self, model_id: str, name: str) -> CapabilityResult:
        started = time.perf_counter()
        probes = {
            "chat": self._probe_chat,
            "stream": self._probe_stream,
            "tools": self._probe_tools,
            "json": self._probe_json,
            "vision": self._probe_vision,
            "embeddings": self._probe_embeddings,
        }
        try:
            detail = probes[name](model_id)
            state = SupportState.SUPPORTED
        except UnexpectedResponse as exc:
            detail = str(exc)
            state = SupportState.UNKNOWN
        except ApiError as exc:
            detail = str(exc)
            state = (
                SupportState.UNSUPPORTED
                if exc.status_code in _UNSUPPORTED_HTTP_STATUSES
                else SupportState.ERROR
            )
        latency_ms = round((time.perf_counter() - started) * 1000)
        return CapabilityResult(state, detail, latency_ms)

    def _probe_chat(self, model_id: str) -> str:
        payload = self._chat(
            model_id,
            [{"role": "user", "content": "只回复 OK。"}],
            max_tokens=8,
        )
        content = self._message_content(payload)
        return f"响应正常：{self._shorten(content or '收到有效响应')}"

    def _probe_stream(self, model_id: str) -> str:
        response = self._request(
            "POST",
            "/chat/completions",
            json={
                "model": model_id,
                "messages": [{"role": "user", "content": "只回复 OK。"}],
                "max_tokens": 8,
                "stream": True,
            },
            stream=True,
        )
        received_chunks = 0
        try:
            self._raise_for_status(response)
            deadline = time.monotonic() + self.timeout
            for line in response.iter_lines(decode_unicode=True):
                if time.monotonic() > deadline or received_chunks >= 128:
                    break
                if not line or not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                except (TypeError, json.JSONDecodeError):
                    continue
                if not isinstance(chunk, dict):
                    continue
                choices = chunk.get("choices")
                if isinstance(choices, list) and choices:
                    received_chunks += 1
                    if self._chunk_has_payload(choices[0]):
                        return f"收到 {received_chunks} 个有效流式数据块"
            if received_chunks:
                return f"收到 {received_chunks} 个流式响应数据块"
            raise UnexpectedResponse("流式请求成功，但未收到有效 choices 数据块")
        except requests.RequestException as exc:
            raise ApiError(f"读取流式响应失败：{exc}") from exc
        finally:
            response.close()

    def _probe_tools(self, model_id: str) -> str:
        function_name = "get_current_time"
        payload = self._chat(
            model_id,
            [{"role": "user", "content": "请调用工具获取当前时间。"}],
            max_tokens=64,
            tools=[
                {
                    "type": "function",
                    "function": {
                        "name": function_name,
                        "description": "获取当前时间",
                        "parameters": {
                            "type": "object",
                            "properties": {},
                            "additionalProperties": False,
                        },
                    },
                }
            ],
            tool_choice={"type": "function", "function": {"name": function_name}},
        )
        message = self._first_message(payload)
        tool_calls = message.get("tool_calls")
        if isinstance(tool_calls, list) and tool_calls:
            return f"返回 {len(tool_calls)} 个 tool_calls"
        if isinstance(message.get("function_call"), dict):
            return "返回旧版 function_call"
        raise UnexpectedResponse("接口接受请求，但模型未返回工具调用")

    def _probe_json(self, model_id: str) -> str:
        payload = self._chat(
            model_id,
            [
                {"role": "system", "content": "只输出一个 JSON 对象。"},
                {"role": "user", "content": '返回 {"ok": true}。'},
            ],
            max_tokens=64,
            response_format={"type": "json_object"},
        )
        content = self._message_content(payload)
        if not content:
            raise UnexpectedResponse("JSON 请求成功，但响应没有文本内容")
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            raise UnexpectedResponse("response_format 已接受，但内容不是有效 JSON") from exc
        if not isinstance(parsed, dict):
            raise UnexpectedResponse("响应是有效 JSON，但不是 JSON 对象")
        return "response_format 与 JSON 内容均有效"

    def _probe_vision(self, model_id: str) -> str:
        payload = self._chat(
            model_id,
            [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/png;base64,{_TINY_PNG}"
                            },
                        },
                        {"type": "text", "text": "确认你收到了图片，简短回答。"},
                    ],
                }
            ],
            max_tokens=16,
        )
        self._first_message(payload)
        return "接口接受 image_url 并返回有效响应"

    def _probe_embeddings(self, model_id: str) -> str:
        payload = self._json_request(
            "POST", "/embeddings", json={"model": model_id, "input": "hello"}
        )
        data = payload.get("data")
        if not isinstance(data, list) or not data or not isinstance(data[0], dict):
            raise UnexpectedResponse("向量接口响应缺少 data 数组")
        embedding = data[0].get("embedding")
        if not isinstance(embedding, list) or not embedding:
            raise UnexpectedResponse("向量接口响应缺少 embedding 数组")
        return f"向量维度：{len(embedding)}"

    def _chat(self, model_id: str, messages: list[dict[str, Any]], **kwargs: Any) -> dict[str, Any]:
        body = {"model": model_id, "messages": messages, "stream": False, **kwargs}
        return self._json_request("POST", "/chat/completions", json=body)

    def _first_message(self, payload: dict[str, Any]) -> dict[str, Any]:
        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise UnexpectedResponse("响应缺少 choices")
        message = choices[0].get("message")
        if not isinstance(message, dict):
            raise UnexpectedResponse("响应缺少 message")
        return message

    def _message_content(self, payload: dict[str, Any]) -> str:
        message = self._first_message(payload)
        content = message.get("content")
        if isinstance(content, str):
            return content.strip()
        if isinstance(content, list):
            parts = [
                str(part.get("text", ""))
                for part in content
                if isinstance(part, dict) and part.get("type") == "text"
            ]
            return "".join(parts).strip()
        reasoning = message.get("reasoning_content")
        return str(reasoning).strip() if reasoning else ""

    @staticmethod
    def _chunk_has_payload(choice: Any) -> bool:
        if not isinstance(choice, dict):
            return False
        delta = choice.get("delta")
        if not isinstance(delta, dict):
            return False
        return any(delta.get(key) for key in ("content", "reasoning_content", "tool_calls"))

    def _json_request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        response = self._request(method, path, **kwargs)
        try:
            self._raise_for_status(response)
            try:
                payload = response.json()
            except (ValueError, json.JSONDecodeError) as exc:
                raise ApiError("服务返回的不是有效 JSON", response.status_code) from exc
            if not isinstance(payload, dict):
                raise ApiError("服务返回的 JSON 顶层不是对象", response.status_code)
            return payload
        finally:
            response.close()

    def _request(self, method: str, path: str, **kwargs: Any) -> requests.Response:
        headers = {**self.headers, **kwargs.pop("headers", {})}
        if "json" in kwargs:
            headers["Content-Type"] = "application/json"
        try:
            return self.session.request(
                method,
                f"{self.base_url}{path}",
                headers=headers,
                timeout=self.timeout,
                verify=self.verify_tls,
                **kwargs,
            )
        except requests.RequestException as exc:
            raise ApiError(f"网络请求失败：{exc}") from exc

    @staticmethod
    def _raise_for_status(response: requests.Response) -> None:
        if response.status_code < 400:
            return
        detail = ""
        try:
            payload = response.json()
            if isinstance(payload, dict):
                error = payload.get("error")
                if isinstance(error, dict):
                    detail = str(error.get("message") or error.get("code") or "")
                elif error:
                    detail = str(error)
                detail = detail or str(payload.get("message") or "")
        except (ValueError, json.JSONDecodeError):
            detail = response.text[:300].strip()
        suffix = f"：{detail[:300]}" if detail else ""
        raise ApiError(f"HTTP {response.status_code}{suffix}", response.status_code)

    @staticmethod
    def _shorten(value: str, limit: int = 160) -> str:
        compact = " ".join(value.split())
        return compact if len(compact) <= limit else f"{compact[:limit]}…"
