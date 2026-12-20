from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date as date_type
from pathlib import Path
import re
from typing import ClassVar, Sequence


ADAPTER_API_VERSION = 1
PLATFORM_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_-]*$")
PROVIDER_NAME_PATTERN = re.compile(
    r"^[a-z][a-z0-9._-]*(?:/[a-z][a-z0-9._-]*)*$"
)
MODEL_ID_PATTERN = re.compile(
    r"^[a-z0-9][a-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._:@+\-/]*$"
)
UNKNOWN_MODEL_ID = "unknown"
UNKNOWN_PROVIDER = "unknown"


def validate_provider(provider: str) -> str:
    """Validate a canonical provider identifier such as ``baidu-qianfan``."""

    if not isinstance(provider, str):
        raise ValueError("provider must be a string")
    candidate = provider.strip()
    if candidate == UNKNOWN_PROVIDER:
        return candidate
    if not PROVIDER_NAME_PATTERN.fullmatch(candidate):
        raise ValueError(
            "provider must contain lowercase segments separated by '/', "
            "starting with a letter and using only lowercase letters, digits, "
            f"'.', '_' or '-', got {provider!r}"
        )
    return candidate


def validate_model_id(model_id: str) -> str:
    """Validate a canonical ``vendor/model`` ID.

    ``unknown`` is accepted as the explicit marker used when no model can be
    determined. Raw model names must be converted before reaching this layer.
    """

    if not isinstance(model_id, str):
        raise ValueError("model_id must be a string")
    candidate = model_id.strip()
    if candidate == UNKNOWN_MODEL_ID:
        return candidate
    if not MODEL_ID_PATTERN.fullmatch(candidate):
        raise ValueError(
            "model_id must use the 'vendor/model' format or be 'unknown', "
            f"got {model_id!r}"
        )
    return candidate


@dataclass(frozen=True, slots=True)
class UsageRecord:
    """One platform/day of normalized token usage.

    ``input_tokens`` is total prompt input, including cache hits and cache
    writes. ``cached_tokens`` is therefore a subset of ``input_tokens``.
    ``model_id`` is ``vendor/model``, or ``None`` while an older adapter is
    awaiting the pipeline's fallback resolution.
    ``provider`` identifies the serving channel (for example ``qianwen``,
    ``baidu-qianfan`` or ``commandcode/pareto``), or ``None`` while an older
    adapter is awaiting the pipeline's adapter-level provider resolution.
    """

    platform: str
    date: str
    input_tokens: int
    output_tokens: int
    cached_tokens: int
    model_id: str | None = None
    provider: str | None = None

    def __post_init__(self) -> None:
        if not self.platform or not PLATFORM_NAME_PATTERN.fullmatch(self.platform):
            raise ValueError(
                "platform must start with a lowercase letter and contain only "
                f"lowercase letters, digits, '_' or '-', got {self.platform!r}"
            )
        try:
            parsed = date_type.fromisoformat(self.date)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"date must be ISO YYYY-MM-DD, got {self.date!r}") from exc
        if parsed.isoformat() != self.date:
            raise ValueError(f"date must be canonical YYYY-MM-DD, got {self.date!r}")

        for field_name in ("input_tokens", "output_tokens", "cached_tokens"):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{field_name} must be a non-negative integer, got {value!r}")

        if self.cached_tokens > self.input_tokens:
            raise ValueError(
                "cached_tokens cannot exceed input_tokens when input_tokens includes cache"
            )
        if self.model_id is not None:
            validate_model_id(self.model_id)
        if self.provider is not None:
            validate_provider(self.provider)

    def as_dict(self) -> dict[str, object]:
        """Return only the canonical output fields."""

        return {
            "platform": self.platform,
            "provider": self.provider or UNKNOWN_PROVIDER,
            "date": self.date,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cached_tokens": self.cached_tokens,
            "model_id": self.model_id or UNKNOWN_MODEL_ID,
        }


@dataclass(frozen=True, slots=True)
class InputSource:
    """An explicit (file path, platform format) input pair."""

    path: Path
    platform_format: str
    metadata_paths: tuple[Path, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", Path(self.path))
        platform_format = self.platform_format.strip()
        if not platform_format:
            raise ValueError("platform format cannot be empty")
        object.__setattr__(self, "platform_format", platform_format)
        raw_metadata_paths = (
            (self.metadata_paths,)
            if isinstance(self.metadata_paths, (str, Path))
            else self.metadata_paths
        )
        object.__setattr__(
            self,
            "metadata_paths",
            tuple(Path(path) for path in raw_metadata_paths),
        )


class FileAdapter(ABC):
    """Stable adapter contract implemented independently by every version."""

    api_version: ClassVar[int] = ADAPTER_API_VERSION
    platform: ClassVar[str]
    version: ClassVar[str]
    provider: ClassVar[str | None] = None

    @abstractmethod
    def parse(self, path: Path) -> Sequence[UsageRecord]:
        """Parse one explicit input file into canonical daily records."""

    def parse_with_metadata(
        self, path: Path, *, metadata_paths: Sequence[Path] = ()
    ) -> Sequence[UsageRecord]:
        """Parse an input together with explicitly supplied metadata files.

        The default keeps older adapters compatible: adapters that do not use
        companion metadata simply delegate to :meth:`parse`.
        """

        return self.parse(path)

