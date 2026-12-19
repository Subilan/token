from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Sequence

from .contracts import InputSource, UsageRecord
from .errors import DataValidationError, InputFileError
from .registry import AdapterRegistry
from .store import AppliedSource, PreparedSource, UsageStore


@dataclass(frozen=True, slots=True)
class SourceReport:
    source: InputSource
    platform: str
    adapter_version: str
    content_sha256: str
    status: Literal["ingested", "skipped_duplicate"]
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0


@dataclass(frozen=True, slots=True)
class IngestReport:
    sources: tuple[SourceReport, ...]

    @property
    def inserted(self) -> int:
        return sum(item.inserted for item in self.sources)

    @property
    def updated(self) -> int:
        return sum(item.updated for item in self.sources)

    @property
    def unchanged(self) -> int:
        return sum(item.unchanged for item in self.sources)

    @property
    def skipped(self) -> int:
        return sum(item.status == "skipped_duplicate" for item in self.sources)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise InputFileError(f"{path}: unable to read input file: {exc}") from exc
    return digest.hexdigest()


def ingest_sources(
    sources: Sequence[InputSource],
    *,
    store: UsageStore,
    registry: AdapterRegistry | None = None,
    force: bool = False,
) -> IngestReport:
    """Parse explicit input pairs and incrementally apply them to ``store``.

    All selected files are resolved, parsed, and validated before any database
    change, so a malformed input cannot partially commit a batch.
    """

    adapter_registry = registry or AdapterRegistry()
    reports: list[SourceReport | None] = [None] * len(sources)
    prepared: list[PreparedSource] = []
    prepared_indexes: list[int] = []

    for index, source in enumerate(sources):
        adapter = adapter_registry.resolve(source.platform_format)
        path = source.path
        if not path.exists() or not path.is_file():
            raise InputFileError(f"{path}: input path is not an existing file")
        digest = _sha256_file(path)

        if not force and store.has_ingestion(adapter.platform, adapter.version, digest):
            reports[index] = SourceReport(
                source=source,
                platform=adapter.platform,
                adapter_version=adapter.version,
                content_sha256=digest,
                status="skipped_duplicate",
            )
            continue

        parsed = tuple(adapter.parse(path))
        _validate_adapter_records(adapter.platform, path, parsed)
        prepared.append(
            PreparedSource(
                source=source,
                adapter=adapter,
                content_sha256=digest,
                records=parsed,
            )
        )
        prepared_indexes.append(index)

    applied = store.apply_batch(prepared, force=force)
    for index, result in zip(prepared_indexes, applied, strict=True):
        reports[index] = _report_from_applied(result)

    if any(report is None for report in reports):
        raise RuntimeError("internal error: source report was not populated")
    return IngestReport(sources=tuple(report for report in reports if report is not None))


def _validate_adapter_records(
    platform: str, path: Path, records: Sequence[UsageRecord]
) -> None:
    dates: set[str] = set()
    for record in records:
        if not isinstance(record, UsageRecord):
            raise DataValidationError(
                f"{path}: adapter returned {type(record).__name__}, expected UsageRecord"
            )
        if record.platform != platform:
            raise DataValidationError(
                f"{path}: adapter {platform!r} returned platform {record.platform!r}"
            )
        if record.date in dates:
            raise DataValidationError(
                f"{path}: adapter {platform!r} returned duplicate date {record.date}"
            )
        dates.add(record.date)


def _report_from_applied(result: AppliedSource) -> SourceReport:
    return SourceReport(
        source=result.source,
        platform=result.platform,
        adapter_version=result.adapter_version,
        content_sha256=result.content_sha256,
        status=result.status,
        inserted=result.inserted,
        updated=result.updated,
        unchanged=result.unchanged,
    )
