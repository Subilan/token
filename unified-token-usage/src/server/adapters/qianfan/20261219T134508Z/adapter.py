from __future__ import annotations

import csv
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from src.server.contracts import FileAdapter, UsageRecord
from src.server.errors import DataValidationError, InputFileError
from src.server.models import resolve_model_id


REQUIRED_COLUMNS = {
    "时间",
    "输入 Token",
    "输出 Token",
    "缓存命中 Token",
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


class QianfanAdapter(FileAdapter):
    platform = "qianfan"
    provider = "baidu-qianfan"
    version = "20261219T134508Z"

    def parse(self, path: Path) -> list[UsageRecord]:
        try:
            handle = path.open("r", encoding="utf-8-sig", newline="")
        except (OSError, UnicodeDecodeError) as exc:
            raise InputFileError(f"{path}: unable to read Qianfan CSV: {exc}") from exc

        totals: dict[tuple[str, str | None], list[int]] = defaultdict(
            lambda: [0, 0, 0]
        )
        with handle:
            reader = csv.DictReader(handle)
            fieldnames = set(reader.fieldnames or [])
            missing = sorted(REQUIRED_COLUMNS - fieldnames)
            if missing:
                raise DataValidationError(
                    f"{path}: missing Qianfan columns: {', '.join(missing)}"
                )

            for row_number, row in enumerate(reader, start=2):
                location = f"{path}: row {row_number}"
                if not any((value or "").strip() for value in row.values()):
                    continue

                raw_time = (row.get("时间") or "").strip()
                try:
                    day = datetime.strptime(raw_time, "%Y-%m-%d %H:%M:%S").date().isoformat()
                except ValueError as exc:
                    raise DataValidationError(
                        f"{location}: invalid Qianfan time {raw_time!r}"
                    ) from exc

                input_tokens = _nonnegative_int(row.get("输入 Token"), "输入 Token", location)
                output_tokens = _nonnegative_int(
                    row.get("输出 Token"), "输出 Token", location
                )
                cached_tokens = _nonnegative_int(
                    row.get("缓存命中 Token"), "缓存命中 Token", location
                )
                if cached_tokens > input_tokens:
                    raise DataValidationError(
                        f"{location}: 缓存命中 Token exceeds 输入 Token"
                    )

                raw_model = (row.get("模型/工具") or "").strip() or None
                model_id = resolve_model_id(raw_model)
                totals[(day, model_id)][0] += input_tokens
                totals[(day, model_id)][1] += output_tokens
                totals[(day, model_id)][2] += cached_tokens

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


ADAPTER = QianfanAdapter()
