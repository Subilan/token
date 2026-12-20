from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Iterator, Literal, Sequence

from .contracts import CLIENT_SCHEMA_VERSION, ClientUsageRecord
from .errors import DataValidationError, StoreError


BACKFILL_ADAPTER_PREFIX = "server-backfill:"


@dataclass(frozen=True, slots=True)
class HarnessSnapshot:
    harness: str
    adapter_version: str
    records: tuple[ClientUsageRecord, ...]
    source_path: str
    content_sha256: str


@dataclass(frozen=True, slots=True)
class AppliedSnapshot:
    harness: str
    adapter_version: str
    status: Literal["synced", "unchanged"]
    record_count: int
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    removed: int = 0


def snapshot_digest(snapshot: HarnessSnapshot) -> str:
    digest = hashlib.sha256()
    digest.update(snapshot.harness.encode("utf-8"))
    digest.update(b"\0")
    digest.update(snapshot.adapter_version.encode("utf-8"))
    digest.update(b"\0")
    for record in snapshot.records:
        digest.update(
            json.dumps(
                record.as_dict(),
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        )
        digest.update(b"\n")
    return digest.hexdigest()


class ClientUsageStore:
    """SQLite store keyed only by harness, day, and normalized model."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path).expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        try:
            connection = sqlite3.connect(self.path, timeout=30)
        except sqlite3.Error as exc:
            raise StoreError(f"{self.path}: unable to open store: {exc}") from exc
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 30000")
        try:
            yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        try:
            with self._connection() as connection:
                version = connection.execute("PRAGMA user_version").fetchone()[0]
                if version == 0:
                    connection.executescript(
                        """
                        CREATE TABLE usage_records (
                            harness TEXT NOT NULL,
                            date TEXT NOT NULL,
                            model_id TEXT NOT NULL,
                            input_tokens INTEGER NOT NULL CHECK (input_tokens >= 0),
                            output_tokens INTEGER NOT NULL CHECK (output_tokens >= 0),
                            cached_tokens INTEGER NOT NULL CHECK (cached_tokens >= 0),
                            adapter_version TEXT NOT NULL,
                            updated_at TEXT NOT NULL,
                            PRIMARY KEY (harness, date, model_id),
                            CHECK (cached_tokens <= input_tokens)
                        ) WITHOUT ROWID;

                        CREATE TABLE sync_log (
                            harness TEXT NOT NULL,
                            adapter_version TEXT NOT NULL,
                            content_sha256 TEXT NOT NULL,
                            source_path TEXT NOT NULL,
                            synced_at TEXT NOT NULL,
                            record_count INTEGER NOT NULL CHECK (record_count >= 0),
                            PRIMARY KEY (harness, adapter_version, content_sha256)
                        ) WITHOUT ROWID;

                        PRAGMA user_version = 1;
                        """
                    )
                    version = CLIENT_SCHEMA_VERSION
                if version != CLIENT_SCHEMA_VERSION:
                    raise StoreError(
                        f"{self.path}: unsupported client store schema version {version}; "
                        f"expected {CLIENT_SCHEMA_VERSION}"
                    )
        except StoreError:
            raise
        except sqlite3.Error as exc:
            raise StoreError(f"{self.path}: unable to initialize store: {exc}") from exc

    def apply_snapshots(
        self,
        snapshots: Sequence[HarnessSnapshot],
        *,
        synced_at: str | None = None,
    ) -> list[AppliedSnapshot]:
        """Replace each harness with its latest complete aggregate atomically."""

        if not snapshots:
            return []
        timestamp = synced_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
        results: list[AppliedSnapshot] = []
        try:
            with self._connection() as connection:
                connection.execute("BEGIN IMMEDIATE")
                try:
                    for snapshot in snapshots:
                        self._validate_snapshot(snapshot)
                        existing_full_rows = {
                            (row["date"], row["model_id"]): (
                                row["input_tokens"],
                                row["output_tokens"],
                                row["cached_tokens"],
                                row["adapter_version"],
                                row["updated_at"],
                            )
                            for row in connection.execute(
                                """
                                SELECT date, model_id, input_tokens,
                                       output_tokens, cached_tokens,
                                       adapter_version, updated_at
                                FROM usage_records
                                WHERE harness = ?
                                """,
                                (snapshot.harness,),
                            )
                        }
                        existing_values = {
                            key: value[:3]
                            for key, value in existing_full_rows.items()
                        }
                        live_values = {
                            (record.date, record.model_id): (
                                record.input_tokens,
                                record.output_tokens,
                                record.cached_tokens,
                            )
                            for record in snapshot.records
                        }
                        # One-time server-data attributions are explicitly
                        # namespaced by adapter_version. Keep them across normal
                        # local syncs unless a live record now covers the same
                        # (date, model) key.
                        preserved_full_rows = {
                            key: value
                            for key, value in existing_full_rows.items()
                            if key not in live_values
                            and value[3].startswith(BACKFILL_ADAPTER_PREFIX)
                        }
                        target_values = {
                            **live_values,
                            **{
                                key: value[:3]
                                for key, value in preserved_full_rows.items()
                            },
                        }
                        inserted = sum(
                            key not in existing_values for key in target_values
                        )
                        updated = sum(
                            key in existing_values and existing_values[key] != value
                            for key, value in target_values.items()
                        )
                        unchanged = sum(
                            key in existing_values and existing_values[key] == value
                            for key, value in target_values.items()
                        )
                        removed = sum(
                            key not in target_values for key in existing_values
                        )
                        live_metadata_changed = any(
                            existing_full_rows[key][3] != snapshot.adapter_version
                            for key in live_values
                            if key in existing_full_rows
                        )
                        is_unchanged = (
                            existing_values == target_values
                            and not live_metadata_changed
                        )

                        if is_unchanged:
                            connection.execute(
                                """
                                UPDATE usage_records
                                SET adapter_version = ?, updated_at = ?
                                WHERE harness = ?
                                  AND adapter_version NOT LIKE 'server-backfill:%'
                                """,
                                (snapshot.adapter_version, timestamp, snapshot.harness),
                            )
                        else:
                            connection.execute(
                                "DELETE FROM usage_records WHERE harness = ?",
                                (snapshot.harness,),
                            )
                            connection.executemany(
                                """
                                INSERT INTO usage_records (
                                    harness, date, model_id, input_tokens,
                                    output_tokens, cached_tokens,
                                    adapter_version, updated_at
                                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                                """,
                                [
                                    (
                                        record.harness,
                                        record.date,
                                        record.model_id,
                                        record.input_tokens,
                                        record.output_tokens,
                                        record.cached_tokens,
                                        snapshot.adapter_version,
                                        timestamp,
                                    )
                                    for record in snapshot.records
                                ],
                            )
                            if preserved_full_rows:
                                connection.executemany(
                                    """
                                    INSERT INTO usage_records (
                                        harness, date, model_id, input_tokens,
                                        output_tokens, cached_tokens,
                                        adapter_version, updated_at
                                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                                    """,
                                    [
                                        (
                                            snapshot.harness,
                                            key[0],
                                            key[1],
                                            value[0],
                                            value[1],
                                            value[2],
                                            value[3],
                                            value[4],
                                        )
                                        for key, value in preserved_full_rows.items()
                                    ],
                                )

                        connection.execute(
                            """
                            INSERT INTO sync_log (
                                harness, adapter_version, content_sha256,
                                source_path, synced_at, record_count
                            ) VALUES (?, ?, ?, ?, ?, ?)
                            ON CONFLICT (harness, adapter_version, content_sha256)
                            DO UPDATE SET
                                source_path = excluded.source_path,
                                synced_at = excluded.synced_at,
                                record_count = excluded.record_count
                            """,
                            (
                                snapshot.harness,
                                snapshot.adapter_version,
                                snapshot.content_sha256,
                                snapshot.source_path,
                                timestamp,
                                len(snapshot.records),
                            ),
                        )
                        results.append(
                            AppliedSnapshot(
                                harness=snapshot.harness,
                                adapter_version=snapshot.adapter_version,
                                status="unchanged" if is_unchanged else "synced",
                                record_count=len(snapshot.records),
                                inserted=inserted,
                                updated=updated,
                                unchanged=unchanged,
                                removed=removed,
                            )
                        )
                    connection.commit()
                except Exception:
                    connection.rollback()
                    raise
        except StoreError:
            raise
        except sqlite3.Error as exc:
            raise StoreError(f"{self.path}: failed to update store: {exc}") from exc
        return results

    @staticmethod
    def _validate_snapshot(snapshot: HarnessSnapshot) -> None:
        seen: set[tuple[str, str]] = set()
        for record in snapshot.records:
            if record.harness != snapshot.harness:
                raise DataValidationError(
                    f"{snapshot.harness}: adapter returned record for {record.harness!r}"
                )
            key = (record.date, record.model_id)
            if key in seen:
                raise DataValidationError(
                    f"{snapshot.harness}: duplicate aggregate for "
                    f"{record.date}/{record.model_id}"
                )
            seen.add(key)

    def records(self, *, harness: str | None = None) -> list[ClientUsageRecord]:
        parameters: tuple[object, ...] = ()
        where = ""
        if harness is not None:
            where = "WHERE harness = ?"
            parameters = (harness,)
        try:
            with self._connection() as connection:
                rows = connection.execute(
                    f"""
                    SELECT harness, date, model_id, input_tokens,
                           output_tokens, cached_tokens
                    FROM usage_records
                    {where}
                    ORDER BY harness, date, model_id
                    """,
                    parameters,
                ).fetchall()
        except sqlite3.Error as exc:
            raise StoreError(f"{self.path}: unable to read records: {exc}") from exc
        return [
            ClientUsageRecord(
                harness=row["harness"],
                date=row["date"],
                model_id=row["model_id"],
                input_tokens=row["input_tokens"],
                output_tokens=row["output_tokens"],
                cached_tokens=row["cached_tokens"],
            )
            for row in rows
        ]
