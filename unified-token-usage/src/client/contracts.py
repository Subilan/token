from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date as date_type
from pathlib import Path
import re
from typing import ClassVar, Iterable, Sequence

from .errors import DataValidationError


CLIENT_ADAPTER_API_VERSION = 1
CLIENT_SCHEMA_VERSION = 1
HARNESS_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_-]*$")
MODEL_ID_PATTERN = re.compile(
    r"^[a-z0-9][a-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._:@+\-/]*$"
)
UNKNOWN_MODEL_ID = "unknown"


def validate_model_id(model_id: str) -> str:
    """Validate a canonical ``vendor/model`` ID or the explicit ``unknown`` marker."""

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
class ClientUsageRecord:
    """One harness/day/model of normalized client-side token usage.

    ``input_tokens`` is total prompt input, including cache reads and writes.
    ``cached_tokens`` is the cache-read subset of ``input_tokens``.
    """

    harness: str
    date: str
    model_id: str
    input_tokens: int
    output_tokens: int
    cached_tokens: int

    def __post_init__(self) -> None:
        if not self.harness or not HARNESS_NAME_PATTERN.fullmatch(self.harness):
            raise DataValidationError(
                "harness must start with a lowercase letter and contain only "
                f"lowercase letters, digits, '_' or '-', got {self.harness!r}"
            )
        try:
            parsed = date_type.fromisoformat(self.date)
        except (TypeError, ValueError) as exc:
            raise DataValidationError(
                f"date must be ISO YYYY-MM-DD, got {self.date!r}"
            ) from exc
        if parsed.isoformat() != self.date:
            raise DataValidationError(
                f"date must be canonical YYYY-MM-DD, got {self.date!r}"
            )
        try:
            validate_model_id(self.model_id)
        except ValueError as exc:
            raise DataValidationError(str(exc)) from exc
        for field_name in ("input_tokens", "output_tokens", "cached_tokens"):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise DataValidationError(
                    f"{field_name} must be a non-negative integer, got {value!r}"
                )
        if self.cached_tokens > self.input_tokens:
            raise DataValidationError(
                "cached_tokens cannot exceed input_tokens when input_tokens includes cache"
            )

    def as_dict(self) -> dict[str, object]:
        return {
            "harness": self.harness,
            "date": self.date,
            "model_id": self.model_id,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cached_tokens": self.cached_tokens,
        }


class HarnessAdapter(ABC):
    """One local client harness, including its convention locations and parser."""

    api_version: ClassVar[int] = CLIENT_ADAPTER_API_VERSION
    harness: ClassVar[str]
    display_name: ClassVar[str]
    version: ClassVar[str]

    @abstractmethod
    def convention_paths(self, home: Path) -> tuple[Path, ...]:
        """Return the default local locations for this harness."""

    @abstractmethod
    def collect(self, paths: Sequence[Path]) -> Iterable[ClientUsageRecord]:
        """Yield normalized per-response usage from local convention data.

        Implementations must read only usage/model/time metadata. Conversation
        bodies, credentials, provider payloads, and other secrets must never be
        persisted or emitted.
        """
