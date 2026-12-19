from __future__ import annotations

import csv
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from src.cli import main
from src.contracts import InputSource
from src.errors import DataValidationError
from src.pipeline import ingest_sources
from src.store import UsageStore, write_unified_export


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
            [(record.platform, record.date) for record in records],
            [
                ("opencode", "2026-10-18"),
                ("opencode", "2026-10-19"),
                ("qianfan", "2026-10-18"),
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
                "date": "2026-11-26",
                "input_tokens": 10,
                "output_tokens": 2,
                "cached_tokens": 4,
            },
        )
        with csv_path.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            self.assertEqual(
                reader.fieldnames,
                ["platform", "date", "input_tokens", "output_tokens", "cached_tokens"],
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

if __name__ == "__main__":
    unittest.main()
