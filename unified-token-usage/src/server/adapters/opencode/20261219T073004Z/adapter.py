from __future__ import annotations

import csv
from collections import defaultdict
from datetime import date as date_type
from pathlib import Path
from typing import Any

from src.server.contracts import FileAdapter, UsageRecord
from src.server.errors import DataValidationError, InputFileError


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
    version = "20261219T073004Z"

    def parse(self, path: Path) -> list[UsageRecord]:
        try:
            handle = path.open("r", encoding="utf-8-sig", newline="")
        except (OSError, UnicodeDecodeError) as exc:
            raise InputFileError(f"{path}: unable to read OpenCode CSV: {exc}") from exc

        totals: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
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

                # OpenCode reports non-cached input separately from cache reads and
                # writes. Normalize to total prompt input so it matches other sources.
                totals[day][0] += raw_input + cache_read + cache_write_5m + cache_write_1h
                totals[day][1] += output
                totals[day][2] += cache_read

        return [
            UsageRecord(
                platform=self.platform,
                date=day,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cached_tokens=cached_tokens,
            )
            for day, (input_tokens, output_tokens, cached_tokens) in sorted(totals.items())
        ]


ADAPTER = OpenCodeAdapter()
