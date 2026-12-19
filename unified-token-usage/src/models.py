from __future__ import annotations

import re
from typing import Iterable

from .contracts import UNKNOWN_MODEL_ID, validate_model_id


# Vendor inference is deliberately conservative. A known prefix maps a model
# name to the organization that publishes it; resellers and router names are
# never treated as the model vendor.
VENDOR_PREFIXES: tuple[tuple[str, str], ...] = (
    ("deepseek", "deepseek"),
    ("qwq", "qwen"),
    ("qwen", "qwen"),
    ("chatglm", "zhipu"),
    ("glm", "zhipu"),
    ("claude", "anthropic"),
    ("gemini", "google"),
    ("gemma", "google"),
    ("gpt", "openai"),
    ("chatgpt", "openai"),
    ("grok", "xai"),
    ("kimi", "moonshot"),
    ("moonshot", "moonshot"),
    ("minimax", "minimax"),
    ("doubao", "bytedance"),
    ("ernie", "baidu"),
    ("hunyuan", "tencent"),
    ("baichuan", "baichuan"),
    ("mistral", "mistral"),
    ("mixtral", "mistral"),
    ("llama", "meta"),
    ("command", "cohere"),
    ("step", "stepfun"),
)

KNOWN_VENDOR_ALIASES = {
    "alibaba": "qwen",
    "aliyun": "qwen",
    "qwen": "qwen",
    "deepseek": "deepseek",
    "zhipu": "zhipu",
    "z-ai": "zhipu",
    "zai": "zhipu",
    "openai": "openai",
    "anthropic": "anthropic",
    "google": "google",
    "xai": "xai",
    "x-ai": "xai",
    "moonshot": "moonshot",
    "minimax": "minimax",
    "bytedance": "bytedance",
    "baidu": "baidu",
    "tencent": "tencent",
    "mistral": "mistral",
    "meta": "meta",
    "cohere": "cohere",
    "stepfun": "stepfun",
}

_OPENAI_O_SERIES = re.compile(r"^o[134](?:$|[-_])", re.IGNORECASE)


def _vendor_from_model_name(model_name: str) -> str | None:
    lowered = model_name.casefold()
    if _OPENAI_O_SERIES.match(lowered):
        return "openai"
    for prefix, vendor in VENDOR_PREFIXES:
        if lowered == prefix or lowered.startswith((f"{prefix}-", f"{prefix}_", f"{prefix}.")):
            return vendor
    return None


def infer_vendor(model_name: str, *, vendor_hint: str | None = None) -> str | None:
    """Infer the publishing vendor from a raw model name or an explicit hint."""

    stripped = model_name.strip()
    if not stripped:
        return None
    inferred = _vendor_from_model_name(stripped)
    if inferred is not None:
        return inferred
    if vendor_hint:
        normalized_hint = vendor_hint.strip().casefold()
        if normalized_hint in KNOWN_VENDOR_ALIASES:
            return KNOWN_VENDOR_ALIASES[normalized_hint]
        hint_vendor = _vendor_from_model_name(normalized_hint)
        if hint_vendor is not None:
            return hint_vendor
    return None


def resolve_model_id(
    raw_model: str | None, *, vendor_hint: str | None = None
) -> str | None:
    """Convert a raw model label to ``vendor/model`` when it can be inferred."""

    if raw_model is None:
        return None
    stripped = raw_model.strip()
    if not stripped:
        return None

    if "/" in stripped:
        vendor_part, model_part = stripped.split("/", 1)
        vendor = KNOWN_VENDOR_ALIASES.get(vendor_part.strip().casefold())
        if vendor is None:
            # Unknown vendors are still preserved if both sides are explicit
            # and syntactically valid.
            vendor = vendor_part.strip().casefold()
        candidate = f"{vendor}/{model_part.strip()}"
        try:
            return validate_model_id(candidate)
        except ValueError:
            return None

    vendor = infer_vendor(stripped, vendor_hint=vendor_hint)
    if vendor is None:
        return None
    try:
        return validate_model_id(f"{vendor}/{stripped}")
    except ValueError:
        return None


def normalize_fallback_model(fallback_model: str | None) -> str | None:
    """Validate an optional fallback model and preserve ``None`` when absent."""

    if fallback_model is None:
        return None
    candidate = fallback_model.strip()
    if not candidate:
        raise ValueError("fallback_model cannot be empty")
    return validate_model_id(candidate)


def effective_model_id(model_id: str | None, fallback_model: str | None) -> str:
    """Choose a concrete stored model ID for a usage record."""

    if model_id is not None:
        return validate_model_id(model_id)
    if fallback_model is not None:
        return validate_model_id(fallback_model)
    return UNKNOWN_MODEL_ID


def select_unambiguous_model(
    raw_models: Iterable[str], *, vendor_hint: str | None = None
) -> str | None:
    """Return an ID only when a model list identifies one unique model."""

    resolved = {
        model_id
        for raw_model in raw_models
        if (model_id := resolve_model_id(raw_model, vendor_hint=vendor_hint)) is not None
    }
    if len(resolved) == 1:
        return next(iter(resolved))
    return None
