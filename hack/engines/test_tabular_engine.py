"""Standalone tests for engines/tabular_engine.py.

All LLM interactions are mocked. No network access is used.
"""

from __future__ import annotations

import unittest
from unittest.mock import Mock

import pandas as pd

from config import AllProvidersFailed
from engines.tabular_engine import (
    GenerationResult,
    TabularEngine,
)


class FakeRouterResult:
    """Mocked router result compatible with config.RouterResult."""

    def __init__(
        self,
        text: str,
        provider: str = "mock",
        attempts: int = 1,
    ):
        self.text = text
        self.provider = provider
        self.attempts = attempts


class TabularEngineTests(unittest.TestCase):

    def valid_spec(self):
        return {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                        "rules": {
                            "unique": True,
                            "allow_null": False,
                        },
                    },
                    {
                        "name": "name",
                        "type": "name",
                        "rules": {
                            "allow_null": False,
                        },
                    },
                    {
                        "name": "email",
                        "type": "email",
                    },
                    {
                        "name": "balance",
                        "type": "float",
                        "rules": {
                            "min": 0,
                            "max": 10000,
                        },
                    },
                    {
                        "name": "category",
                        "type": "category",
                        "rules": {
                            "allowed": [
                                "A",
                                "B",
                                "C",
                            ]
                        },
                    },
                    {
                        "name": "active",
                        "type": "boolean",
                    },
                    {
                        "name": "description",
                        "type": "free_text",
                    },
                    {
                        "name": "date",
                        "type": "date",
                    },
                ]
            },
            "rows": 3,
            "locale": "en_US",
            "rules": {},
            "edge_cases": {
                "nulls": True,
                "outliers": True,
                "rare_patterns": True,
            },
            "seed": 42,
            "null_rate": 0.0,
            "outlier_rate": 0.0,
        }

    def llm_json(self):
        return (
            '{"data": ['
            '{'
            '"id": 1,'
            '"name": "Alice Smith",'
            '"email": "alice@example.com",'
            '"balance": 100.50,'
            '"category": "A",'
            '"active": true,'
            '"description": "First synthetic customer",'
            '"date": "2026-01-01"'
            '},'
            '{'
            '"id": 2,'
            '"name": "Bob Jones",'
            '"email": "bob@example.com",'
            '"balance": 250.75,'
            '"category": "B",'
            '"active": false,'
            '"description": "Second synthetic customer",'
            '"date": "2026-01-02"'
            '},'
            '{'
            '"id": 3,'
            '"name": "Carol Brown",'
            '"email": "carol@example.com",'
            '"balance": 500.25,'
            '"category": "C",'
            '"active": true,'
            '"description": "Third synthetic customer",'
            '"date": "2026-01-03"'
            '}'
            ']}'
        )

    def test_constructor_creates_router_when_not_provided(self):
        engine = TabularEngine()

        self.assertIsNotNone(
            engine.router
        )

        self.assertIsNotNone(
            engine.generation_agent
        )

    def test_constructor_uses_supplied_router(self):
        router = Mock()

        engine = TabularEngine(
            router=router
        )

        self.assertIs(
            engine.router,
            router,
        )

        self.assertIs(
            engine.generation_agent.router,
            router,
        )

    def test_invalid_chunk_size_is_rejected(self):
        with self.assertRaises(
            ValueError
        ):
            TabularEngine(
                router=Mock(),
                chunk_size=0,
            )

        with self.assertRaises(
            ValueError
        ):
            TabularEngine(
                router=Mock(),
                chunk_size=-1,
            )

    def test_invalid_llm_cap_is_rejected(self):
        with self.assertRaises(
            ValueError
        ):
            TabularEngine(
                router=Mock(),
                llm_row_cap=0,
            )

    def test_invalid_call_budget_is_rejected(self):
        with self.assertRaises(
            ValueError
        ):
            TabularEngine(
                router=Mock(),
                call_budget=0,
            )

    def test_non_integer_configuration_is_rejected(self):
        with self.assertRaises(
            ValueError
        ):
            TabularEngine(
                router=Mock(),
                chunk_size=True,
            )

        with self.assertRaises(
            ValueError
        ):
            TabularEngine(
                router=Mock(),
                llm_row_cap=True,
            )

        with self.assertRaises(
            ValueError
        ):
            TabularEngine(
                router=Mock(),
                call_budget=True,
            )

    def test_wrong_task_type_is_rejected(self):
        engine = TabularEngine(
            router=Mock()
        )

        spec = self.valid_spec()
        spec["task_type"] = "relational"

        with self.assertRaises(
            ValueError
        ):
            engine.generate(
                spec
            )

    def test_zero_rows_returns_empty_dataframe(self):
        router = Mock()

        engine = TabularEngine(
            router=router
        )

        spec = self.valid_spec()
        spec["rows"] = 0

        result = engine.generate(
            spec
        )

        self.assertIsInstance(
            result,
            GenerationResult,
        )

        self.assertIsInstance(
            result.data,
            pd.DataFrame,
        )

        self.assertEqual(
            len(result.data),
            0,
        )

        self.assertEqual(
            list(result.data.columns),
            [
                "id",
                "name",
                "email",
                "balance",
                "category",
                "active",
                "description",
                "date",
            ],
        )

        self.assertEqual(
            result.provider,
            "none",
        )

        router.generate.assert_not_called()

    def test_successful_llm_generation_returns_dataframe(self):
        router = Mock()

        router.generate.return_value = (
            FakeRouterResult(
                self.llm_json(),
                provider="gemini",
                attempts=1,
            )
        )

        engine = TabularEngine(
            router=router
        )

        result = engine.generate(
            self.valid_spec()
        )

        self.assertIsInstance(
            result,
            GenerationResult,
        )

        self.assertIsInstance(
            result.data,
            pd.DataFrame,
        )

        self.assertEqual(
            len(result.data),
            3,
        )

        self.assertEqual(
            list(result.data.columns),
            [
                "id",
                "name",
                "email",
                "balance",
                "category",
                "active",
                "description",
                "date",
            ],
        )

        self.assertEqual(
            result.provider,
            "gemini",
        )

        self.assertFalse(
            result.used_fallback
        )

        self.assertEqual(
            result.data.loc[
                0,
                "id",
            ],
            1,
        )

        self.assertEqual(
            result.data.loc[
                1,
                "category",
            ],
            "B",
        )

        self.assertTrue(
            result.data.loc[
                2,
                "active",
            ]
        )

        router.generate.assert_called_once()

    def test_router_receives_prompt_and_system(self):
        router = Mock()

        router.generate.return_value = (
            FakeRouterResult(
                self.llm_json(),
                provider="openai",
                attempts=1,
            )
        )

        engine = TabularEngine(
            router=router
        )

        engine.generate(
            self.valid_spec()
        )

        kwargs = (
            router.generate.call_args.kwargs
        )

        self.assertIn(
            "prompt",
            kwargs,
        )

        self.assertIn(
            "system",
            kwargs,
        )

        self.assertIn(
            "TASK TYPE: tabular",
            kwargs["prompt"],
        )

        self.assertIn(
            "Return synthetic data as valid JSON only",
            kwargs["system"],
        )

    def test_requested_schema_columns_are_preserved(self):
        router = Mock()

        router.generate.return_value = (
            FakeRouterResult(
                '{"data": ['
                '{"id": 1, "name": "Alice", "balance": 50},'
                '{"id": 2, "name": "Bob", "balance": 60}'
                ']}',
                provider="gemini",
            )
        )

        engine = TabularEngine(
            router=router
        )

        spec = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                    },
                    {
                        "name": "name",
                        "type": "name",
                    },
                    {
                        "name": "balance",
                        "type": "float",
                    },
                    {
                        "name": "missing_from_llm",
                        "type": "string",
                    },
                ]
            },
            "rows": 2,
            "seed": 42,
        }

        result = engine.generate(
            spec
        )

        self.assertEqual(
            list(result.data.columns),
            [
                "id",
                "name",
                "balance",
                "missing_from_llm",
            ],
        )

        self.assertTrue(
            result.data[
                "missing_from_llm"
            ].isna().all()
        )

    def test_llm_row_count_is_repaired_when_too_many_rows_are_returned(self):
        router = Mock()

        router.generate.return_value = (
            FakeRouterResult(
                '{"data": ['
                '{"id": 1},'
                '{"id": 2},'
                '{"id": 3},'
                '{"id": 4},'
                '{"id": 5}'
                ']}',
                provider="gemini",
            )
        )

        engine = TabularEngine(
            router=router
        )

        spec = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                    }
                ]
            },
            "rows": 3,
            "seed": 42,
        }

        result = engine.generate(
            spec
        )

        self.assertEqual(
            len(result.data),
            3,
        )

        self.assertEqual(
            list(
                result.data["id"]
            ),
            [
                1,
                2,
                3,
            ],
        )

    def test_llm_row_count_is_padded_when_too_few_rows_are_returned(self):
        router = Mock()

        router.generate.return_value = (
            FakeRouterResult(
                '{"data": ['
                '{"id": 1}'
                ']}',
                provider="gemini",
            )
        )

        engine = TabularEngine(
            router=router
        )

        spec = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                    }
                ]
            },
            "rows": 3,
            "seed": 42,
        }

        result = engine.generate(
            spec
        )

        self.assertEqual(
            len(result.data),
            3,
        )

        self.assertEqual(
            result.data.loc[
                0,
                "id",
            ],
            1,
        )

        self.assertTrue(
            result.data.loc[
                1,
                "id",
            ]
            >= 1
        )

        self.assertTrue(
            result.data.loc[
                2,
                "id",
            ]
            >= 1
        )

    def test_rows_are_chunked_at_configured_size(self):
        router = Mock()

        router.generate.side_effect = [
            FakeRouterResult(
                '{"data": [{"id": 1}]}',
                provider="gemini",
            ),
            FakeRouterResult(
                '{"data": [{"id": 2}]}',
                provider="openai",
            ),
            FakeRouterResult(
                '{"data": [{"id": 3}]}',
                provider="anthropic",
            ),
        ]

        engine = TabularEngine(
            router=router,
            chunk_size=2,
            llm_row_cap=200,
        )

        spec = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                    }
                ]
            },
            "rows": 5,
            "seed": 42,
        }

        result = engine.generate(
            spec
        )

        self.assertEqual(
            router.generate.call_count,
            3,
        )

        self.assertEqual(
            len(result.data),
            5,
        )

        self.assertEqual(
            result.provider,
            "mixed:gemini,openai,anthropic",
        )

    def test_rows_above_llm_cap_generate_seed_sample_and_scale(self):
        router = Mock()

        router.generate.return_value = (
            FakeRouterResult(
                '{"data": ['
                '{"id": 1},'
                '{"id": 2},'
                '{"id": 3}'
                ']}',
                provider="gemini",
            )
        )

        engine = TabularEngine(
            router=router,
            chunk_size=3,
            llm_row_cap=10,
        )

        spec = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                    }
                ]
            },
            "rows": 25,
            "seed": 42,
        }

        result = engine.generate(
            spec
        )

        router.generate.assert_called_once()

        prompt = (
            router.generate.call_args.kwargs[
                "prompt"
            ]
        )

        self.assertIn(
            "ROW COUNT: 3",
            prompt,
        )

        self.assertEqual(
            len(result.data),
            25,
        )

        self.assertEqual(
            result.provider,
            "gemini",
        )

        self.assertFalse(
            result.used_fallback
        )

        self.assertEqual(
            list(
                result.data[
                    "id"
                ].head(6)
            ),
            [
                1,
                2,
                3,
                1,
                2,
                3,
            ],
        )

        self.assertTrue(
            any(
                "seed sample"
                in warning
                for warning in result.warnings
            )
        )

    def test_all_provider_failure_uses_faker_fallback(self):
        router = Mock()

        router.generate.side_effect = (
            AllProvidersFailed(
                "all providers failed"
            )
        )

        engine = TabularEngine(
            router=router
        )

        result = engine.generate(
            self.valid_spec()
        )

        self.assertTrue(
            result.used_fallback
        )

        self.assertEqual(
            result.provider,
            "faker",
        )

        self.assertEqual(
            len(result.data),
            3,
        )

        self.assertEqual(
            list(result.data.columns),
            [
                "id",
                "name",
                "email",
                "balance",
                "category",
                "active",
                "description",
                "date",
            ],
        )

        self.assertTrue(
            any(
                "Generated offline."
                in warning
                for warning in result.warnings
            )
        )

    def test_faker_fallback_generates_all_prd_common_types(self):
        router = Mock()

        router.generate.side_effect = (
            AllProvidersFailed(
                "offline"
            )
        )

        engine = TabularEngine(
            router=router
        )

        spec = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "id",
                        "type": "id",
                    },
                    {
                        "name": "name",
                        "type": "name",
                    },
                    {
                        "name": "email",
                        "type": "email",
                    },
                    {
                        "name": "phone",
                        "type": "phone",
                    },
                    {
                        "name": "address",
                        "type": "address",
                    },
                    {
                        "name": "date",
                        "type": "date",
                    },
                    {
                        "name": "amount",
                        "type": "amount",
                    },
                    {
                        "name": "category",
                        "type": "category",
                        "rules": {
                            "allowed": [
                                "Gold",
                                "Silver",
                            ]
                        },
                    },
                    {
                        "name": "active",
                        "type": "boolean",
                    },
                    {
                        "name": "notes",
                        "type": "free_text",
                    },
                ]
            },
            "rows": 10,
            "locale": "en_US",
            "seed": 123,
        }

        result = engine.generate(
            spec
        )

        self.assertEqual(
            len(result.data),
            10,
        )

        self.assertTrue(
            result.data["id"].notna().all()
        )

        self.assertTrue(
            result.data["name"].notna().all()
        )

        self.assertTrue(
            result.data["email"].notna().all()
        )

        self.assertTrue(
            result.data["phone"].notna().all()
        )

        self.assertTrue(
            result.data["address"].notna().all()
        )

        self.assertTrue(
            result.data["date"].notna().all()
        )

        self.assertTrue(
            result.data["amount"].notna().all()
        )

        self.assertTrue(
            set(
                result.data["category"]
            ).issubset(
                {
                    "Gold",
                    "Silver",
                }
            )
        )

        self.assertTrue(
            result.data["active"].map(
                lambda value: isinstance(
                    value,
                    bool,
                )
            ).all()
        )

        self.assertTrue(
            result.data["notes"].notna().all()
        )

    def test_faker_ids_are_unique_when_unique_rule_is_enabled(self):
        router = Mock()

        router.generate.side_effect = (
            AllProvidersFailed(
                "offline"
            )
        )

        engine = TabularEngine(
            router=router
        )

        spec = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "id",
                        "type": "id",
                        "rules": {
                            "unique": True,
                            "min": 100,
                        },
                    }
                ]
            },
            "rows": 20,
            "seed": 99,
        }

        result = engine.generate(
            spec
        )

        self.assertEqual(
            len(result.data["id"].unique()),
            20,
        )

        self.assertTrue(
            (
                result.data["id"]
                >= 100
            ).all()
        )

    def test_faker_category_respects_allowed_values(self):
        router = Mock()

        router.generate.side_effect = (
            AllProvidersFailed(
                "offline"
            )
        )

        engine = TabularEngine(
            router=router
        )

        spec = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "category",
                        "type": "category",
                        "rules": {
                            "allowed": [
                                "A",
                                "B",
                            ]
                        },
                    }
                ]
            },
            "rows": 100,
            "seed": 42,
        }

        result = engine.generate(
            spec
        )

        self.assertTrue(
            set(
                result.data["category"]
            ).issubset(
                {
                    "A",
                    "B",
                }
            )
        )

    def test_null_rate_is_applied_after_generation(self):
        router = Mock()

        router.generate.return_value = (
            FakeRouterResult(
                '{"data": ['
                '{"id": 1, "name": "A"},'
                '{"id": 2, "name": "B"},'
                '{"id": 3, "name": "C"},'
                '{"id": 4, "name": "D"},'
                '{"id": 5, "name": "E"},'
                '{"id": 6, "name": "F"},'
                '{"id": 7, "name": "G"},'
                '{"id": 8, "name": "H"},'
                '{"id": 9, "name": "I"},'
                '{"id": 10, "name": "J"}'
                ']}',
                provider="gemini",
            )
        )

        engine = TabularEngine(
            router=router,
            chunk_size=20,
        )

        spec = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                        "rules": {
                            "allow_null": False,
                        },
                    },
                    {
                        "name": "name",
                        "type": "name",
                    },
                ]
            },
            "rows": 10,
            "seed": 42,
            "null_rate": 0.3,
        }

        result = engine.generate(
            spec
        )

        self.assertEqual(
            len(result.data),
            10,
        )

        self.assertEqual(
            int(
                result.data["name"].isna().sum()
            ),
            3,
        )

        self.assertEqual(
            int(
                result.data["id"].isna().sum()
            ),
            0,
        )

    def test_null_rate_is_disabled_for_non_nullable_column(self):
        router = Mock()

        router.generate.return_value = (
            FakeRouterResult(
                '{"data": ['
                '{"id": 1},'
                '{"id": 2},'
                '{"id": 3},'
                '{"id": 4},'
                '{"id": 5},'
                '{"id": 6},'
                '{"id": 7},'
                '{"id": 8},'
                '{"id": 9},'
                '{"id": 10}'
                ']}',
                provider="gemini",
            )
        )

        engine = TabularEngine(
            router=router
        )

        spec = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                        "rules": {
                            "required": True,
                        },
                    }
                ]
            },
            "rows": 10,
            "seed": 42,
            "null_rate": 0.5,
        }

        result = engine.generate(
            spec
        )

        self.assertEqual(
            result.data["id"].isna().sum(),
            0,
        )

    def test_outlier_rate_is_applied_to_numeric_column(self):
        router = Mock()

        router.generate.return_value = (
            FakeRouterResult(
                '{"data": ['
                '{"amount": 100},'
                '{"amount": 200},'
                '{"amount": 300},'
                '{"amount": 400},'
                '{"amount": 500},'
                '{"amount": 600},'
                '{"amount": 700},'
                '{"amount": 800},'
                '{"amount": 900},'
                '{"amount": 1000}'
                ']}',
                provider="gemini",
            )
        )

        engine = TabularEngine(
            router=router
        )

        spec = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "amount",
                        "type": "float",
                        "rules": {
                            "min": 0,
                            "max": 1000,
                        },
                    }
                ]
            },
            "rows": 10,
            "seed": 42,
            "outlier_rate": 0.2,
        }

        result = engine.generate(
            spec
        )

        self.assertEqual(
            len(result.data),
            10,
        )

        self.assertEqual(
            int(
                (
                    result.data["amount"]
                    .isin(
                        [
                            0,
                            1000,
                        ]
                    )
                ).sum()
            ),
            2,
        )

    def test_outlier_processing_respects_numeric_bounds(self):
        router = Mock()

        router.generate.return_value = (
            FakeRouterResult(
                '{"data": ['
                '{"amount": 100},'
                '{"amount": 200},'
                '{"amount": 300},'
                '{"amount": 400},'
                '{"amount": 500},'
                '{"amount": 600},'
                '{"amount": 700},'
                '{"amount": 800},'
                '{"amount": 900},'
                '{"amount": 1000}'
                ']}',
                provider="gemini",
            )
        )

        engine = TabularEngine(
            router=router
        )

        spec = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "amount",
                        "type": "float",
                        "rules": {
                            "min": 0,
                            "max": 1000,
                        },
                    }
                ]
            },
            "rows": 10,
            "seed": 77,
            "outlier_rate": 0.3,
        }

        result = engine.generate(
            spec
        )

        self.assertTrue(
            (
                result.data["amount"]
                >= 0
            ).all()
        )

        self.assertTrue(
            (
                result.data["amount"]
                <= 1000
            ).all()
        )

    def test_null_and_outlier_processing_is_reproducible(self):
        router_one = Mock()
        router_one.generate.return_value = (
            FakeRouterResult(
                '{"data": ['
                '{"amount": 100},'
                '{"amount": 200},'
                '{"amount": 300},'
                '{"amount": 400},'
                '{"amount": 500},'
                '{"amount": 600},'
                '{"amount": 700},'
                '{"amount": 800},'
                '{"amount": 900},'
                '{"amount": 1000}'
                ']}',
                provider="gemini",
            )
        )

        router_two = Mock()
        router_two.generate.return_value = (
            FakeRouterResult(
                '{"data": ['
                '{"amount": 100},'
                '{"amount": 200},'
                '{"amount": 300},'
                '{"amount": 400},'
                '{"amount": 500},'
                '{"amount": 600},'
                '{"amount": 700},'
                '{"amount": 800},'
                '{"amount": 900},'
                '{"amount": 1000}'
                ']}',
                provider="gemini",
            )
        )

        engine_one = TabularEngine(
            router=router_one
        )

        engine_two = TabularEngine(
            router=router_two
        )

        spec = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "amount",
                        "type": "float",
                    }
                ]
            },
            "rows": 10,
            "seed": 123,
            "null_rate": 0.2,
            "outlier_rate": 0.2,
        }

        first = engine_one.generate(
            spec
        )

        second = engine_two.generate(
            spec
        )

        pd.testing.assert_frame_equal(
            first.data,
            second.data,
        )

    def test_faker_output_is_reproducible_for_same_seed(self):
        router_one = Mock()
        router_one.generate.side_effect = (
            AllProvidersFailed(
                "offline"
            )
        )

        router_two = Mock()
        router_two.generate.side_effect = (
            AllProvidersFailed(
                "offline"
            )
        )

        engine_one = TabularEngine(
            router=router_one
        )

        engine_two = TabularEngine(
            router=router_two
        )

        spec = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "id",
                        "type": "id",
                    },
                    {
                        "name": "name",
                        "type": "name",
                    },
                    {
                        "name": "email",
                        "type": "email",
                    },
                    {
                        "name": "amount",
                        "type": "amount",
                    },
                ]
            },
            "rows": 20,
            "seed": 12345,
        }

        first = engine_one.generate(
            spec
        )

        second = engine_two.generate(
            spec
        )

        pd.testing.assert_frame_equal(
            first.data,
            second.data,
        )

    def test_different_seeds_change_faker_output(self):
        router_one = Mock()
        router_one.generate.side_effect = (
            AllProvidersFailed(
                "offline"
            )
        )

        router_two = Mock()
        router_two.generate.side_effect = (
            AllProvidersFailed(
                "offline"
            )
        )

        engine_one = TabularEngine(
            router=router_one
        )

        engine_two = TabularEngine(
            router=router_two
        )

        spec_one = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "name",
                        "type": "name",
                    },
                    {
                        "name": "amount",
                        "type": "amount",
                    },
                ]
            },
            "rows": 10,
            "seed": 1,
        }

        spec_two = {
            **spec_one,
            "seed": 2,
        }

        first = engine_one.generate(
            spec_one
        )

        second = engine_two.generate(
            spec_two
        )

        self.assertFalse(
            first.data.equals(
                second.data
            )
        )

    def test_faker_locale_is_accepted(self):
        router = Mock()

        router.generate.side_effect = (
            AllProvidersFailed(
                "offline"
            )
        )

        engine = TabularEngine(
            router=router
        )

        spec = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "name",
                        "type": "name",
                    }
                ]
            },
            "rows": 5,
            "locale": "en_US",
            "seed": 42,
        }

        result = engine.generate(
            spec
        )

        self.assertEqual(
            len(result.data),
            5,
        )

        self.assertTrue(
            result.data["name"].notna().all()
        )

    def test_faker_fallback_public_method_returns_dataframe(self):
        engine = TabularEngine(
            router=Mock()
        )

        normalized_spec = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "id",
                        "type": "id",
                    },
                    {
                        "name": "email",
                        "type": "email",
                    },
                ]
            },
            "rows": 5,
            "seed": 42,
        }

        from agents.generation_agent import normalize_spec

        spec = normalize_spec(
            normalized_spec
        )

        dataframe = engine.faker_fallback(
            spec,
            rows=5,
        )

        self.assertIsInstance(
            dataframe,
            pd.DataFrame,
        )

        self.assertEqual(
            len(dataframe),
            5,
        )

        self.assertEqual(
            list(dataframe.columns),
            [
                "id",
                "email",
            ],
        )

    def test_faker_fallback_respects_requested_row_count(self):
        engine = TabularEngine(
            router=Mock()
        )

        spec = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "id",
                        "type": "id",
                    }
                ]
            },
            "rows": 100,
            "seed": 42,
        }

        from agents.generation_agent import normalize_spec

        normalized = normalize_spec(
            spec
        )

        result = engine.faker_fallback(
            normalized,
            rows=17,
        )

        self.assertEqual(
            len(result),
            17,
        )

    def test_missing_faker_column_values_are_not_left_out_of_schema(self):
        router = Mock()

        router.generate.side_effect = (
            AllProvidersFailed(
                "offline"
            )
        )

        engine = TabularEngine(
            router=router
        )

        spec = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "id",
                        "type": "id",
                    },
                    {
                        "name": "custom",
                        "type": "string",
                    },
                ]
            },
            "rows": 5,
            "seed": 42,
        }

        result = engine.generate(
            spec
        )

        self.assertEqual(
            list(result.data.columns),
            [
                "id",
                "custom",
            ],
        )

        self.assertTrue(
            result.data["custom"].notna().all()
        )

    def test_shared_budget_exhaustion_falls_back_cleanly(self):
        router = Mock()

        router.generate.side_effect = (
            AllProvidersFailed(
                "budget exhausted"
            )
        )

        engine = TabularEngine(
            router=router,
            call_budget=1,
        )

        spec = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "id",
                        "type": "id",
                    }
                ]
            },
            "rows": 3,
            "seed": 42,
        }

        result = engine.generate(
            spec
        )

        self.assertTrue(
            result.used_fallback
        )

        self.assertEqual(
            result.provider,
            "faker",
        )

        self.assertEqual(
            len(result.data),
            3,
        )

    def test_input_spec_is_not_mutated(self):
        router = Mock()

        router.generate.return_value = (
            FakeRouterResult(
                self.llm_json(),
                provider="gemini",
            )
        )

        engine = TabularEngine(
            router=router
        )

        spec = self.valid_spec()

        import copy

        original = copy.deepcopy(
            spec
        )

        engine.generate(
            spec
        )

        self.assertEqual(
            spec,
            original,
        )

    def test_output_dataframe_index_is_normalized(self):
        router = Mock()

        router.generate.return_value = (
            FakeRouterResult(
                '{"data": ['
                '{"id": 1},'
                '{"id": 2},'
                '{"id": 3}'
                ']}',
                provider="gemini",
            )
        )

        engine = TabularEngine(
            router=router
        )

        spec = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                    }
                ]
            },
            "rows": 3,
            "seed": 42,
        }

        result = engine.generate(
            spec
        )

        self.assertEqual(
            list(result.data.index),
            [
                0,
                1,
                2,
            ],
        )

    def test_generation_report_is_returned(self):
        router = Mock()

        router.generate.return_value = (
            FakeRouterResult(
                self.llm_json(),
                provider="gemini",
            )
        )

        engine = TabularEngine(
            router=router
        )

        result = engine.generate(
            self.valid_spec()
        )

        self.assertIsNotNone(
            result.report
        )

        self.assertTrue(
            result.report.passed
        )

        self.assertFalse(
            result.report.used_fallback
        )

        self.assertEqual(
            result.report.tries,
            1,
        )

    def test_validator_failure_uses_faker(self):
        router = Mock()

        router.generate.return_value = (
            FakeRouterResult(
                '{"data": ['
                '{"id": "not-an-int"}'
                ']}',
                provider="gemini",
            )
        )

        engine = TabularEngine(
            router=router
        )

        spec = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                    }
                ]
            },
            "rows": 2,
            "seed": 42,
        }

        result = engine.generate(
            spec
        )

        self.assertTrue(
            result.used_fallback
        )

        self.assertEqual(
            result.provider,
            "faker",
        )

        self.assertEqual(
            len(result.data),
            2,
        )

        self.assertIsNotNone(
            result.report
        )

        self.assertTrue(
            result.report.used_fallback
        )

    def test_invalid_llm_json_eventually_uses_fallback(self):
        router = Mock()

        router.generate.side_effect = [
            FakeRouterResult(
                '{"data": [}',
                provider="gemini",
            ),
            FakeRouterResult(
                '{"data": [}',
                provider="openai",
            ),
            FakeRouterResult(
                '{"data": [}',
                provider="anthropic",
            ),
        ]

        engine = TabularEngine(
            router=router,
            call_budget=3,
        )

        spec = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                    }
                ]
            },
            "rows": 3,
            "seed": 42,
        }

        result = engine.generate(
            spec
        )

        self.assertTrue(
            result.used_fallback
        )

        self.assertEqual(
            result.provider,
            "faker",
        )

        self.assertEqual(
            len(result.data),
            3,
        )

    def test_empty_llm_json_is_handled_by_fallback(self):
        router = Mock()

        router.generate.return_value = (
            FakeRouterResult(
                "",
                provider="gemini",
            )
        )

        engine = TabularEngine(
            router=router,
            call_budget=1,
        )

        spec = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                    }
                ]
            },
            "rows": 4,
            "seed": 42,
        }

        result = engine.generate(
            spec
        )

        self.assertTrue(
            result.used_fallback
        )

        self.assertEqual(
            result.provider,
            "faker",
        )

        self.assertEqual(
            len(result.data),
            4,
        )

    def test_fallback_output_respects_unique_email_values_when_requested(self):
        router = Mock()

        router.generate.side_effect = (
            AllProvidersFailed(
                "offline"
            )
        )

        engine = TabularEngine(
            router=router
        )

        spec = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "email",
                        "type": "email",
                        "rules": {
                            "unique": True,
                        },
                    }
                ]
            },
            "rows": 30,
            "seed": 42,
        }

        result = engine.generate(
            spec
        )

        self.assertEqual(
            len(
                result.data["email"].unique()
            ),
            30,
        )

    def test_warnings_are_a_list(self):
        router = Mock()

        router.generate.return_value = (
            FakeRouterResult(
                self.llm_json(),
                provider="gemini",
            )
        )

        engine = TabularEngine(
            router=router
        )

        result = engine.generate(
            self.valid_spec()
        )

        self.assertIsInstance(
            result.warnings,
            list,
        )


if __name__ == "__main__":
    unittest.main()