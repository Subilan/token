from __future__ import annotations

import csv
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from src.server.cli import main
from src.server.contracts import InputSource
from src.server.errors import DataValidationError
from src.server.pipeline import ingest_sources
from src.server.store import UsageStore, write_unified_export


OPENCODE_HEADER = (
    "day,user_type,user_id,user_name,provider,model,requests,input_tokens,"
    "output_tokens,cache_read_tokens,cache_write_5m_tokens,"
    "cache_write_1h_tokens,cost_micro_cents,cost_usd\n"
)


class PipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        self.store = UsageStore(self.root / "usage.sqlite3")

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def _write_opencode(self, name: str, rows: list[str]) -> Path:
        path = self.root / name
        path.write_text(OPENCODE_HEADER + "".join(rows), encoding="utf-8")
        return path

    def _write_qianfan(self, name: str, rows: list[str]) -> Path:
        path = self.root / name
        path.write_text(
            "时间,模型/工具,输入 Token,输出 Token,缓存命中 Token,消耗积分\n"
            + "".join(rows),
            encoding="utf-8",
        )
        return path

    def test_incremental_update_dedup_and_cross_platform_identity(self) -> None:
        opencode = self._write_opencode(
            "opencode.csv",
            [
                "2026-10-18,m,,,p,m,1,100,20,50,0,0,1,0\n",
            ],
        )
        qianfan = self._write_qianfan(
            "qianfan.csv",
            ["2026-10-18 01:02:03,m,10,2,4,0.1\n"],
        )
        sources = [
            InputSource(opencode, "opencode"),
            InputSource(qianfan, "qianfan"),
        ]

        first = ingest_sources(sources, store=self.store)
        self.assertEqual((first.inserted, first.updated, first.skipped), (2, 0, 0))
        self.assertEqual(len(self.store.records()), 2)

        duplicate = ingest_sources(sources, store=self.store)
        self.assertEqual(
            (duplicate.inserted, duplicate.updated, duplicate.skipped), (0, 0, 2)
        )
        self.assertEqual(len(self.store.records()), 2)

        opencode.write_text(
            OPENCODE_HEADER
            + "2026-10-18,m,,,p,m,1,200,30,70,0,0,1,0\n"
            + "2026-10-19,m,,,p,m,1,5,2,1,0,0,1,0\n",
            encoding="utf-8",
        )
        changed = ingest_sources([InputSource(opencode, "opencode")], store=self.store)
        self.assertEqual((changed.inserted, changed.updated, changed.unchanged), (1, 1, 0))

        records = self.store.records()
        self.assertEqual(
            [
                (record.platform, record.provider, record.date)
                for record in records
            ],
            [
                ("opencode", "p", "2026-10-18"),
                ("opencode", "p", "2026-10-19"),
                ("qianfan", "baidu-qianfan", "2026-10-18"),
            ],
        )
        self.assertEqual(records[0].input_tokens, 270)
        self.assertEqual(records[2].input_tokens, 10)

    def test_failed_batch_does_not_partially_commit(self) -> None:
        valid = self._write_qianfan(
            "valid.csv", ["2026-11-26 01:02:03,m,10,2,4,0.1\n"]
        )
        invalid = self.root / "invalid.json"
        invalid.write_text('{"code": 1, "data": {}}', encoding="utf-8")

        with self.assertRaises(DataValidationError):
            ingest_sources(
                [
                    InputSource(valid, "qianfan"),
                    InputSource(invalid, "deepseek"),
                ],
                store=self.store,
            )

        self.assertEqual(self.store.records(), [])

    def test_force_reimport_is_idempotent(self) -> None:
        path = self._write_qianfan(
            "qianfan.csv", ["2026-11-26 01:02:03,m,10,2,4,0.1\n"]
        )
        source = [InputSource(path, "qianfan")]
        ingest_sources(source, store=self.store)

        forced = ingest_sources(source, store=self.store, force=True)

        self.assertEqual((forced.inserted, forced.updated, forced.unchanged), (0, 0, 1))
        self.assertEqual(len(self.store.records()), 1)

    def test_exports_contain_only_canonical_fields(self) -> None:
        path = self._write_qianfan(
            "qianfan.csv", ["2026-11-26 01:02:03,m,10,2,4,0.1\n"]
        )
        ingest_sources([InputSource(path, "qianfan")], store=self.store)
        jsonl = self.root / "out.jsonl"
        csv_path = self.root / "out.csv"

        self.assertEqual(write_unified_export(self.store, jsonl), 1)
        self.assertEqual(write_unified_export(self.store, csv_path), 1)

        line = json.loads(jsonl.read_text(encoding="utf-8"))
        self.assertEqual(
            line,
            {
                "platform": "qianfan",
                "provider": "baidu-qianfan",
                "date": "2026-11-26",
                "model_id": "unknown",
                "input_tokens": 10,
                "output_tokens": 2,
                "cached_tokens": 4,
            },
        )
        with csv_path.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            self.assertEqual(
                reader.fieldnames,
                [
                    "platform",
                    "provider",
                    "date",
                    "model_id",
                    "input_tokens",
                    "output_tokens",
                    "cached_tokens",
                ],
            )
            expected_row = {key: str(value) for key, value in line.items()}
            self.assertEqual(list(reader), [expected_row])

    def test_cli_consumes_explicit_path_format_pairs(self) -> None:
        path = self._write_qianfan(
            "qianfan.csv", ["2026-11-26 01:02:03,m,10,2,4,0.1\n"]
        )
        store_path = self.root / "cli.sqlite3"
        output = self.root / "cli.jsonl"

        stdout = io.StringIO()
        with redirect_stdout(stdout):
            ingest_code = main(
                [
                    "ingest",
                    "--store",
                    str(store_path),
                    "--input",
                    str(path),
                    "qianfan",
                ]
            )
            export_code = main(
                [
                    "export",
                    "--store",
                    str(store_path),
                    "--output",
                    str(output),
                ]
            )

        self.assertEqual((ingest_code, export_code), (0, 0))
        self.assertEqual(len(output.read_text(encoding="utf-8").splitlines()), 1)

    def test_unknown_model_uses_fallback_or_unknown(self) -> None:
        path = self._write_qianfan(
            "unresolved.csv", ["2026-11-26 01:02:03,custom-model,10,2,4,0.1\n"]
        )
        source = [InputSource(path, "qianfan")]

        ingest_sources(source, store=self.store)
        self.assertEqual(self.store.records()[0].model_id, "unknown")

        ingest_sources(
            source,
            store=self.store,
            force=True,
            fallback_model="deepseek/deepseek-v4.1-flash",
        )
        self.assertEqual(
            self.store.records()[0].model_id, "deepseek/deepseek-v4.1-flash"
        )

    def test_multiple_models_are_stored_separately_and_stale_rows_are_removed(self) -> None:
        path = self._write_qianfan(
            "models.csv",
            [
                "2026-11-26 01:02:03,deepseek-v4.1-flash-1017,10,2,4,0.1\n",
                "2026-11-26 02:03:04,glm-5.3,20,3,5,0.2\n",
            ],
        )
        source = [InputSource(path, "qianfan")]

        ingest_sources(source, store=self.store)
        records = self.store.records()
        self.assertEqual(
            [(record.model_id, record.input_tokens) for record in records],
            [
                ("deepseek/deepseek-v4.1-flash-1017", 10),
                ("zhipu/glm-5.3", 20),
            ],
        )

        path.write_text(
            "时间,模型/工具,输入 Token,输出 Token,缓存命中 Token,消耗积分\n"
            "2026-11-26 01:02:03,glm-5.3,30,4,6,0.3\n",
            encoding="utf-8",
        )
        result = ingest_sources(source, store=self.store)

        self.assertEqual(result.removed, 1)
        self.assertEqual(
            [(record.model_id, record.input_tokens) for record in self.store.records()],
            [("zhipu/glm-5.3", 30)],
        )

    def test_qianwenai_metadata_is_explicit_and_changes_are_reingested(self) -> None:
        data_path = self.root / "data.json"
        models_path = self.root / "models.json"
        origin = []
        for usage_type, value in (
            ("input_tokens", 100),
            ("output_tokens", 10),
            ("cached_tokens", 80),
        ):
            origin.append(
                {
                    "labels": {"usage_type": usage_type},
                    "points": [{"timestamp": 1794412800000, "value": value}],
                }
            )
        data_path.write_text(
            json.dumps(
                {
                    "successResponse": True,
                    "data": {
                        "DataV2": {
                            "data": {"data": {"originData": origin}}
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        models_path.write_text(
            json.dumps(
                {
                    "successResponse": True,
                    "data": {
                        "DataV2": {
                            "data": {
                                "data": ["deepseek-v4.1-flash-1017"]
                            }
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        source = [
            InputSource(
                data_path,
                "qianwenai",
                metadata_paths=(models_path,),
            )
        ]

        first = ingest_sources(source, store=self.store)
        self.assertEqual(first.inserted, 1)
        self.assertEqual(
            self.store.records()[0].model_id,
            "deepseek/deepseek-v4.1-flash-1017",
        )

        models_path.write_text(
            json.dumps(
                {
                    "data": {
                        "DataV2": {
                            "data": {
                                "data": ["unknown-provider-model"]
                            }
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        second = ingest_sources(
            source,
            store=self.store,
            fallback_model="deepseek/deepseek-v4.1-flash",
        )
        self.assertEqual((second.inserted, second.removed), (1, 1))
        self.assertEqual(
            self.store.records()[0].model_id, "deepseek/deepseek-v4.1-flash"
        )

    def test_schema_v1_is_migrated_with_unknown_models(self) -> None:
        old_store_path = self.root / "v1.sqlite3"
        connection = sqlite3.connect(old_store_path)
        connection.executescript(
            """
            CREATE TABLE usage_records (
                platform TEXT NOT NULL,
                date TEXT NOT NULL,
                input_tokens INTEGER NOT NULL,
                output_tokens INTEGER NOT NULL,
                cached_tokens INTEGER NOT NULL,
                adapter_version TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (platform, date)
            ) WITHOUT ROWID;
            INSERT INTO usage_records VALUES (
                'qianfan', '2026-11-26', 10, 2, 4, 'old', 'old'
            );
            CREATE TABLE ingestion_log (
                platform TEXT NOT NULL,
                adapter_version TEXT NOT NULL,
                content_sha256 TEXT NOT NULL,
                source_path TEXT NOT NULL,
                ingested_at TEXT NOT NULL,
                record_count INTEGER NOT NULL,
                PRIMARY KEY (platform, adapter_version, content_sha256)
            ) WITHOUT ROWID;
            PRAGMA user_version = 1;
            """
        )
        connection.close()

        migrated = UsageStore(old_store_path)

        self.assertEqual(
            [(record.date, record.model_id) for record in migrated.records()],
            [("2026-11-26", "unknown")],
        )
        self.assertEqual(migrated.records()[0].provider, "baidu-qianfan")
        with sqlite3.connect(old_store_path) as check:
            self.assertEqual(check.execute("PRAGMA user_version").fetchone()[0], 3)
        check.close()

    def test_schema_v2_is_migrated_with_provider_backfill(self) -> None:
        old_store_path = self.root / "v2.sqlite3"
        connection = sqlite3.connect(old_store_path)
        connection.executescript(
            """
            CREATE TABLE usage_records (
                platform TEXT NOT NULL,
                date TEXT NOT NULL,
                model_id TEXT NOT NULL,
                input_tokens INTEGER NOT NULL,
                output_tokens INTEGER NOT NULL,
                cached_tokens INTEGER NOT NULL,
                adapter_version TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (platform, date, model_id)
            ) WITHOUT ROWID;
            INSERT INTO usage_records VALUES (
                'qianwenai', '2026-11-26', 'deepseek/deepseek-v4.1-flash-1017',
                10, 2, 4, 'old', 'old'
            );
            CREATE TABLE ingestion_log (
                platform TEXT NOT NULL,
                adapter_version TEXT NOT NULL,
                content_sha256 TEXT NOT NULL,
                source_path TEXT NOT NULL,
                ingested_at TEXT NOT NULL,
                record_count INTEGER NOT NULL,
                PRIMARY KEY (platform, adapter_version, content_sha256)
            ) WITHOUT ROWID;
            PRAGMA user_version = 2;
            """
        )
        connection.close()

        migrated = UsageStore(old_store_path)

        self.assertEqual(
            [
                (record.platform, record.provider, record.model_id)
                for record in migrated.records()
            ],
            [
                (
                    "qianwenai",
                    "qianwen",
                    "deepseek/deepseek-v4.1-flash-1017",
                )
            ],
        )

    def test_same_model_from_different_providers_is_stored_separately(self) -> None:
        path = self._write_opencode(
            "providers.csv",
            [
                "2026-10-18,m,,,opencode-go,deepseek-v4.1-flash,1,100,20,50,0,0,1,0\n",
                "2026-10-18,m,,,openrouter,deepseek-v4.1-flash,1,10,2,5,0,0,1,0\n",
            ],
        )

        ingest_sources([InputSource(path, "opencode")], store=self.store)

        records = self.store.records()
        self.assertEqual(
            [
                (record.provider, record.model_id, record.input_tokens)
                for record in records
            ],
            [
                (
                    "opencode-go",
                    "deepseek/deepseek-v4.1-flash",
                    150,
                ),
                (
                    "openrouter",
                    "deepseek/deepseek-v4.1-flash",
                    15,
                ),
            ],
        )

    def test_cli_accepts_explicit_models_and_fallback(self) -> None:
        path = self._write_qianfan(
            "cli-models.csv",
            ["2026-11-26 01:02:03,custom-model,10,2,4,0.1\n"],
        )
        models = self.root / "models.json"
        models.write_text('{"models":[]}', encoding="utf-8")
        store_path = self.root / "cli-models.sqlite3"
        stdout = io.StringIO()

        with redirect_stdout(stdout):
            code = main(
                [
                    "ingest",
                    "--store",
                    str(store_path),
                    "--input",
                    str(path),
                    "qianfan",
                    "--models",
                    "qianfan",
                    str(models),
                    "--fallback-model",
                    "deepseek/deepseek-v4.1-flash",
                ]
            )

        self.assertEqual(code, 0)
        self.assertEqual(
            UsageStore(store_path).records()[0].model_id,
            "deepseek/deepseek-v4.1-flash",
        )

if __name__ == "__main__":
    unittest.main()
