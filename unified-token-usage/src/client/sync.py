from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Mapping, Sequence

from .adapters import DEFAULT_ADAPTERS
from .contracts import ClientUsageRecord, HarnessAdapter
from .errors import AdapterError
from .store import (
    AppliedSnapshot,
    ClientUsageStore,
    HarnessSnapshot,
    snapshot_digest,
)


@dataclass(frozen=True, slots=True)
class HarnessSyncReport:
    harness: str
    adapter_version: str
    status: Literal["synced", "unchanged", "missing"]
    record_count: int = 0
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    removed: int = 0


@dataclass(frozen=True, slots=True)
class SyncReport:
    harnesses: tuple[HarnessSyncReport, ...]


def _aggregate(
    adapter: HarnessAdapter,
    records: Sequence[ClientUsageRecord],
) -> tuple[ClientUsageRecord, ...]:
    totals: dict[tuple[str, str], list[int]] = {}
    for record in records:
        if record.harness != adapter.harness:
            raise AdapterError(
                f"{adapter.harness}: adapter returned record for {record.harness!r}"
            )
        key = (record.date, record.model_id)
        values = totals.setdefault(key, [0, 0, 0])
        values[0] += record.input_tokens
        values[1] += record.output_tokens
        values[2] += record.cached_tokens

    aggregated = [
        ClientUsageRecord(
            harness=adapter.harness,
            date=day,
            model_id=model_id,
            input_tokens=values[0],
            output_tokens=values[1],
            cached_tokens=values[2],
        )
        for (day, model_id), values in sorted(totals.items())
        if values[0] or values[1] or values[2]
    ]
    return tuple(aggregated)


def sync_usage(
    store: ClientUsageStore,
    *,
    home: Path | str | None = None,
    adapters: Sequence[HarnessAdapter] = DEFAULT_ADAPTERS,
    source_overrides: Mapping[str, Sequence[Path | str]] | None = None,
    synced_at: str | None = None,
) -> SyncReport:
    """Scan every harness convention and atomically publish its latest aggregate."""

    resolved_home = Path(home).expanduser().resolve() if home is not None else Path.home()
    overrides = {
        harness: tuple(Path(path).expanduser().resolve() for path in paths)
        for harness, paths in (source_overrides or {}).items()
    }
    known_harnesses = {adapter.harness for adapter in adapters}
    unknown = sorted(set(overrides) - known_harnesses)
    if unknown:
        raise AdapterError(f"unknown harness override(s): {', '.join(unknown)}")

    missing_reports: list[HarnessSyncReport] = []
    snapshots: list[HarnessSnapshot] = []
    for adapter in adapters:
        if adapter.harness in overrides:
            candidates = overrides[adapter.harness]
            missing_override = [path for path in candidates if not path.exists()]
            if missing_override:
                raise AdapterError(
                    f"{adapter.harness}: source path does not exist: "
                    + ", ".join(str(path) for path in missing_override)
                )
            paths = candidates
        else:
            paths = tuple(adapter.convention_paths(resolved_home))
        existing = tuple(path for path in paths if path.exists())
        if not existing:
            missing_reports.append(
                HarnessSyncReport(
                    harness=adapter.harness,
                    adapter_version=adapter.version,
                    status="missing",
                )
            )
            continue

        aggregated = _aggregate(adapter, tuple(adapter.collect(existing)))
        snapshot = HarnessSnapshot(
            harness=adapter.harness,
            adapter_version=adapter.version,
            records=aggregated,
            source_path=",".join(str(path) for path in existing),
            content_sha256="",
        )
        snapshot = HarnessSnapshot(
            harness=snapshot.harness,
            adapter_version=snapshot.adapter_version,
            records=snapshot.records,
            source_path=snapshot.source_path,
            content_sha256=snapshot_digest(snapshot),
        )
        snapshots.append(snapshot)

    applied: list[AppliedSnapshot] = store.apply_snapshots(
        snapshots, synced_at=synced_at
    )
    reports = [
        HarnessSyncReport(
            harness=item.harness,
            adapter_version=item.adapter_version,
            status=item.status,
            record_count=item.record_count,
            inserted=item.inserted,
            updated=item.updated,
            unchanged=item.unchanged,
            removed=item.removed,
        )
        for item in applied
    ]
    reports.extend(missing_reports)
    order = {adapter.harness: index for index, adapter in enumerate(adapters)}
    reports.sort(key=lambda report: order[report.harness])
    return SyncReport(harnesses=tuple(reports))
