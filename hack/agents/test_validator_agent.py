"""Standalone tests for agents/validator_agent.py.

All generation and fallback functions are mocked.
No network access is used.
"""

from __future__ import annotations

import unittest

from agents.validator_agent import (
    ValidationReport,
    build_corrective_prompt,
    strip_code_fences,
    validate_and_correct,
    validate_data,
)


class ValidatorAgentTests(unittest.TestCase):

    def setUp(self):
        self.spec = {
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
                    "name": "email",
                    "type": "email",
                    "rules": {
                        "allow_null": False,
                    },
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
                        ],
                    },
                },
                {
                    "name": "date",
                    "type": "date",
                    "rules": {
                        "date_format": "%Y-%m-%d",
                    },
                },
            ],
            "rows": 2,
        }

        self.valid_json = (
            '{"data": ['
            '{"id": 1, '
            '"email": "a@example.com", '
            '"balance": 100.5, '
            '"category": "A", '
            '"date": "2026-01-01"},'
            '{"id": 2, '
            '"email": "b@example.com", '
            '"balance": 250.0, '
            '"category": "B", '
            '"date": "2026-01-02"}'
            ']}'
        )

    def test_valid_data_passes(self):
        errors = validate_data(
            {
                "data": [
                    {
                        "id": 1,
                        "email": "a@example.com",
                        "balance": 100.5,
                        "category": "A",
                        "date": "2026-01-01",
                    },
                    {
                        "id": 2,
                        "email": "b@example.com",
                        "balance": 250.0,
                        "category": "B",
                        "date": "2026-01-02",
                    },
                ]
            },
            self.spec,
        )

        self.assertEqual(
            errors,
            [],
        )

    def test_code_fences_are_removed(self):
        fenced = """```json
{"data": [{"id": 1}]}
```"""

        cleaned = strip_code_fences(
            fenced
        )

        self.assertEqual(
            cleaned,
            '{"data": [{"id": 1}]}',
        )

    def test_malformed_json_is_reported(self):
        raw = '{"data": [}'

        calls = []
        fallback_calls = []

        def regenerate(prompt):
            calls.append(prompt)
            return self.valid_json

        def fallback():
            fallback_calls.append(True)
            return {"fallback": True}

        report = validate_and_correct(
            raw,
            {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                    }
                ],
                "rows": 2,
            },
            regenerate,
            fallback,
        )

        self.assertIsInstance(
            report,
            ValidationReport,
        )

        self.assertTrue(
            report.passed
        )

        self.assertEqual(
            report.tries,
            2,
        )

        self.assertFalse(
            report.used_fallback
        )

        self.assertEqual(
            len(calls),
            1,
        )

        self.assertEqual(
            len(fallback_calls),
            0,
        )

    def test_missing_column_is_reported(self):
        data = {
            "data": [
                {
                    "id": 1,
                },
                {
                    "id": 2,
                },
            ]
        }

        errors = validate_data(
            data,
            {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                    },
                    {
                        "name": "email",
                        "type": "email",
                    },
                ],
                "rows": 2,
            },
        )

        self.assertTrue(
            any(
                "missing column 'email'"
                in error
                for error in errors
            )
        )

    def test_wrong_type_is_reported(self):
        data = {
            "data": [
                {
                    "id": "one",
                }
            ]
        }

        errors = validate_data(
            data,
            {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                    }
                ],
                "rows": 1,
            },
        )

        self.assertTrue(
            any(
                "does not match type 'int'"
                in error
                for error in errors
            )
        )

    def test_row_count_mismatch_is_reported(self):
        data = {
            "data": [
                {
                    "id": 1,
                }
            ]
        }

        errors = validate_data(
            data,
            {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                    }
                ],
                "rows": 2,
            },
        )

        self.assertTrue(
            any(
                "Row count mismatch"
                in error
                for error in errors
            )
        )

    def test_minimum_and_maximum_rules_are_enforced(self):
        data = {
            "data": [
                {
                    "balance": -5,
                },
                {
                    "balance": 20000,
                },
            ]
        }

        errors = validate_data(
            data,
            {
                "columns": [
                    {
                        "name": "balance",
                        "type": "float",
                        "rules": {
                            "min": 0,
                            "max": 10000,
                        },
                    }
                ],
                "rows": 2,
            },
        )

        self.assertTrue(
            any(
                "below minimum 0"
                in error
                for error in errors
            )
        )

        self.assertTrue(
            any(
                "exceeds maximum 10000"
                in error
                for error in errors
            )
        )

    def test_allowed_categories_are_enforced(self):
        data = {
            "data": [
                {
                    "category": "C",
                }
            ]
        }

        errors = validate_data(
            data,
            {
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
                ],
                "rows": 1,
            },
        )

        self.assertTrue(
            any(
                "not an allowed category"
                in error
                for error in errors
            )
        )

    def test_non_nullable_column_rejects_null(self):
        data = {
            "data": [
                {
                    "email": None,
                }
            ]
        }

        errors = validate_data(
            data,
            {
                "columns": [
                    {
                        "name": "email",
                        "type": "email",
                        "rules": {
                            "allow_null": False,
                        },
                    }
                ],
                "rows": 1,
            },
        )

        self.assertTrue(
            any(
                "cannot be null"
                in error
                for error in errors
            )
        )

    def test_required_rule_rejects_null(self):
        data = {
            "data": [
                {
                    "email": None,
                }
            ]
        }

        errors = validate_data(
            data,
            {
                "columns": [
                    {
                        "name": "email",
                        "type": "email",
                        "rules": {
                            "required": True,
                        },
                    }
                ],
                "rows": 1,
            },
        )

        self.assertTrue(
            any(
                "cannot be null"
                in error
                for error in errors
            )
        )

    def test_unique_rule_is_enforced(self):
        data = {
            "data": [
                {
                    "id": 1,
                },
                {
                    "id": 1,
                },
            ]
        }

        errors = validate_data(
            data,
            {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                        "rules": {
                            "unique": True,
                        },
                    }
                ],
                "rows": 2,
            },
        )

        self.assertTrue(
            any(
                "must be unique"
                in error
                for error in errors
            )
        )

    def test_date_format_is_enforced(self):
        data = {
            "data": [
                {
                    "date": "01-01-2026",
                }
            ]
        }

        errors = validate_data(
            data,
            {
                "columns": [
                    {
                        "name": "date",
                        "type": "date",
                        "rules": {
                            "date_format": "%Y-%m-%d",
                        },
                    }
                ],
                "rows": 1,
            },
        )

        self.assertTrue(
            any(
                "does not match date format"
                in error
                for error in errors
            )
        )

    def test_expected_keys_are_checked(self):
        data = {
            "wrong": []
        }

        errors = validate_data(
            data,
            {
                "expected_keys": [
                    "data"
                ],
                "columns": [],
            },
        )

        self.assertIn(
            "Missing expected key: 'data'",
            errors,
        )

    def test_extra_keys_can_be_rejected(self):
        data = {
            "data": [],
            "extra": True,
        }

        errors = validate_data(
            data,
            {
                "expected_keys": [
                    "data"
                ],
                "allow_extra_keys": False,
                "columns": [],
            },
        )

        self.assertIn(
            "Unexpected key: 'extra'",
            errors,
        )

    def test_correction_prompt_contains_specific_errors(self):
        errors = [
            "Row count mismatch: expected 5 ± 0, got 3",
            "Column 'email', row 1 cannot be null",
        ]

        prompt = build_corrective_prompt(
            raw_text='{"data": []}',
            spec={
                "rows": 5
            },
            errors=errors,
            attempt=1,
            max_tries=3,
        )

        self.assertIn(
            "Row count mismatch",
            prompt,
        )

        self.assertIn(
            "email",
            prompt,
        )

        self.assertIn(
            "Return JSON only",
            prompt,
        )

        self.assertIn(
            "attempt: 1 of 3",
            prompt,
        )

    def test_first_failure_is_corrected_on_second_attempt(self):
        invalid = (
            '{"data": ['
            '{"id": "wrong"}'
            ']}'
        )

        corrected = (
            '{"data": ['
            '{"id": 1}'
            ']}'
        )

        regeneration_prompts = []

        def regenerate(prompt):
            regeneration_prompts.append(
                prompt
            )
            return corrected

        fallback_called = []

        def fallback():
            fallback_called.append(True)
            return {"fallback": True}

        report = validate_and_correct(
            invalid,
            {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                    }
                ],
                "rows": 1,
            },
            regenerate,
            fallback,
            max_tries=3,
        )

        self.assertTrue(
            report.passed
        )

        self.assertEqual(
            report.tries,
            2,
        )

        self.assertFalse(
            report.used_fallback
        )

        self.assertEqual(
            len(regeneration_prompts),
            1,
        )

        self.assertEqual(
            fallback_called,
            [],
        )

        self.assertEqual(
            report.data,
            {
                "data": [
                    {
                        "id": 1
                    }
                ]
            },
        )

    def test_fallback_runs_after_three_failed_attempts(self):
        invalid = (
            '{"data": ['
            '{"id": "wrong"}'
            ']}'
        )

        regeneration_prompts = []

        def regenerate(prompt):
            regeneration_prompts.append(
                prompt
            )
            return invalid

        fallback_result = {
            "data": [
                {
                    "id": 1
                }
            ]
        }

        fallback_calls = []

        def fallback():
            fallback_calls.append(True)
            return fallback_result

        report = validate_and_correct(
            invalid,
            {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                    }
                ],
                "rows": 1,
            },
            regenerate,
            fallback,
            max_tries=3,
        )

        self.assertFalse(
            report.passed
        )

        self.assertEqual(
            report.tries,
            3,
        )

        self.assertTrue(
            report.used_fallback
        )

        self.assertEqual(
            len(regeneration_prompts),
            2,
        )

        self.assertEqual(
            len(fallback_calls),
            1,
        )

        self.assertEqual(
            report.data,
            fallback_result,
        )

        self.assertEqual(
            len(report.errors_per_try),
            3,
        )

    def test_provider_is_preserved_from_regeneration_tuple(self):
        invalid = (
            '{"data": [{"id": "bad"}]}'
        )

        def regenerate(prompt):
            return (
                '{"data": [{"id": 10}]}',
                "openai",
            )

        report = validate_and_correct(
            invalid,
            {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                    }
                ],
                "rows": 1,
            },
            regenerate,
            lambda: {"fallback": True},
        )

        self.assertTrue(
            report.passed
        )

        self.assertEqual(
            report.provider,
            "openai",
        )

    def test_provider_is_preserved_from_result_object(self):
        invalid = (
            '{"data": [{"id": "bad"}]}'
        )

        class FakeResult:
            text = (
                '{"data": [{"id": 20}]}'
            )
            provider = "gemini"

        def regenerate(prompt):
            return FakeResult()

        report = validate_and_correct(
            invalid,
            {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                    }
                ],
                "rows": 1,
            },
            regenerate,
            lambda: {"fallback": True},
        )

        self.assertTrue(
            report.passed
        )

        self.assertEqual(
            report.provider,
            "gemini",
        )

    def test_single_record_object_is_supported(self):
        data = {
            "id": 1,
            "email": "test@example.com",
        }

        errors = validate_data(
            data,
            {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                    },
                    {
                        "name": "email",
                        "type": "email",
                    },
                ],
                "rows": 1,
            },
        )

        self.assertEqual(
            errors,
            [],
        )

    def test_list_of_records_is_supported(self):
        data = [
            {
                "id": 1
            },
            {
                "id": 2
            },
        ]

        errors = validate_data(
            data,
            {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                    }
                ],
                "rows": 2,
            },
        )

        self.assertEqual(
            errors,
            [],
        )

    def test_invalid_max_tries_is_rejected(self):
        with self.assertRaises(
            ValueError
        ):
            validate_and_correct(
                self.valid_json,
                self.spec,
                lambda prompt: self.valid_json,
                lambda: {},
                max_tries=0,
            )

    def test_invalid_callable_is_rejected(self):
        with self.assertRaises(
            TypeError
        ):
            validate_and_correct(
                self.valid_json,
                self.spec,
                None,
                lambda: {},
            )

    def test_errors_are_deduplicated(self):
        data = {
            "data": [
                {
                    "id": "wrong"
                }
            ]
        }

        errors = validate_data(
            data,
            {
                "columns": [
                    {
                        "name": "id",
                        "type": "int",
                    }
                ],
                "rows": 1,
            },
        )

        self.assertEqual(
            len(errors),
            len(set(errors)),
        )


if __name__ == "__main__":
    unittest.main()