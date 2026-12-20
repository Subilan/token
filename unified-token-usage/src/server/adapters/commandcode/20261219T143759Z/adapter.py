from __future__ import annotations

import json
from collections import defaultdict
from datetime import date as date_type
from pathlib import Path
from typing import Any

from src.server.contracts import FileAdapter, UsageRecord, validate_provider
from src.server.errors import DataValidationError, InputFileError
from src.server.models import resolve_model_id


def _nonnegative_int(value: Any, field: str, location: str) -> int:
    if isinstance(value, bool):
        raise DataValidationError(f"{location}: {field} must be a non-negative integer")
    if isinstance(value, int):
        number = value
    elif isinstance(value, float) and value.is_integer():
        number = int(value)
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


class CommandCodeAdapter(FileAdapter):
    """Normalize Command Code's annual usage export.

    ``/internal/usage/year?year=YYYY`` returns daily rows grouped by model and
    serving provider. The serving provider is qualified as
    ``commandcode/<provider>`` so the unified store preserves the channel
    detail under the Command Code parent. ``tokensIn`` already includes cache
    reads and writes; ``cacheReadInputTokens`` is the cached-token subset.
    """

    platform = "commandcode"
    provider = "commandcode"
    version = "20261219T143759Z"

    def parse(self, path: Path) -> list[UsageRecord]:
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError) as exc:
            raise InputFileError(
                f"{path}: unable to read Command Code JSON: {exc}"
            ) from exc
        except json.JSONDecodeError as exc:
            raise DataValidationError(
                f"{path}: invalid JSON at line {exc.lineno}, "
                f"column {exc.colno}: {exc.msg}"
            ) from exc

        if not isinstance(payload, dict) or payload.get("success") is not True:
            raise DataValidationError(
                f"{path}: Command Code export is not a successful response"
            )

        rows = payload.get("data")
        if not isinstance(rows, list):
            raise DataValidationError(
                f"{path}: Command Code export is missing the data list"
            )

        totals: dict[tuple[str, str, str | None], list[int]] = defaultdict(
            lambda: [0, 0, 0]
        )
        parent_prefix = f"{self.provider}/"
        for index, row in enumerate(rows):
            location = f"{path}: data[{index}]"
            if not isinstance(row, dict):
                raise DataValidationError(f"{location}: usage row must be an object")

            raw_day = row.get("periodDate")
            if not isinstance(raw_day, str):
                raise DataValidationError(
                    f"{location}: periodDate must be an ISO YYYY-MM-DD string"
                )
            try:
                day = date_type.fromisoformat(raw_day.strip()).isoformat()
            except ValueError as exc:
                raise DataValidationError(
                    f"{location}: invalid periodDate {raw_day!r}"
                ) from exc

            input_tokens = _nonnegative_int(
                row.get("tokensIn"), "tokensIn", location
            )
            output_tokens = _nonnegative_int(
                row.get("tokensOut"), "tokensOut", location
            )
            cached_tokens = _nonnegative_int(
                row.get("cacheReadInputTokens"),
                "cacheReadInputTokens",
                location,
            )
            if cached_tokens > input_tokens:
                raise DataValidationError(
                    f"{location}: cacheReadInputTokens exceeds tokensIn"
                )

            raw_model = row.get("model")
            if raw_model is not None and not isinstance(raw_model, str):
                raise DataValidationError(f"{location}: model must be a string")
            model_id = resolve_model_id(raw_model)

            raw_provider = row.get("provider")
            if raw_provider is None or (
                isinstance(raw_provider, str) and not raw_provider.strip()
            ):
                provider = self.provider
            elif isinstance(raw_provider, str):
                candidate = raw_provider.strip().casefold()
                try:
                    validate_provider(candidate)
                except ValueError as exc:
                    raise DataValidationError(
                        f"{location}: invalid provider {raw_provider!r}: {exc}"
                    ) from exc
                provider = (
                    candidate
                    if candidate == self.provider
                    or candidate.startswith(parent_prefix)
                    else f"{parent_prefix}{candidate}"
                )
            else:
                raise DataValidationError(f"{location}: provider must be a string")

            totals[(day, provider, model_id)][0] += input_tokens
            totals[(day, provider, model_id)][1] += output_tokens
            totals[(day, provider, model_id)][2] += cached_tokens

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


ADAPTER = CommandCodeAdapter()
