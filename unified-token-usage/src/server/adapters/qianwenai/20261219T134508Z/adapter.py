from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Sequence

from src.server.contracts import FileAdapter, UsageRecord
from src.server.errors import DataValidationError, InputFileError
from src.server.models import select_unambiguous_model


PLATFORM_TZ = timezone(timedelta(hours=8))
USAGE_TYPES = {
    "input_tokens": "input_tokens",
    "output_tokens": "output_tokens",
    "cached_tokens": "cached_tokens",
}


def _nonnegative_int(value: Any, field: str, location: str) -> int:
    if isinstance(value, bool):
        raise DataValidationError(f"{location}: {field} must be a non-negative integer")
    if isinstance(value, int):
        number = value
    elif isinstance(value, float) and value.is_integer():
        number = int(value)
    else:
        raise DataValidationError(
            f"{location}: {field} must be a non-negative integer, got {value!r}"
        )
    if number < 0:
        raise DataValidationError(
            f"{location}: {field} must be a non-negative integer, got {value!r}"
        )
    return number


class QianwenAiAdapter(FileAdapter):
    platform = "qianwenai"
    provider = "qianwen"
    version = "20261219T134508Z"

    def parse(self, path: Path) -> list[UsageRecord]:
        return self._parse(path, model_id=None)

    def parse_with_metadata(
        self, path: Path, *, metadata_paths: Sequence[Path] = ()
    ) -> list[UsageRecord]:
        raw_models: list[str] = []
        for metadata_path in metadata_paths:
            raw_models.extend(self._load_catalog_models(metadata_path))
        model_id = select_unambiguous_model(raw_models)
        return self._parse(path, model_id=model_id)

    @staticmethod
    def _load_catalog_models(path: Path) -> list[str]:
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError) as exc:
            raise InputFileError(
                f"{path}: unable to read Qianwen AI model metadata: {exc}"
            ) from exc
        except json.JSONDecodeError as exc:
            raise DataValidationError(
                f"{path}: invalid JSON at line {exc.lineno}, "
                f"column {exc.colno}: {exc.msg}"
            ) from exc

        models: Any = None
        if isinstance(payload, list):
            models = payload
        elif isinstance(payload, dict) and isinstance(payload.get("models"), list):
            models = payload["models"]
        elif isinstance(payload, dict):
            current: Any = payload
            for key in ("data", "DataV2", "data", "data"):
                if not isinstance(current, dict) or key not in current:
                    current = None
                    break
                current = current[key]
            if isinstance(current, list):
                models = current
        if not isinstance(models, list):
            raise DataValidationError(
                f"{path}: unsupported Qianwen AI model metadata shape"
            )

        result: list[str] = []
        for index, item in enumerate(models):
            if isinstance(item, str):
                name = item.strip()
            elif isinstance(item, dict):
                name_value = item.get("model") or item.get("modelName")
                name = name_value.strip() if isinstance(name_value, str) else ""
            else:
                name = ""
            if not name:
                raise DataValidationError(
                    f"{path}: model entry {index} must contain a non-empty model name"
                )
            result.append(name)
        return result

    def _parse(self, path: Path, *, model_id: str | None) -> list[UsageRecord]:
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError) as exc:
            raise InputFileError(f"{path}: unable to read Qianwen AI JSON: {exc}") from exc
        except json.JSONDecodeError as exc:
            raise DataValidationError(
                f"{path}: invalid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}"
            ) from exc

        if not isinstance(payload, dict) or payload.get("successResponse") is not True:
            raise DataValidationError(
                f"{path}: Qianwen AI export is not a successful response"
            )

        # Navigate the provider's fixed envelope while keeping malformed responses
        # as format errors rather than leaking KeyError/TypeError.
        current: Any = payload
        for key in ("data", "DataV2", "data", "data"):
            if not isinstance(current, dict) or key not in current:
                raise DataValidationError(f"{path}: missing Qianwen AI envelope field {key!r}")
            current = current[key]
        origin_data = current.get("originData") if isinstance(current, dict) else None
        if not isinstance(origin_data, list):
            raise DataValidationError(f"{path}: missing Qianwen AI originData list")

        series_by_type: dict[str, dict[int, int]] = {}
        for series_index, series in enumerate(origin_data):
            location = f"{path}: originData[{series_index}]"
            if not isinstance(series, dict):
                raise DataValidationError(f"{location}: series must be an object")
            labels = series.get("labels")
            if not isinstance(labels, dict):
                raise DataValidationError(f"{location}: labels must be an object")
            usage_type = labels.get("usage_type")
            if usage_type not in USAGE_TYPES:
                continue
            if usage_type in series_by_type:
                raise DataValidationError(
                    f"{location}: duplicate usage_type {usage_type!r}"
                )
            points = series.get("points")
            if not isinstance(points, list):
                raise DataValidationError(f"{location}: points must be a list")

            values: dict[int, int] = {}
            for point_index, point in enumerate(points):
                point_location = f"{location}.points[{point_index}]"
                if not isinstance(point, dict):
                    raise DataValidationError(f"{point_location}: point must be an object")
                timestamp = point.get("timestamp")
                if isinstance(timestamp, bool) or not isinstance(timestamp, int):
                    raise DataValidationError(
                        f"{point_location}: timestamp must be epoch milliseconds"
                    )
                if timestamp in values:
                    raise DataValidationError(
                        f"{point_location}: duplicate timestamp {timestamp}"
                    )
                values[timestamp] = _nonnegative_int(
                    point.get("value"), "value", point_location
                )
            series_by_type[usage_type] = values

        missing_types = sorted(set(USAGE_TYPES) - set(series_by_type))
        if missing_types:
            raise DataValidationError(
                f"{path}: missing Qianwen AI usage types: {', '.join(missing_types)}"
            )

        timestamp_sets = [set(values) for values in series_by_type.values()]
        first_timestamps = timestamp_sets[0]
        if any(timestamps != first_timestamps for timestamps in timestamp_sets[1:]):
            raise DataValidationError(
                f"{path}: token usage series do not share the same timestamps"
            )

        totals: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
        for timestamp in sorted(first_timestamps):
            try:
                day = datetime.fromtimestamp(
                    timestamp / 1000, PLATFORM_TZ
                ).date().isoformat()
            except (OverflowError, OSError, ValueError) as exc:
                raise DataValidationError(
                    f"{path}: invalid epoch-millisecond timestamp {timestamp}"
                ) from exc
            totals[day][0] += series_by_type["input_tokens"][timestamp]
            totals[day][1] += series_by_type["output_tokens"][timestamp]
            totals[day][2] += series_by_type["cached_tokens"][timestamp]

        records: list[UsageRecord] = []
        for day, (input_tokens, output_tokens, cached_tokens) in sorted(totals.items()):
            if cached_tokens > input_tokens:
                raise DataValidationError(
                    f"{path}: {day} cached_tokens exceeds input_tokens"
                )
            records.append(
                UsageRecord(
                    platform=self.platform,
                    date=day,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    cached_tokens=cached_tokens,
                    model_id=model_id,
                    provider=self.provider,
                )
            )
        return records


ADAPTER = QianwenAiAdapter()
