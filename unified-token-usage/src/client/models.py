from __future__ import annotations

import re

from .contracts import UNKNOWN_MODEL_ID, validate_model_id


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

# Harness-local aliases that cannot be inferred from a known vendor prefix,
# plus opaque subscription aliases that should collapse into a canonical model.
EXPLICIT_MODEL_ALIASES = {
    "qianfan-code-latest": "deepseek/deepseek-flash",
    "qianfan/qianfan-code-latest": "deepseek/deepseek-flash",
    "big-pickle": "opencode/big-pickle",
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


def resolve_model_id(raw_model: str | None) -> str | None:
    """Convert a harness model label to ``vendor/model`` when it is reliable."""

    if raw_model is None:
        return None
    stripped = raw_model.strip()
    if not stripped or stripped.casefold() == "<synthetic>":
        return None
    if stripped in EXPLICIT_MODEL_ALIASES:
        return validate_model_id(EXPLICIT_MODEL_ALIASES[stripped])
    if "/" in stripped:
        vendor_part, model_part = stripped.split("/", 1)
        vendor = KNOWN_VENDOR_ALIASES.get(vendor_part.strip().casefold())
        if vendor is None:
            vendor = vendor_part.strip().casefold()
        try:
            return validate_model_id(f"{vendor}/{model_part.strip()}")
        except ValueError:
            return None
    vendor = _vendor_from_model_name(stripped)
    if vendor is None:
        return None
    try:
        return validate_model_id(f"{vendor}/{stripped}")
    except ValueError:
        return None


def normalize_model_id(raw_model: str | None) -> str:
    return resolve_model_id(raw_model) or UNKNOWN_MODEL_ID
