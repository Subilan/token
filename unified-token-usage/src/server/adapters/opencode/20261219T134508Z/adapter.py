from __future__ import annotations

import csv
from collections import defaultdict
from datetime import date as date_type
from pathlib import Path
from typing import Any

from src.server.contracts import FileAdapter, UsageRecord
from src.server.errors import DataValidationError, InputFileError
from src.server.models import resolve_model_id


REQUIRED_COLUMNS = {
    "day",
    "input_tokens",
    "output_tokens",
    "cache_read_tokens",
    "cache_write_5m_tokens",
    "cache_write_1h_tokens",
}


def _nonnegative_int(value: Any, field: str, location: str) -> int:
    if isinstance(value, bool):
        raise DataValidationError(f"{location}: {field} must be a non-negative integer")
    if isinstance(value, int):
        number = value
    elif isinstance(value, str):
        try:
            number = int(value.strip(), 10)
        except ValueError as exc:
            raise DataValidationError(
                f"{location}: {field} must be a non-negative integer, got {value!r}"
            ) from exc
    else:
        raise DataValidationError(
            f"{location}: {field} must be a non-negative integer, got {value!r}"
        )
    if number < 0:
        raise DataValidationError(
            f"{location}: {field} must be a non-negative integer, got {value!r}"
        )
    return number


class OpenCodeAdapter(FileAdapter):
    platform = "opencode"
    provider = "opencode"
    version = "20261219T134508Z"

    def parse(self, path: Path) -> list[UsageRecord]:
        try:
            handle = path.open("r", encoding="utf-8-sig", newline="")
        except (OSError, UnicodeDecodeError) as exc:
            raise InputFileError(f"{path}: unable to read OpenCode CSV: {exc}") from exc

        totals: dict[tuple[str, str, str | None], list[int]] = defaultdict(
            lambda: [0, 0, 0]
        )
        with handle:
            reader = csv.DictReader(handle)
            fieldnames = set(reader.fieldnames or [])
            missing = sorted(REQUIRED_COLUMNS - fieldnames)
            if missing:
                raise DataValidationError(
                    f"{path}: missing OpenCode columns: {', '.join(missing)}"
                )

            for row_number, row in enumerate(reader, start=2):
                location = f"{path}: row {row_number}"
                if not any((value or "").strip() for value in row.values()):
                    continue

                raw_day = (row.get("day") or "").strip()
                try:
                    day = date_type.fromisoformat(raw_day).isoformat()
                except ValueError as exc:
                    raise DataValidationError(
                        f"{location}: invalid OpenCode day {raw_day!r}"
                    ) from exc

                raw_input = _nonnegative_int(
                    row.get("input_tokens"), "input_tokens", location
                )
                output = _nonnegative_int(
                    row.get("output_tokens"), "output_tokens", location
                )
                cache_read = _nonnegative_int(
                    row.get("cache_read_tokens"), "cache_read_tokens", location
                )
                cache_write_5m = _nonnegative_int(
                    row.get("cache_write_5m_tokens"), "cache_write_5m_tokens", location
                )
                cache_write_1h = _nonnegative_int(
                    row.get("cache_write_1h_tokens"), "cache_write_1h_tokens", location
                )
                raw_model = (row.get("model") or "").strip() or None
                raw_provider = (row.get("provider") or "").strip() or None
                provider = (
                    raw_provider.casefold() if raw_provider else self.provider
                )
                model_id = resolve_model_id(raw_model, vendor_hint=raw_provider)

                # OpenCode reports non-cached input separately from cache reads and
                # writes. Normalize to total prompt input so it matches other sources.
                totals[(day, provider, model_id)][0] += (
                    raw_input + cache_read + cache_write_5m + cache_write_1h
                )
                totals[(day, provider, model_id)][1] += output
                totals[(day, provider, model_id)][2] += cache_read

        return [
            UsageRecord(
                platform=self.platform,
                date=day,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cached_tokens=cached_tokens,
                model_id=model_id,
                provider=provider,
            )
            for (day, provider, model_id), (
                input_tokens,
                output_tokens,
                cached_tokens,
            ) in sorted(
                totals.items(),
                key=lambda item: (item[0][0], item[0][1], item[0][2] or ""),
            )
        ]


ADAPTER = OpenCodeAdapter()
