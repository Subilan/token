from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal, Sequence

from .contracts import FileAdapter, InputSource, UsageRecord
from .errors import DataValidationError, InputFileError
from .models import effective_model_id, normalize_fallback_model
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
    removed: int = 0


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

    @property
    def removed(self) -> int:
        return sum(item.removed for item in self.sources)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise InputFileError(f"{path}: unable to read input file: {exc}") from exc
    return digest.hexdigest()


def _source_digest(
    path: Path,
    metadata_paths: Sequence[Path],
    fallback_model: str | None,
) -> str:
    """Hash every explicit input that can affect the resulting rows."""

    digest = hashlib.sha256()
    for label, item in [
        (b"input", path),
        *((b"metadata", metadata) for metadata in metadata_paths),
    ]:
        digest.update(label)
        digest.update(b"\0")
        digest.update(_sha256_file(item).encode("ascii"))
        digest.update(b"\0")
    digest.update(b"fallback\0")
    digest.update((fallback_model or "unknown").encode("utf-8"))
    return digest.hexdigest()


def ingest_sources(
    sources: Sequence[InputSource],
    *,
    store: UsageStore,
    registry: AdapterRegistry | None = None,
    force: bool = False,
    fallback_model: str | None = None,
) -> IngestReport:
    """Parse explicit input pairs and incrementally apply them to ``store``.

    All selected files are resolved, parsed, and validated before any database
    change, so a malformed input cannot partially commit a batch.
    """

    adapter_registry = registry or AdapterRegistry()
    try:
        normalized_fallback = normalize_fallback_model(fallback_model)
    except ValueError as exc:
        raise DataValidationError(str(exc)) from exc
    reports: list[SourceReport | None] = [None] * len(sources)
    prepared: list[PreparedSource] = []
    prepared_indexes: list[int] = []

    for index, source in enumerate(sources):
        adapter = adapter_registry.resolve(source.platform_format)
        path = source.path
        if not path.exists() or not path.is_file():
            raise InputFileError(f"{path}: input path is not an existing file")
        for metadata_path in source.metadata_paths:
            if not metadata_path.exists() or not metadata_path.is_file():
                raise InputFileError(
                    f"{metadata_path}: metadata path is not an existing file"
                )
        digest = _source_digest(path, source.metadata_paths, normalized_fallback)

        if not force and store.has_ingestion(adapter.platform, adapter.version, digest):
            reports[index] = SourceReport(
                source=source,
                platform=adapter.platform,
                adapter_version=adapter.version,
                content_sha256=digest,
                status="skipped_duplicate",
            )
            continue

        parsed = tuple(
            adapter.parse_with_metadata(path, metadata_paths=source.metadata_paths)
        )
        resolved_records = _resolve_adapter_records(
            adapter=adapter,
            path=path,
            records=parsed,
            fallback_model=normalized_fallback,
        )
        prepared.append(
            PreparedSource(
                source=source,
                adapter=adapter,
                content_sha256=digest,
                records=resolved_records,
            )
        )
        prepared_indexes.append(index)

    applied = store.apply_batch(prepared, force=force)
    for index, result in zip(prepared_indexes, applied, strict=True):
        reports[index] = _report_from_applied(result)

    if any(report is None for report in reports):
        raise RuntimeError("internal error: source report was not populated")
    return IngestReport(sources=tuple(report for report in reports if report is not None))


def _resolve_adapter_records(
    *,
    adapter: FileAdapter,
    path: Path,
    records: Sequence[UsageRecord],
    fallback_model: str | None,
) -> tuple[UsageRecord, ...]:
    resolved: list[UsageRecord] = []
    for record in records:
        if not isinstance(record, UsageRecord):
            raise DataValidationError(
                f"{path}: adapter returned {type(record).__name__}, expected UsageRecord"
            )
        updates: dict[str, str] = {}
        if record.model_id is None:
            updates["model_id"] = effective_model_id(
                record.model_id, fallback_model
            )
        if record.provider is None:
            updates["provider"] = adapter.provider or adapter.platform
        resolved.append(replace(record, **updates) if updates else record)
    _validate_adapter_records(adapter.platform, path, resolved)
    return tuple(resolved)


def _validate_adapter_records(
    platform: str, path: Path, records: Sequence[UsageRecord]
) -> None:
    keys: set[tuple[str, str | None, str | None]] = set()
    for record in records:
        if record.platform != platform:
            raise DataValidationError(
                f"{path}: adapter {platform!r} returned platform {record.platform!r}"
            )
        key = (record.date, record.provider, record.model_id)
        if key in keys:
            provider_description = record.provider or "<unresolved>"
            model_description = record.model_id or "<unresolved>"
            raise DataValidationError(
                f"{path}: adapter {platform!r} returned duplicate "
                f"date/provider/model "
                f"{record.date}/{provider_description}/{model_description}"
            )
        keys.add(key)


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
        removed=result.removed,
    )
