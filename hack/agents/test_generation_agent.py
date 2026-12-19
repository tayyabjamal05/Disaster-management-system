"""Standalone tests for agents/generation_agent.py.

All LLM calls are mocked. No network access is used.
"""

from __future__ import annotations

import json
import unittest
from unittest.mock import Mock

from config import AllProvidersFailed
from agents.generation_agent import (
    DEFAULT_CHUNK_SIZE,
    DEFAULT_LLM_ROW_CAP,
    GenerationAgent,
    GenerationOutput,
    GenerationSpec,
    merge_generated_chunks,
    normalize_spec,
    parse_generation_json,
)


class FakeRouterResult:
    """Small mocked equivalent of config.RouterResult."""

    def __init__(
        self,
        text,
        provider="mock",
        attempts=1,
    ):
        self.text = text
        self.provider = provider
        self.attempts = attempts


class GenerationAgentTests(unittest.TestCase):

    def test_default_constants_match_prd(self):
        self.assertEqual(
            DEFAULT_CHUNK_SIZE,
            25,
        )

        self.assertEqual(
            DEFAULT_LLM_ROW_CAP,
            200,
        )

    def test_normalize_spec_uses_expected_defaults(self):
        spec = normalize_spec({})

        self.assertIsInstance(
            spec,
            GenerationSpec,
        )

        self.assertEqual(
            spec.task_type,
            "tabular",
        )

        self.assertEqual(
            spec.rows,
            1,
        )

        self.assertEqual(
            spec.locale,
            "en_US",
        )

        self.assertEqual(
            spec.rules,
            {},
        )

        self.assertEqual(
            spec.edge_cases,
            {},
        )

        self.assertEqual(
            spec.null_rate,
            0.0,
        )

        self.assertEqual(
            spec.outlier_rate,
            0.0,
        )

    def test_normalize_spec_preserves_values(self):
        raw = {
            "task_type": "RELATIONAL",
            "schema": {
                "customers": {},
            },
            "rows": 50,
            "locale": "en_GB",
            "rules": {
                "currency": "GBP",
            },
            "edge_cases": {
                "rare_patterns": True,
            },
            "seed": 42,
            "null_rate": 0.1,
            "outlier_rate": 0.05,
        }

        spec = normalize_spec(raw)

        self.assertEqual(
            spec.task_type,
            "relational",
        )

        self.assertEqual(
            spec.schema,
            raw["schema"],
        )

        self.assertEqual(
            spec.rows,
            50,
        )

        self.assertEqual(
            spec.locale,
            "en_GB",
        )

        self.assertEqual(
            spec.rules,
            raw["rules"],
        )

        self.assertEqual(
            spec.edge_cases,
            raw["edge_cases"],
        )

        self.assertEqual(
            spec.seed,
            42,
        )

        self.assertEqual(
            spec.null_rate,
            0.1,
        )

        self.assertEqual(
            spec.outlier_rate,
            0.05,
        )

    def test_normalize_spec_accepts_edge_case_list(self):
        spec = normalize_spec(
            {
                "edge_cases": [
                    "include nulls",
                    "include rare values",
                ]
            }
        )

        self.assertEqual(
            spec.edge_cases,
            {
                "instructions": [
                    "include nulls",
                    "include rare values",
                ]
            },
        )

    def test_invalid_rows_are_rejected(self):
        with self.assertRaises(
            ValueError
        ):
            normalize_spec(
                {
                    "rows": -1
                }
            )

        with self.assertRaises(
            ValueError
        ):
            normalize_spec(
                {
                    "rows": True
                }
            )

    def test_invalid_rates_are_rejected(self):
        with self.assertRaises(
            ValueError
        ):
            normalize_spec(
                {
                    "null_rate": 1.2
                }
            )

        with self.assertRaises(
            ValueError
        ):
            normalize_spec(
                {
                    "outlier_rate": -0.1
                }
            )

        with self.assertRaises(
            TypeError
        ):
            normalize_spec(
                {
                    "null_rate": "abc"
                }
            )

    def test_agent_rejects_invalid_chunk_size(self):
        with self.assertRaises(
            ValueError
        ):
            GenerationAgent(
                router=Mock(),
                chunk_size=0,
            )

    def test_agent_rejects_invalid_llm_cap(self):
        with self.assertRaises(
            ValueError
        ):
            GenerationAgent(
                router=Mock(),
                llm_row_cap=0,
            )

    def test_agent_rejects_non_callable_fallback(self):
        with self.assertRaises(
            TypeError
        ):
            GenerationAgent(
                router=Mock(),
                fallback_fn="not-callable",
            )

    def test_tabular_prompt_contains_required_context(self):
        router = Mock()

        agent = GenerationAgent(
            router=router,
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
                        "name": "email",
                        "type": "email",
                    },
                ]
            },
            "rows": 25,
            "locale": "en_US",
            "rules": {
                "email_domain": "example.test",
            },
            "edge_cases": {
                "nulls": True,
                "outliers": True,
                "rare_patterns": True,
            },
            "seed": 42,
            "null_rate": 0.02,
            "outlier_rate": 0.01,
        }

        prompt = agent.build_prompt(
            spec
        )

        self.assertIn(
            "TASK TYPE: tabular",
            prompt,
        )

        self.assertIn(
            "LOCALE: en_US",
            prompt,
        )

        self.assertIn(
            "ROW COUNT: 25",
            prompt,
        )

        self.assertIn(
            "SEED: 42",
            prompt,
        )

        self.assertIn(
            "NULL RATE TARGET: 0.02",
            prompt,
        )

        self.assertIn(
            "OUTLIER RATE TARGET: 0.01",
            prompt,
        )

        self.assertIn(
            "email_domain",
            prompt,
        )

        self.assertIn(
            "rare_patterns",
            prompt,
        )

        self.assertIn(
            "Return JSON only.",
            prompt,
        )

        self.assertIn(
            'top-level "data" array',
            prompt,
        )

        self.assertNotIn(
            "```",
            prompt,
        )

    def test_relational_prompt_contains_relational_instructions(self):
        agent = GenerationAgent(
            router=Mock()
        )

        prompt = agent.build_prompt(
            {
                "task_type": "relational",
                "schema": {
                    "customers": {},
                    "orders": {},
                    "order_items": {},
                },
                "rows": 10,
            }
        )

        self.assertIn(
            "TASK TYPE: relational",
            prompt,
        )

        self.assertIn(
            "Foreign-key existence",
            prompt,
        )

        self.assertIn(
            "customer profiles",
            prompt,
        )

        self.assertIn(
            "product/SKU descriptions",
            prompt,
        )

        self.assertIn(
            "Return JSON only.",
            prompt,
        )

    def test_document_prompt_contains_document_instructions(self):
        agent = GenerationAgent(
            router=Mock()
        )

        prompt = agent.build_prompt(
            {
                "task_type": "document",
                "schema": {
                    "document_type": "invoice"
                },
                "rows": 5,
            }
        )

        self.assertIn(
            "TASK TYPE: document",
            prompt,
        )

        self.assertIn(
            "invoice or bank-statement",
            prompt,
        )

        self.assertIn(
            "tax labels",
            prompt,
        )

        self.assertIn(
            "running balances",
            prompt,
        )

        self.assertIn(
            "Return JSON only.",
            prompt,
        )

    def test_seed_sample_prompt_is_marked_correctly(self):
        agent = GenerationAgent(
            router=Mock()
        )

        prompt = agent.build_prompt(
            {
                "task_type": "tabular",
                "schema": {
                    "columns": [
                        {
                            "name": "id",
                            "type": "int",
                        }
                    ]
                },
                "rows": 250,
            },
            row_count=25,
            seed_sample=True,
        )

        self.assertIn(
            "This is a seed sample for local scaling.",
            prompt,
        )

        self.assertIn(
            "ROW COUNT: 25",
            prompt,
        )

    def test_parse_generation_json_accepts_json_string(self):
        data = parse_generation_json(
            '{"data": [{"id": 1}]}'
        )

        self.assertEqual(
            data,
            {
                "data": [
                    {
                        "id": 1
                    }
                ]
            },
        )

    def test_parse_generation_json_accepts_dict_and_list(self):
        dictionary = {
            "data": [
                {
                    "id": 1
                }
            ]
        }

        self.assertEqual(
            parse_generation_json(
                dictionary
            ),
            dictionary,
        )

        array = [
            {
                "id": 1
            }
        ]

        self.assertEqual(
            parse_generation_json(
                array
            ),
            array,
        )

    def test_parse_generation_json_removes_code_fence(self):
        fenced = """```json
{"data": [{"id": 1}]}
```"""

        data = parse_generation_json(
            fenced
        )

        self.assertEqual(
            data,
            {
                "data": [
                    {
                        "id": 1
                    }
                ]
            },
        )

    def test_parse_generation_json_rejects_empty_response(self):
        with self.assertRaises(
            ValueError
        ):
            parse_generation_json("")

        with self.assertRaises(
            ValueError
        ):
            parse_generation_json(None)

    def test_parse_generation_json_rejects_malformed_json(self):
        with self.assertRaises(
            ValueError
        ):
            parse_generation_json(
                '{"data": [}'
            )

    def test_merge_list_chunks(self):
        result = merge_generated_chunks(
            [
                [
                    {"id": 1},
                    {"id": 2},
                ],
                [
                    {"id": 3},
                    {"id": 4},
                ],
            ]
        )

        self.assertEqual(
            result,
            [
                {"id": 1},
                {"id": 2},
                {"id": 3},
                {"id": 4},
            ],
        )

    def test_merge_dictionary_chunks(self):
        result = merge_generated_chunks(
            [
                {
                    "customers": [
                        {"id": 1}
                    ],
                    "orders": [
                        {"id": 10}
                    ],
                },
                {
                    "customers": [
                        {"id": 2}
                    ],
                    "orders": [
                        {"id": 11}
                    ],
                },
            ]
        )

        self.assertEqual(
            result,
            {
                "customers": [
                    {"id": 1},
                    {"id": 2},
                ],
                "orders": [
                    {"id": 10},
                    {"id": 11},
                ],
            },
        )

    def test_merge_empty_chunks(self):
        self.assertEqual(
            merge_generated_chunks(
                []
            ),
            [],
        )

    def test_merge_incompatible_chunks_is_rejected(self):
        with self.assertRaises(
            ValueError
        ):
            merge_generated_chunks(
                [
                    [],
                    {},
                ]
            )

    def test_zero_rows_returns_without_calling_router(self):
        router = Mock()

        agent = GenerationAgent(
            router=router
        )

        result = agent.generate(
            {
                "task_type": "tabular",
                "schema": {},
                "rows": 0,
            }
        )

        self.assertIsInstance(
            result,
            GenerationOutput,
        )

        self.assertEqual(
            result.data,
            [],
        )

        self.assertEqual(
            result.provider,
            "none",
        )

        self.assertEqual(
            result.chunks,
            0,
        )

        router.generate.assert_not_called()

    def test_rows_are_chunked_at_25(self):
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

        agent = GenerationAgent(
            router=router,
            chunk_size=25,
            llm_row_cap=200,
        )

        result = agent.generate(
            {
                "task_type": "tabular",
                "schema": {
                    "columns": [
                        {
                            "name": "id",
                            "type": "int",
                        }
                    ]
                },
                "rows": 60,
            }
        )

        self.assertEqual(
            router.generate.call_count,
            3,
        )

        self.assertEqual(
            result.chunks,
            3,
        )

        self.assertEqual(
            result.generated_with_llm,
            3,
        )

        self.assertEqual(
            result.provider,
            "mixed:gemini,openai,anthropic",
        )

        self.assertEqual(
            result.data,
            {
                "data": [
                    {"id": 1},
                    {"id": 2},
                    {"id": 3},
                ]
            },
        )

        first_prompt = (
            router.generate.call_args_list[0]
            .kwargs["prompt"]
        )

        second_prompt = (
            router.generate.call_args_list[1]
            .kwargs["prompt"]
        )

        third_prompt = (
            router.generate.call_args_list[2]
            .kwargs["prompt"]
        )

        self.assertIn(
            "ROW COUNT: 25",
            first_prompt,
        )

        self.assertIn(
            "ROW COUNT: 25",
            second_prompt,
        )

        self.assertIn(
            "ROW COUNT: 10",
            third_prompt,
        )

    def test_rows_above_200_use_seed_sample(self):
        router = Mock()

        router.generate.return_value = (
            FakeRouterResult(
                json.dumps(
                    {
                        "data": [
                            {"id": 1},
                            {"id": 2},
                            {"id": 3},
                        ]
                    }
                ),
                provider="gemini",
            )
        )

        agent = GenerationAgent(
            router=router,
            chunk_size=25,
            llm_row_cap=200,
        )

        result = agent.generate(
            {
                "task_type": "tabular",
                "schema": {
                    "columns": [
                        {
                            "name": "id",
                            "type": "int",
                        }
                    ]
                },
                "rows": 500,
            }
        )

        router.generate.assert_called_once()

        prompt = (
            router.generate.call_args.kwargs[
                "prompt"
            ]
        )

        self.assertIn(
            "ROW COUNT: 25",
            prompt,
        )

        self.assertIn(
            "This is a seed sample for local scaling.",
            prompt,
        )

        self.assertEqual(
            result.provider,
            "gemini",
        )

        self.assertFalse(
            result.used_fallback
        )

        self.assertEqual(
            result.chunks,
            1,
        )

        self.assertEqual(
            result.generated_with_llm,
            25,
        )

        self.assertEqual(
            len(result.data["data"]),
            500,
        )

        self.assertEqual(
            result.data["data"][:3],
            [
                {"id": 1},
                {"id": 2},
                {"id": 3},
            ],
        )

    def test_fallback_is_used_when_router_fails(self):
        router = Mock()

        router.generate.side_effect = (
            AllProvidersFailed(
                "all providers unavailable"
            )
        )

        fallback = Mock(
            return_value=[
                {
                    "id": 1
                },
                {
                    "id": 2
                },
            ]
        )

        agent = GenerationAgent(
            router=router,
            fallback_fn=fallback,
        )

        result = agent.generate(
            {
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
            }
        )

        self.assertTrue(
            result.used_fallback
        )

        self.assertEqual(
            result.provider,
            "faker",
        )

        self.assertEqual(
            result.chunks,
            0,
        )

        self.assertEqual(
            result.data,
            [
                {
                    "id": 1
                },
                {
                    "id": 2
                },
            ],
        )

        fallback.assert_called_once()

    def test_fallback_is_used_after_partial_chunk_failure(self):
        router = Mock()

        router.generate.side_effect = [
            FakeRouterResult(
                '{"data": [{"id": 1}]}',
                provider="gemini",
            ),
            AllProvidersFailed(
                "failure"
            ),
        ]

        fallback = Mock(
            return_value=[
                {
                    "id": 100
                },
                {
                    "id": 101
                },
            ]
        )

        agent = GenerationAgent(
            router=router,
            fallback_fn=fallback,
            chunk_size=25,
        )

        result = agent.generate(
            {
                "task_type": "tabular",
                "schema": {
                    "columns": [
                        {
                            "name": "id",
                            "type": "int",
                        }
                    ]
                },
                "rows": 30,
            }
        )

        self.assertTrue(
            result.used_fallback
        )

        self.assertEqual(
            result.provider,
            "faker",
        )

        self.assertEqual(
            result.chunks,
            1,
        )

        self.assertEqual(
            result.generated_with_llm,
            1,
        )

        self.assertEqual(
            result.data,
            [
                {
                    "id": 100
                },
                {
                    "id": 101
                },
            ],
        )

        fallback.assert_called_once()

    def test_default_fallback_generates_deterministic_basic_records(self):
        router = Mock()

        router.generate.side_effect = (
            AllProvidersFailed(
                "all providers unavailable"
            )
        )

        agent = GenerationAgent(
            router=router
        )

        result = agent.generate(
            {
                "task_type": "tabular",
                "schema": {
                    "columns": [
                        {
                            "name": "id",
                            "type": "int",
                        },
                        {
                            "name": "email",
                            "type": "email",
                        },
                        {
                            "name": "active",
                            "type": "boolean",
                        },
                    ]
                },
                "rows": 3,
            }
        )

        self.assertEqual(
            result.provider,
            "faker",
        )

        self.assertTrue(
            result.used_fallback
        )

        self.assertEqual(
            result.data,
            [
                {
                    "id": 1,
                    "email": "synthetic1@example.test",
                    "active": True,
                },
                {
                    "id": 2,
                    "email": "synthetic2@example.test",
                    "active": False,
                },
                {
                    "id": 3,
                    "email": "synthetic3@example.test",
                    "active": True,
                },
            ],
        )

    def test_default_fallback_relational_shape(self):
        agent = GenerationAgent(
            router=Mock()
        )

        fallback_result = (
            agent._default_fallback(
                GenerationSpec(
                    task_type="relational",
                    schema={},
                    rows=10,
                    locale="en_US",
                    rules={},
                    edge_cases={},
                ),
                10,
            )
        )

        self.assertEqual(
            fallback_result,
            {
                "customers": [],
                "orders": [],
                "order_items": [],
            },
        )

    def test_router_receives_system_prompt(self):
        router = Mock()

        router.generate.return_value = (
            FakeRouterResult(
                '{"data": [{"id": 1}]}',
                provider="mock",
            )
        )

        agent = GenerationAgent(
            router=router
        )

        agent.generate(
            {
                "task_type": "tabular",
                "schema": {
                    "columns": [
                        {
                            "name": "id",
                            "type": "int",
                        }
                    ]
                },
                "rows": 1,
            }
        )

        router.generate.assert_called_once()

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
            "Return valid JSON only",
            kwargs["system"],
        )

    def test_unsupported_task_type_is_rejected(self):
        agent = GenerationAgent(
            router=Mock()
        )

        with self.assertRaises(
            ValueError
        ):
            agent.generate(
                {
                    "task_type": "audio",
                    "rows": 1,
                }
            )

    def test_fallback_callable_supports_positional_signature(self):
        router = Mock()

        router.generate.side_effect = (
            AllProvidersFailed(
                "failure"
            )
        )

        fallback = Mock(
            side_effect=(
                lambda spec, rows: [
                    {
                        "id": 1
                    }
                ]
            )
        )

        agent = GenerationAgent(
            router=router,
            fallback_fn=fallback,
        )

        result = agent.generate(
            {
                "task_type": "tabular",
                "schema": {},
                "rows": 1,
            }
        )

        self.assertTrue(
            result.used_fallback
        )

        self.assertEqual(
            result.data,
            [
                {
                    "id": 1
                }
            ],
        )

    def test_seed_scaling_is_deterministic(self):
        sample = [
            {
                "id": 1
            },
            {
                "id": 2
            },
        ]

        scaled = GenerationAgent._scale_seed_sample(
            sample,
            7,
        )

        self.assertEqual(
            scaled,
            [
                {"id": 1},
                {"id": 2},
                {"id": 1},
                {"id": 2},
                {"id": 1},
                {"id": 2},
                {"id": 1},
            ],
        )

    def test_generation_output_contains_no_unexpected_mutation(self):
        original = {
            "task_type": "tabular",
            "schema": {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                    }
                ]
            },
            "rows": 1,
        }

        router = Mock()

        router.generate.return_value = (
            FakeRouterResult(
                '{"data": [{"id": 1}]}'
            )
        )

        agent = GenerationAgent(
            router=router
        )

        agent.generate(
            original
        )

        self.assertEqual(
            original,
            {
                "task_type": "tabular",
                "schema": {
                    "columns": [
                        {
                            "name": "id",
                            "type": "int",
                        }
                    ]
                },
                "rows": 1,
            },
        )

    def test_build_prompt_rejects_invalid_row_count(self):
        agent = GenerationAgent(
            router=Mock()
        )

        with self.assertRaises(
            ValueError
        ):
            agent.build_prompt(
                {
                    "task_type": "tabular",
                    "schema": {},
                    "rows": 1,
                },
                row_count=-1,
            )

    def test_json_output_from_router_is_passed_into_generation_result(self):
        router = Mock()

        router.generate.return_value = (
            FakeRouterResult(
                '{"data": [{"id": 7}]}',
                provider="openai",
                attempts=2,
            )
        )

        agent = GenerationAgent(
            router=router
        )

        result = agent.generate(
            {
                "task_type": "tabular",
                "schema": {
                    "columns": [
                        {
                            "name": "id",
                            "type": "int",
                        }
                    ]
                },
                "rows": 1,
            }
        )

        self.assertEqual(
            result.provider,
            "openai",
        )

        self.assertFalse(
            result.used_fallback
        )

        self.assertEqual(
            result.data,
            {
                "data": [
                    {
                        "id": 7
                    }
                ]
            },
        )

    def test_generation_spec_is_frozen(self):
        spec = normalize_spec(
            {
                "rows": 2
            }
        )

        with self.assertRaises(
            AttributeError
        ):
            spec.rows = 5


if __name__ == "__main__":
    unittest.main()