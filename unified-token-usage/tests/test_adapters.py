from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from src.server.contracts import UsageRecord
from src.server.errors import DataValidationError
from src.server.registry import AdapterRegistry


class AdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = AdapterRegistry()

    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def test_commandcode_aggregates_annual_rows_by_day_provider_and_model(self) -> None:
        path = self.root / "commandcode-2026.json"
        payload = {
            "success": True,
            "data": [
                {
                    "periodDate": "2026-12-19",
                    "model": "deepseek/deepseek-v4.1-flash",
                    "provider": "subconscious",
                    "requests": 2,
                    "tokensIn": "1500",
                    "tokensOut": 150,
                    "cacheReadInputTokens": 800,
                    "cacheCreationInputTokens": 50,
                },
                {
                    "periodDate": "2026-12-19",
                    "model": "deepseek/deepseek-v4.1-flash",
                    "provider": "subconscious",
                    "requests": 1,
                    "tokensIn": 500,
                    "tokensOut": 50,
                    "cacheReadInputTokens": 100,
                    "cacheCreationInputTokens": 0,
                },
                {
                    "periodDate": "2026-12-09",
                    "model": "gpt-5.6-sol",
                    "provider": "vercel-ai-gateway",
                    "requests": 2,
                    "tokensIn": 45995,
                    "tokensOut": 22,
                    "cacheReadInputTokens": 0,
                    "cacheCreationInputTokens": 45989,
                },
            ],
        }
        path.write_text(json.dumps(payload), encoding="utf-8")

        records = self.registry.resolve("commandcode").parse(path)

        self.assertEqual(
            records,
            [
                UsageRecord(
                    "commandcode",
                    "2026-12-09",
                    45995,
                    22,
                    0,
                    "openai/gpt-5.6-sol",
                    "commandcode/vercel-ai-gateway",
                ),
                UsageRecord(
                    "commandcode",
                    "2026-12-19",
                    2000,
                    200,
                    900,
                    "deepseek/deepseek-v4.1-flash",
                    "commandcode/subconscious",
                ),
            ],
        )

    def test_commandcode_rejects_unsuccessful_and_inconsistent_rows(self) -> None:
        path = self.root / "commandcode-invalid.json"
        path.write_text(json.dumps({"success": False, "data": []}), encoding="utf-8")

        with self.assertRaises(DataValidationError):
            self.registry.resolve("commandcode").parse(path)

        path.write_text(
            json.dumps(
                {
                    "success": True,
                    "data": [
                        {
                            "periodDate": "2026-12-19",
                            "model": "deepseek/deepseek-v4.1-flash",
                            "provider": "subconscious",
                            "tokensIn": 100,
                            "tokensOut": 10,
                            "cacheReadInputTokens": 101,
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

        with self.assertRaises(DataValidationError):
            self.registry.resolve("commandcode").parse(path)

    def test_deepseek_amount_aggregates_series_and_discards_noncanonical_fields(self) -> None:
        path = self.root / "amount.json"
        payload = {
            "code": 0,
            "data": {
                "biz_code": 0,
                "biz_data": {
                    "series": [
                        {
                            "model": "model-a",
                            "api_key": {"name": "ignored"},
                            "buckets": [
                                {
                                    "time": 1774972800,
                                    "usage": {
                                        "PROMPT_CACHE_HIT_TOKEN": 10,
                                        "PROMPT_CACHE_MISS_TOKEN": 20,
                                        "RESPONSE_TOKEN": 5,
                                        "REQUEST": 99,
                                    },
                                },
                                {
                                    "time": 1775059200,
                                    "usage": {
                                        "PROMPT_CACHE_HIT_TOKEN": 0,
                                        "PROMPT_CACHE_MISS_TOKEN": 0,
                                        "RESPONSE_TOKEN": 0,
                                        "REQUEST": 0,
                                    },
                                },
                            ],
                        },
                        {
                            "model": "model-b",
                            "buckets": [
                                {
                                    "time": 1774972800,
                                    "usage": {
                                        "PROMPT_CACHE_HIT_TOKEN": 3,
                                        "PROMPT_CACHE_MISS_TOKEN": 4,
                                        "RESPONSE_TOKEN": 2,
                                        "REQUEST": 1,
                                    },
                                },
                                {
                                    "time": 1775059200,
                                    "usage": {
                                        "PROMPT_CACHE_HIT_TOKEN": 0,
                                        "PROMPT_CACHE_MISS_TOKEN": 0,
                                        "RESPONSE_TOKEN": 0,
                                        "REQUEST": 0,
                                    },
                                },
                            ],
                        },
                    ]
                },
            },
        }
        path.write_text(json.dumps(payload), encoding="utf-8")

        records = self.registry.resolve("deepseek").parse(path)

        self.assertEqual(
            records,
            [
                UsageRecord(
                    "deepseek",
                    "2026-04-01",
                    30,
                    5,
                    10,
                    "deepseek/model-a",
                    "deepseek",
                ),
                UsageRecord(
                    "deepseek",
                    "2026-04-01",
                    7,
                    2,
                    3,
                    "deepseek/model-b",
                    "deepseek",
                ),
                UsageRecord(
                    "deepseek",
                    "2026-04-02",
                    0,
                    0,
                    0,
                    "deepseek/model-a",
                    "deepseek",
                ),
                UsageRecord(
                    "deepseek",
                    "2026-04-02",
                    0,
                    0,
                    0,
                    "deepseek/model-b",
                    "deepseek",
                ),
            ],
        )

    def test_deepseek_cost_export_emits_no_usage_records(self) -> None:
        path = self.root / "cost.json"
        payload = {
            "code": 0,
            "data": {
                "biz_code": 0,
                "biz_data": {
                    "data": [
                        {
                            "currency": "CNY",
                            "series": [
                                {
                                    "model": "ignored",
                                    "buckets": [{"time": 1774972800, "cost": "1.23"}],
                                }
                            ],
                        }
                    ]
                },
            },
        }
        path.write_text(json.dumps(payload), encoding="utf-8")

        self.assertEqual(self.registry.resolve("deepseek").parse(path), [])

    def test_opencode_aggregates_days_and_normalizes_total_input(self) -> None:
        path = self.root / "opencode.csv"
        path.write_text(
            "day,user_type,user_id,user_name,provider,model,requests,input_tokens,"
            "output_tokens,cache_read_tokens,cache_write_5m_tokens,"
            "cache_write_1h_tokens,cost_micro_cents,cost_usd\n"
            "2026-10-18,member,u@example.com,ignored,provider-a,model-a,2,100,20,"
            "50,10,5,1,0.1\n"
            "2026-10-18,member,u@example.com,ignored,provider-a,model-b,4,10,3,"
            "7,0,0,1,0.2\n",
            encoding="utf-8-sig",
        )

        records = self.registry.resolve("opencode").parse(path)

        self.assertEqual(
            records,
            [
                UsageRecord(
                    "opencode", "2026-10-18", 182, 23, 57, None, "provider-a"
                )
            ],
        )

    def test_opencode_infers_vendor_and_splits_models(self) -> None:
        path = self.root / "opencode-models.csv"
        path.write_text(
            "day,user_type,user_id,user_name,provider,model,requests,input_tokens,"
            "output_tokens,cache_read_tokens,cache_write_5m_tokens,"
            "cache_write_1h_tokens,cost_micro_cents,cost_usd\n"
            "2026-10-18,member,u@example.com,ignored,opencode-go,"
            "deepseek-v4.1-flash,2,100,20,50,10,5,1,0.1\n"
            "2026-10-18,member,u@example.com,ignored,opencode-go,"
            "glm-5.3,4,10,3,7,0,0,1,0.2\n",
            encoding="utf-8-sig",
        )

        records = self.registry.resolve("opencode").parse(path)

        self.assertEqual(
            records,
            [
                UsageRecord(
                    "opencode",
                    "2026-10-18",
                    165,
                    20,
                    50,
                    "deepseek/deepseek-v4.1-flash",
                    "opencode-go",
                ),
                UsageRecord(
                    "opencode",
                    "2026-10-18",
                    17,
                    3,
                    7,
                    "zhipu/glm-5.3",
                    "opencode-go",
                ),
            ],
        )

    def test_opencode_keeps_same_model_separate_per_provider(self) -> None:
        path = self.root / "opencode-providers.csv"
        path.write_text(
            "day,user_type,user_id,user_name,provider,model,requests,input_tokens,"
            "output_tokens,cache_read_tokens,cache_write_5m_tokens,"
            "cache_write_1h_tokens,cost_micro_cents,cost_usd\n"
            "2026-10-18,member,u@example.com,ignored,opencode-go,"
            "deepseek-v4.1-flash,2,100,20,50,10,5,1,0.1\n"
            "2026-10-18,member,u@example.com,ignored,openrouter,"
            "deepseek-v4.1-flash,1,40,4,10,0,0,1,0.1\n",
            encoding="utf-8-sig",
        )

        records = self.registry.resolve("opencode").parse(path)

        self.assertEqual(
            records,
            [
                UsageRecord(
                    "opencode",
                    "2026-10-18",
                    165,
                    20,
                    50,
                    "deepseek/deepseek-v4.1-flash",
                    "opencode-go",
                ),
                UsageRecord(
                    "opencode",
                    "2026-10-18",
                    50,
                    4,
                    10,
                    "deepseek/deepseek-v4.1-flash",
                    "openrouter",
                ),
            ],
        )

    def test_qianfan_aggregates_timestamped_rows_by_date(self) -> None:
        path = self.root / "qianfan.csv"
        path.write_text(
            "时间,模型/工具,输入 Token,输出 Token,缓存命中 Token,消耗积分\n"
            "2026-11-26 12:29:17,model-a,100,10,60,0.7\n"
            "2026-11-26 23:59:59,model-b,50,5,0,0.3\n",
            encoding="utf-8-sig",
        )

        records = self.registry.resolve("qianfan").parse(path)

        self.assertEqual(
            records,
            [
                UsageRecord(
                    "qianfan",
                    "2026-11-26",
                    150,
                    15,
                    60,
                    None,
                    "baidu-qianfan",
                )
            ],
        )

    def test_qianfan_preserves_models_on_the_same_day(self) -> None:
        path = self.root / "qianfan-models.csv"
        path.write_text(
            "时间,模型/工具,输入 Token,输出 Token,缓存命中 Token,消耗积分\n"
            "2026-11-26 12:29:17,deepseek-v4.1-flash-1017,100,10,60,0.7\n"
            "2026-11-26 23:59:59,glm-5.3,50,5,0,0.3\n",
            encoding="utf-8-sig",
        )

        records = self.registry.resolve("qianfan").parse(path)

        self.assertEqual(
            records,
            [
                UsageRecord(
                    "qianfan",
                    "2026-11-26",
                    100,
                    10,
                    60,
                    "deepseek/deepseek-v4.1-flash-1017",
                    "baidu-qianfan",
                ),
                UsageRecord(
                    "qianfan",
                    "2026-11-26",
                    50,
                    5,
                    0,
                    "zhipu/glm-5.3",
                    "baidu-qianfan",
                ),
            ],
        )

    def test_qianwenai_pivots_usage_types_by_utc8_date(self) -> None:
        path = self.root / "qianwenai.json"

        def series(usage_type: str, values: list[int]) -> dict[str, object]:
            return {
                "labels": {"usage_type": usage_type, "unit": "tokens"},
                "points": [
                    {"timestamp": timestamp, "value": value}
                    for timestamp, value in zip(
                        (1794412800000, 1794499200000), values, strict=True
                    )
                ],
            }

        payload = {
            "successResponse": True,
            "data": {
                "DataV2": {
                    "data": {
                        "data": {
                            "originData": [
                                series("total_tokens", [110, 0]),
                                series("input_tokens", [100, 0]),
                                series("output_tokens", [10, 0]),
                                series("cached_tokens", [80, 0]),
                                series("image_tokens", [5, 0]),
                                series("web_search_count", [2, 0]),
                            ]
                        }
                    }
                }
            },
        }
        path.write_text(json.dumps(payload), encoding="utf-8")

        records = self.registry.resolve("qianwenai").parse(path)

        self.assertEqual(
            records,
            [
                UsageRecord(
                    "qianwenai", "2026-11-12", 100, 10, 80, None, "qianwen"
                ),
                UsageRecord(
                    "qianwenai", "2026-11-13", 0, 0, 0, None, "qianwen"
                ),
            ],
        )

    def test_qianwenai_uses_unambiguous_model_catalog_metadata(self) -> None:
        data_path = self.root / "qianwenai.json"
        models_path = self.root / "models.json"
        data_path.write_text(
            json.dumps(
                {
                    "successResponse": True,
                    "data": {
                        "DataV2": {
                            "data": {
                                "data": {
                                    "originData": [
                                        {
                                            "labels": {"usage_type": usage_type},
                                            "points": [
                                                {
                                                    "timestamp": 1794412800000,
                                                    "value": value,
                                                }
                                            ],
                                        }
                                        for usage_type, value in (
                                            ("input_tokens", 100),
                                            ("output_tokens", 10),
                                            ("cached_tokens", 80),
                                        )
                                    ]
                                }
                            }
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        models_path.write_text(
            json.dumps(
                {
                    "code": "200",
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

        adapter = self.registry.resolve("qianwenai")
        records = adapter.parse_with_metadata(
            data_path, metadata_paths=(models_path,)
        )

        self.assertEqual(
            records,
            [
                UsageRecord(
                    "qianwenai",
                    "2026-11-12",
                    100,
                    10,
                    80,
                    "deepseek/deepseek-v4.1-flash-1017",
                    "qianwen",
                )
            ],
        )

if __name__ == "__main__":
    unittest.main()
