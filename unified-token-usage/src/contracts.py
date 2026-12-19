from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date as date_type
from pathlib import Path
import re
from typing import ClassVar, Sequence


ADAPTER_API_VERSION = 1
PLATFORM_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_-]*$")


@dataclass(frozen=True, slots=True)
class UsageRecord:
    """One platform/day of normalized token usage.

    ``input_tokens`` is total prompt input, including cache hits and cache
    writes. ``cached_tokens`` is therefore a subset of ``input_tokens``.
    """

    platform: str
    date: str
    input_tokens: int
    output_tokens: int
    cached_tokens: int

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

    def as_dict(self) -> dict[str, object]:
        """Return only the canonical output fields."""

        return {
            "platform": self.platform,
            "date": self.date,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cached_tokens": self.cached_tokens,
        }


@dataclass(frozen=True, slots=True)
class InputSource:
    """An explicit (file path, platform format) input pair."""

    path: Path
    platform_format: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", Path(self.path))
        platform_format = self.platform_format.strip()
        if not platform_format:
            raise ValueError("platform format cannot be empty")
        object.__setattr__(self, "platform_format", platform_format)


class FileAdapter(ABC):
    """Stable adapter contract implemented independently by every version."""

    api_version: ClassVar[int] = ADAPTER_API_VERSION
    platform: ClassVar[str]
    version: ClassVar[str]

    @abstractmethod
    def parse(self, path: Path) -> Sequence[UsageRecord]:
        """Parse one explicit input file into canonical daily records."""

