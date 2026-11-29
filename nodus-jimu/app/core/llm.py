"""AIを呼ぶ所はここ1か所。Claude（Anthropic API）と Gemini（Google）を同じ形で呼ぶ。

使う機能は3つだけにしている（どのAIにもある機能）：
- 決まった形の JSON で返させる
- 画像・PDF を読ませる
- 長い資料のキャッシュ（Claude は印を付ける。Gemini は自動）
スキルの仕組みはアプリ側に持つので、AIを替えても業務の中身は変わらない。

呼ぶたびに使った量（トークン）を返す。会社ごとの月の上限は metering.py で確かめる。
"""
from __future__ import annotations

import base64
import logging
from dataclasses import dataclass, field
from typing import Literal, Optional, Protocol

log = logging.getLogger(__name__)


class AIError(Exception):
    """画面にそのまま出せる日本語のメッセージ。答えが返ってから止めたとき（断られた・長すぎた）は usage を持つ。"""

    def __init__(self, message: str, usage: "Optional[Usage]" = None):
        super().__init__(message)
        self.usage = usage


BAD_REQUEST = "AIサービスが受け付けませんでした（ファイルが大きすぎる・壊れている、または設定の誤り）。"
TIMEOUT_SECONDS = 120


@dataclass(frozen=True)
class Part:
    kind: Literal["text", "image", "pdf"]
    text: Optional[str] = None
    data: Optional[bytes] = None
    mime: Optional[str] = None
    cache: bool = False  # 長い資料など、毎回同じ部分（Claude ではキャッシュの印を付ける）
    filename: Optional[str] = None


@dataclass
class Usage:
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


class LLM(Protocol):
    provider: str
    model: str

    def call_json(self, system: str, parts: list[Part], schema: dict, name: str) -> tuple[str, Usage]: ...


def _b64(data: bytes) -> str:
    return base64.standard_b64encode(data).decode("ascii")


# ---------------------------------------------------------------------------
# Claude（Anthropic API）
# ---------------------------------------------------------------------------
class ClaudeLLM:
    provider = "anthropic"

    def __init__(self, api_key: str, model: str, effort: str = "medium", fallbacks: bool = True, client=None):
        if client is None:
            import anthropic

            client = anthropic.Anthropic(api_key=api_key, timeout=TIMEOUT_SECONDS)
        self.client, self.model, self.effort, self.fallbacks = client, model, effort, fallbacks

    @staticmethod
    def blocks(parts: list[Part]) -> list[dict]:
        out = []
        for p in parts:
            if p.kind == "text":
                b = {"type": "text", "text": p.text or ""}
            elif p.kind == "image":
                b = {"type": "image", "source": {"type": "base64", "media_type": p.mime, "data": _b64(p.data)}}
            else:
                b = {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": _b64(p.data)}}
            if p.cache:
                b["cache_control"] = {"type": "ephemeral"}
            out.append(b)
        return out

    def request(self, system: str, parts: list[Part], schema: dict) -> dict:
        return {
            "model": self.model,
            "max_tokens": 16000,
            "system": system,
            "messages": [{"role": "user", "content": self.blocks(parts)}],
            "output_config": {"effort": self.effort, "format": {"type": "json_schema", "schema": schema}},
        }

    def call_json(self, system: str, parts: list[Part], schema: dict, name: str) -> tuple[str, Usage]:
        import anthropic

        req = self.request(system, parts, schema)
        try:
            if self.fallbacks:  # 安全確認で断られたら、サーバー側で別のモデルに引き継ぐ
                resp = self.client.beta.messages.create(**req, betas=["server-side-fallback-2026-07-01"], fallbacks="default")
            else:
                resp = self.client.messages.create(**req)
        except anthropic.AuthenticationError as e:
            raise AIError("AIサービスの鍵が正しくありません。") from e
        except anthropic.RateLimitError as e:
            raise AIError("混み合っています。少し待ってからお試しください。") from e
        except anthropic.BadRequestError as e:
            log.warning("anthropic bad request: %s", e)
            raise AIError(BAD_REQUEST) from e
        except anthropic.APIStatusError as e:
            log.warning("anthropic status error: %s", e)
            raise AIError("AIサービスでエラーが起きました。もう一度お試しください。") from e
        except anthropic.APIConnectionError as e:
            raise AIError("AIサービスにつながりませんでした。") from e
        u = getattr(resp, "usage", None)
        usage = Usage(
            provider=self.provider,
            model=getattr(resp, "model", self.model) or self.model,
            input_tokens=getattr(u, "input_tokens", 0) or 0,
            output_tokens=getattr(u, "output_tokens", 0) or 0,
            cache_read_tokens=getattr(u, "cache_read_input_tokens", 0) or 0,
            cache_write_tokens=getattr(u, "cache_creation_input_tokens", 0) or 0,
        )
        # 答えが返ってから止めるときも、使った量は数える（AIError に持たせる）
        if resp.stop_reason == "refusal":
            raise AIError("この内容は扱えませんでした。手で入力してください。", usage)
        if resp.stop_reason == "max_tokens":
            raise AIError("長すぎて最後まで読み取れませんでした。", usage)
        text = next((b.text for b in resp.content if getattr(b, "type", None) == "text"), None)
        if not text:
            raise AIError("AIの答えが空でした。", usage)
        return text, usage


# ---------------------------------------------------------------------------
# Gemini（Google）
# ---------------------------------------------------------------------------
def gemini_schema(schema: dict) -> dict:
    """JSON Schema を Gemini の response_schema（OpenAPI の一部）の形に直す。

    ["string", "null"] → {"type": "string", "nullable": true}。additionalProperties は使えないので外す。
    """
    out: dict = {}
    t = schema.get("type")
    if isinstance(t, list):
        kinds = [x for x in t if x != "null"]
        out["type"] = kinds[0] if kinds else "string"
        if "null" in t:
            out["nullable"] = True
    elif t is not None:
        out["type"] = t
    if "enum" in schema:
        values = [v for v in schema["enum"] if v is not None]
        out["enum"] = values
        if len(values) != len(schema["enum"]):
            out["nullable"] = True
    if "description" in schema:
        out["description"] = schema["description"]
    if "properties" in schema:
        out["properties"] = {k: gemini_schema(v) for k, v in schema["properties"].items()}
        out["required"] = list(schema.get("required", []))
        out["propertyOrdering"] = list(schema["properties"])
    if "items" in schema:
        out["items"] = gemini_schema(schema["items"])
    return out


class GeminiLLM:
    provider = "gemini"

    def __init__(self, model: str, api_key: Optional[str] = None, project: Optional[str] = None, location: str = "asia-northeast1", client=None):
        if client is None:
            from google import genai
            from google.genai import types

            http = types.HttpOptions(timeout=TIMEOUT_SECONDS * 1000)  # ミリ秒
            if project:  # Google Cloud（Vertex AI）。東京で処理する
                client = genai.Client(vertexai=True, project=project, location=location, http_options=http)
            else:  # Gemini API（有料の鍵を使うこと。無料枠は入力が改善に使われることがある）
                client = genai.Client(api_key=api_key, http_options=http)
        self.client, self.model = client, model

    @staticmethod
    def contents(parts: list[Part]):
        from google.genai import types

        out = []
        for p in parts:
            if p.kind == "text":
                out.append(types.Part.from_text(text=p.text or ""))
            else:
                out.append(types.Part.from_bytes(data=p.data, mime_type=p.mime or "application/pdf"))
        return out

    def call_json(self, system: str, parts: list[Part], schema: dict, name: str) -> tuple[str, Usage]:
        import httpx
        from google.genai import errors, types

        config = types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_schema=gemini_schema(schema),
            max_output_tokens=16000,
        )
        try:
            resp = self.client.models.generate_content(model=self.model, contents=self.contents(parts), config=config)
        except errors.ClientError as e:
            log.warning("gemini client error: %s", e)
            if getattr(e, "code", None) in (401, 403):
                raise AIError("AIサービスの鍵・権限が正しくありません。") from e
            if getattr(e, "code", None) == 429:
                raise AIError("混み合っています。少し待ってからお試しください。") from e
            raise AIError(BAD_REQUEST) from e
        except errors.APIError as e:
            log.warning("gemini api error: %s", e)
            raise AIError("AIサービスでエラーが起きました。もう一度お試しください。") from e
        except (httpx.HTTPError, OSError) as e:  # つながらない・時間切れ
            log.warning("gemini connection error: %s", e)
            raise AIError("AIサービスにつながりませんでした。") from e
        except Exception as e:  # SDK の思わぬ例外も、画面には日本語で出す
            log.exception("gemini unexpected error")
            raise AIError("AIサービスでエラーが起きました。もう一度お試しください。") from e
        m = getattr(resp, "usage_metadata", None)
        cached = getattr(m, "cached_content_token_count", 0) or 0
        usage = Usage(
            provider=self.provider,
            model=self.model,
            input_tokens=max((getattr(m, "prompt_token_count", 0) or 0) - cached, 0),
            output_tokens=(getattr(m, "candidates_token_count", 0) or 0) + (getattr(m, "thoughts_token_count", 0) or 0),
            cache_read_tokens=cached,
        )
        feedback = getattr(resp, "prompt_feedback", None)
        if feedback is not None and getattr(feedback, "block_reason", None):
            raise AIError("この内容は扱えませんでした。手で入力してください。", usage)
        cands = getattr(resp, "candidates", None) or []
        reason = str(getattr(cands[0], "finish_reason", "") or "") if cands else ""
        if "MAX_TOKENS" in reason:
            raise AIError("長すぎて最後まで読み取れませんでした。", usage)
        if any(k in reason for k in ("SAFETY", "PROHIBITED", "BLOCKLIST", "RECITATION")):
            raise AIError("この内容は扱えませんでした。手で入力してください。", usage)
        text = getattr(resp, "text", None)
        if not text:
            raise AIError("AIの答えが空でした。", usage)
        return text, usage


@dataclass
class AISettings:
    """会社ごとのAIの設定（company.json の "ai"）。"""

    provider: str = "anthropic"
    model: Optional[str] = None
    monthly_cap_yen: Optional[str] = None
    mask_personal_info: bool = True
    extra: dict = field(default_factory=dict)
