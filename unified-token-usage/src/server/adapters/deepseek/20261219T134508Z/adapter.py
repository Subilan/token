from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.server.contracts import FileAdapter, UsageRecord
from src.server.errors import DataValidationError, InputFileError
from src.server.models import resolve_model_id


PLATFORM_TZ = timezone(timedelta(hours=8))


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


class DeepSeekAdapter(FileAdapter):
    platform = "deepseek"
    provider = "deepseek"
    version = "20261219T134508Z"

    def parse(self, path: Path) -> list[UsageRecord]:
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError) as exc:
            raise InputFileError(f"{path}: unable to read DeepSeek JSON: {exc}") from exc
        except json.JSONDecodeError as exc:
            raise DataValidationError(
                f"{path}: invalid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}"
            ) from exc

        if not isinstance(payload, dict):
            raise DataValidationError(f"{path}: DeepSeek export must be a JSON object")
        if payload.get("code") != 0:
            raise DataValidationError(
                f"{path}: DeepSeek export returned code {payload.get('code')!r}"
            )

        data = payload.get("data")
        if not isinstance(data, dict) or data.get("biz_code") != 0:
            raise DataValidationError(
                f"{path}: DeepSeek export has invalid or unsuccessful data envelope"
            )
        biz_data = data.get("biz_data")
        if not isinstance(biz_data, dict):
            raise DataValidationError(f"{path}: missing DeepSeek biz_data object")

        series_list = biz_data.get("series")
        if series_list is None and isinstance(biz_data.get("data"), list):
            # The cost endpoint has the same platform format but only cost fields.
            # Cost is intentionally outside the unified format, so it emits no rows.
            cost_blocks = biz_data["data"]
            if all(
                isinstance(block, dict)
                and "currency" in block
                and isinstance(block.get("series"), list)
                for block in cost_blocks
            ):
                return []

        if not isinstance(series_list, list):
            raise DataValidationError(
                f"{path}: missing DeepSeek biz_data.series (expected an amount export)"
            )

        totals: dict[tuple[str, str | None], list[int]] = defaultdict(
            lambda: [0, 0, 0]
        )
        for series_index, series in enumerate(series_list):
            if not isinstance(series, dict):
                raise DataValidationError(
                    f"{path}: series[{series_index}] must be an object"
                )
            buckets = series.get("buckets")
            if not isinstance(buckets, list):
                raise DataValidationError(
                    f"{path}: series[{series_index}].buckets must be a list"
                )
            raw_model = series.get("model")
            if raw_model is not None and not isinstance(raw_model, str):
                raise DataValidationError(
                    f"{path}: series[{series_index}].model must be a string"
                )
            model_id = resolve_model_id(raw_model, vendor_hint=self.platform)

            for bucket_index, bucket in enumerate(buckets):
                location = f"{path}: series[{series_index}].buckets[{bucket_index}]"
                if not isinstance(bucket, dict):
                    raise DataValidationError(f"{location}: bucket must be an object")
                timestamp = bucket.get("time")
                if isinstance(timestamp, bool) or not isinstance(timestamp, int):
                    raise DataValidationError(
                        f"{location}: time must be an epoch-seconds integer"
                    )
                try:
                    day = datetime.fromtimestamp(timestamp, PLATFORM_TZ).date().isoformat()
                except (OverflowError, OSError, ValueError) as exc:
                    raise DataValidationError(
                        f"{location}: invalid epoch timestamp {timestamp!r}"
                    ) from exc

                usage = bucket.get("usage")
                if not isinstance(usage, dict):
                    raise DataValidationError(f"{location}: usage must be an object")
                cache_hit = _nonnegative_int(
                    usage.get("PROMPT_CACHE_HIT_TOKEN"),
                    "PROMPT_CACHE_HIT_TOKEN",
                    location,
                )
                cache_miss = _nonnegative_int(
                    usage.get("PROMPT_CACHE_MISS_TOKEN"),
                    "PROMPT_CACHE_MISS_TOKEN",
                    location,
                )
                response = _nonnegative_int(
                    usage.get("RESPONSE_TOKEN"), "RESPONSE_TOKEN", location
                )

                # DeepSeek splits prompt input into cache hit and miss.
                totals[(day, model_id)][0] += cache_hit + cache_miss
                totals[(day, model_id)][1] += response
                totals[(day, model_id)][2] += cache_hit

        return [
            UsageRecord(
                platform=self.platform,
                date=day,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cached_tokens=cached_tokens,
                model_id=model_id,
                provider=self.provider,
            )
            for (day, model_id), (
                input_tokens,
                output_tokens,
                cached_tokens,
            ) in sorted(
                totals.items(),
                key=lambda item: (item[0][0], item[0][1] or ""),
            )
        ]


ADAPTER = DeepSeekAdapter()
