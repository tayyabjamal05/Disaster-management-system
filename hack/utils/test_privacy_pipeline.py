"""Standalone tests for utils/privacy_pipeline.py.

No network access is used.
"""

from __future__ import annotations

import hashlib
import unittest

import pandas as pd

from utils.privacy_pipeline import (
    DEFAULT_HASH_LENGTH,
    DEFAULT_NOISE_SCALE,
    SUPPORTED_ACTIONS,
    apply,
    detect_pii_columns,
    normalize_rule,
)


class PrivacyPipelineTests(unittest.TestCase):

    def setUp(self):
        self.df = pd.DataFrame(
            {
                "name": [
                    "Ali Khan",
                    "Sara Ahmed",
                    None,
                ],
                "email": [
                    "ali@example.com",
                    "sara@example.com",
                    None,
                ],
                "phone": [
                    "+92 300 1234567",
                    "+92 301 7654321",
                    None,
                ],
                "address": [
                    "Street 1 Lahore",
                    "Street 2 Islamabad",
                    None,
                ],
                "ssn": [
                    "123-45-6789",
                    "987-65-4321",
                    None,
                ],
                "balance": [
                    100.0,
                    250.0,
                    500.0,
                ],
                "category": [
                    "A",
                    "B",
                    "C",
                ],
                "normal_text": [
                    "hello",
                    "world",
                    "test",
                ],
            }
        )

    def test_constants_are_defined(self):
        self.assertEqual(
            DEFAULT_HASH_LENGTH,
            12,
        )

        self.assertEqual(
            DEFAULT_NOISE_SCALE,
            1.0,
        )

        self.assertEqual(
            SUPPORTED_ACTIONS,
            {
                "mask",
                "hash",
                "noise",
                "none",
            },
        )

    def test_apply_returns_new_dataframe(self):
        result = apply(
            self.df,
            rules={
                "name": "mask",
            },
        )

        self.assertIsInstance(
            result,
            pd.DataFrame,
        )

        self.assertIsNot(
            result,
            self.df,
        )

    def test_apply_does_not_mutate_input(self):
        original = self.df.copy(
            deep=True
        )

        apply(
            self.df,
            rules={
                "name": "mask",
                "email": "hash",
                "balance": "noise",
            },
            salt="test-salt",
            seed=42,
        )

        pd.testing.assert_frame_equal(
            self.df,
            original,
        )

    def test_mask_replaces_non_null_values(self):
        result = apply(
            self.df,
            rules={
                "name": "mask",
            },
        )

        self.assertEqual(
            result.loc[0, "name"],
            "XXXX",
        )

        self.assertEqual(
            result.loc[1, "name"],
            "XXXX",
        )

        self.assertTrue(
            pd.isna(
                result.loc[2, "name"]
            )
        )

    def test_mask_supports_custom_replacement(self):
        result = apply(
            self.df,
            rules={
                "name": {
                    "action": "mask",
                    "replacement": "[MASKED]",
                }
            },
        )

        self.assertEqual(
            result.loc[0, "name"],
            "[MASKED]",
        )

        self.assertEqual(
            result.loc[1, "name"],
            "[MASKED]",
        )

        self.assertTrue(
            pd.isna(
                result.loc[2, "name"]
            )
        )

    def test_hash_uses_salted_sha256_and_default_truncation(self):
        salt = "my-secret-salt"

        result = apply(
            self.df,
            rules={
                "email": "hash",
            },
            salt=salt,
        )

        expected = hashlib.sha256(
            (
                salt
                + ":"
                + "ali@example.com"
            ).encode("utf-8")
        ).hexdigest()[
            :DEFAULT_HASH_LENGTH
        ]

        self.assertEqual(
            result.loc[0, "email"],
            expected,
        )

        self.assertEqual(
            len(
                result.loc[0, "email"]
            ),
            DEFAULT_HASH_LENGTH,
        )

        self.assertTrue(
            pd.isna(
                result.loc[2, "email"]
            )
        )

    def test_same_hash_input_is_deterministic(self):
        first = apply(
            self.df,
            rules={
                "email": "hash",
            },
            salt="same-salt",
        )

        second = apply(
            self.df,
            rules={
                "email": "hash",
            },
            salt="same-salt",
        )

        self.assertEqual(
            first.loc[0, "email"],
            second.loc[0, "email"],
        )

        self.assertEqual(
            first.loc[1, "email"],
            second.loc[1, "email"],
        )

    def test_different_salts_produce_different_hashes(self):
        first = apply(
            self.df,
            rules={
                "email": "hash",
            },
            salt="salt-one",
        )

        second = apply(
            self.df,
            rules={
                "email": "hash",
            },
            salt="salt-two",
        )

        self.assertNotEqual(
            first.loc[0, "email"],
            second.loc[0, "email"],
        )

    def test_hash_supports_custom_length_and_prefix(self):
        result = apply(
            self.df,
            rules={
                "email": {
                    "action": "hash",
                    "length": 20,
                    "prefix": "hash_",
                }
            },
            salt="salt",
        )

        value = result.loc[
            0,
            "email",
        ]

        self.assertTrue(
            value.startswith(
                "hash_"
            )
        )

        self.assertEqual(
            len(value),
            25,
        )

    def test_noise_changes_numeric_values(self):
        result = apply(
            self.df,
            rules={
                "balance": {
                    "action": "noise",
                    "scale": 5,
                }
            },
            seed=42,
        )

        self.assertNotEqual(
            result.loc[0, "balance"],
            self.df.loc[0, "balance"],
        )

        self.assertNotEqual(
            result.loc[1, "balance"],
            self.df.loc[1, "balance"],
        )

        self.assertNotEqual(
            result.loc[2, "balance"],
            self.df.loc[2, "balance"],
        )

    def test_noise_is_deterministic_for_same_seed(self):
        first = apply(
            self.df,
            rules={
                "balance": {
                    "action": "noise",
                    "scale": 5,
                }
            },
            seed=123,
        )

        second = apply(
            self.df,
            rules={
                "balance": {
                    "action": "noise",
                    "scale": 5,
                }
            },
            seed=123,
        )

        pd.testing.assert_series_equal(
            first["balance"],
            second["balance"],
        )

    def test_noise_changes_when_seed_changes(self):
        first = apply(
            self.df,
            rules={
                "balance": {
                    "action": "noise",
                    "scale": 5,
                }
            },
            seed=123,
        )

        second = apply(
            self.df,
            rules={
                "balance": {
                    "action": "noise",
                    "scale": 5,
                }
            },
            seed=456,
        )

        self.assertFalse(
            first["balance"].equals(
                second["balance"]
            )
        )

    def test_noise_is_bounded_by_scale(self):
        scale = 5.0

        result = apply(
            self.df,
            rules={
                "balance": {
                    "action": "noise",
                    "scale": scale,
                }
            },
            seed=42,
        )

        for index in self.df.index:
            original = self.df.loc[
                index,
                "balance",
            ]

            changed = result.loc[
                index,
                "balance",
            ]

            difference = abs(
                changed - original
            )

            self.assertLessEqual(
                difference,
                scale,
            )

    def test_noise_preserves_nulls(self):
        df = pd.DataFrame(
            {
                "amount": [
                    10.0,
                    None,
                    20.0,
                ]
            }
        )

        result = apply(
            df,
            rules={
                "amount": "noise",
            },
            seed=42,
        )

        self.assertFalse(
            pd.isna(
                result.loc[
                    0,
                    "amount",
                ]
            )
        )

        self.assertTrue(
            pd.isna(
                result.loc[
                    1,
                    "amount",
                ]
            )
        )

        self.assertFalse(
            pd.isna(
                result.loc[
                    2,
                    "amount",
                ]
            )
        )

    def test_noise_rejects_non_numeric_column(self):
        with self.assertRaises(
            TypeError
        ):
            apply(
                self.df,
                rules={
                    "category": "noise",
                },
                seed=42,
            )

    def test_none_does_not_change_column(self):
        original = self.df.copy(
            deep=True
        )

        result = apply(
            self.df,
            rules={
                "name": "none",
            },
        )

        pd.testing.assert_series_equal(
            result["name"],
            original["name"],
        )

    def test_explicit_none_overrides_auto_pii_detection(self):
        result = apply(
            self.df,
            rules={
                "email": "none",
            },
            salt="salt",
        )

        self.assertEqual(
            result.loc[0, "email"],
            self.df.loc[0, "email"],
        )

        self.assertEqual(
            result.loc[1, "email"],
            self.df.loc[1, "email"],
        )

    def test_auto_detection_by_column_name(self):
        detected = detect_pii_columns(
            self.df
        )

        self.assertEqual(
            detected["name"],
            "mask",
        )

        self.assertEqual(
            detected["email"],
            "hash",
        )

        self.assertEqual(
            detected["phone"],
            "mask",
        )

        self.assertEqual(
            detected["address"],
            "mask",
        )

        self.assertEqual(
            detected["ssn"],
            "mask",
        )

        self.assertNotIn(
            "balance",
            detected,
        )

        self.assertNotIn(
            "category",
            detected,
        )

    def test_auto_detection_is_applied_by_apply(self):
        result = apply(
            self.df,
            salt="salt",
        )

        self.assertEqual(
            result.loc[0, "name"],
            "XXXX",
        )

        self.assertNotEqual(
            result.loc[0, "email"],
            self.df.loc[0, "email"],
        )

        self.assertEqual(
            len(
                result.loc[
                    0,
                    "email",
                ]
            ),
            DEFAULT_HASH_LENGTH,
        )

        self.assertEqual(
            result.loc[0, "phone"],
            "XXXX",
        )

        self.assertEqual(
            result.loc[0, "address"],
            "XXXX",
        )

        self.assertEqual(
            result.loc[0, "ssn"],
            "XXXX",
        )

        self.assertEqual(
            result.loc[0, "balance"],
            self.df.loc[0, "balance"],
        )

        self.assertEqual(
            result.loc[0, "category"],
            self.df.loc[0, "category"],
        )

    def test_auto_detection_by_email_pattern(self):
        df = pd.DataFrame(
            {
                "contact": [
                    "person1@example.com",
                    "person2@example.org",
                    "person3@example.net",
                ]
            }
        )

        detected = detect_pii_columns(
            df
        )

        self.assertEqual(
            detected["contact"],
            "hash",
        )

    def test_auto_detection_by_phone_pattern(self):
        df = pd.DataFrame(
            {
                "contact_number": [
                    "+92 300 1234567",
                    "+92 301 7654321",
                    "+92 302 1112233",
                ]
            }
        )

        detected = detect_pii_columns(
            df
        )

        self.assertEqual(
            detected["contact_number"],
            "mask",
        )

    def test_auto_detection_by_ssn_pattern(self):
        df = pd.DataFrame(
            {
                "identity": [
                    "123-45-6789",
                    "987-65-4321",
                ]
            }
        )

        detected = detect_pii_columns(
            df
        )

        self.assertEqual(
            detected["identity"],
            "mask",
        )

    def test_name_detection_supports_common_variants(self):
        df = pd.DataFrame(
            {
                "first-name": [
                    "Ali"
                ],
                "last.name": [
                    "Khan"
                ],
                "mobile_number": [
                    "+92 300 1234567"
                ],
                "email_address": [
                    "a@example.com"
                ],
                "street_address": [
                    "Street 1"
                ],
            }
        )

        detected = detect_pii_columns(
            df
        )

        self.assertEqual(
            detected["first-name"],
            "mask",
        )

        self.assertEqual(
            detected["last.name"],
            "mask",
        )

        self.assertEqual(
            detected["mobile_number"],
            "mask",
        )

        self.assertEqual(
            detected["email_address"],
            "hash",
        )

        self.assertEqual(
            detected["street_address"],
            "mask",
        )

    def test_normalize_rule_accepts_string(self):
        self.assertEqual(
            normalize_rule("mask"),
            (
                "mask",
                {},
            ),
        )

        self.assertEqual(
            normalize_rule("HASH"),
            (
                "hash",
                {},
            ),
        )

        self.assertEqual(
            normalize_rule(" none "),
            (
                "none",
                {},
            ),
        )

    def test_normalize_rule_accepts_mapping(self):
        action, options = normalize_rule(
            {
                "action": "hash",
                "length": 16,
                "prefix": "x_",
            }
        )

        self.assertEqual(
            action,
            "hash",
        )

        self.assertEqual(
            options,
            {
                "length": 16,
                "prefix": "x_",
            },
        )

    def test_normalize_rule_accepts_type_alias(self):
        action, options = normalize_rule(
            {
                "type": "mask",
                "replacement": "MASKED",
            }
        )

        self.assertEqual(
            action,
            "mask",
        )

        self.assertEqual(
            options,
            {
                "replacement": "MASKED",
            },
        )

    def test_normalize_rule_none_becomes_none_action(self):
        self.assertEqual(
            normalize_rule(None),
            (
                "none",
                {},
            ),
        )

    def test_invalid_privacy_action_is_rejected(self):
        with self.assertRaises(
            ValueError
        ):
            normalize_rule(
                "encrypt"
            )

    def test_invalid_rule_mapping_without_action_is_rejected(self):
        with self.assertRaises(
            ValueError
        ):
            normalize_rule(
                {
                    "length": 10
                }
            )

    def test_invalid_rule_type_is_rejected(self):
        with self.assertRaises(
            TypeError
        ):
            normalize_rule(
                123
            )

    def test_invalid_hash_length_is_rejected(self):
        with self.assertRaises(
            ValueError
        ):
            apply(
                self.df,
                rules={
                    "email": {
                        "action": "hash",
                        "length": 0,
                    }
                },
                salt="salt",
            )

        with self.assertRaises(
            ValueError
        ):
            apply(
                self.df,
                rules={
                    "email": {
                        "action": "hash",
                        "length": 65,
                    }
                },
                salt="salt",
            )

    def test_invalid_noise_scale_is_rejected(self):
        with self.assertRaises(
            ValueError
        ):
            apply(
                self.df,
                rules={
                    "balance": {
                        "action": "noise",
                        "scale": -1,
                    }
                },
                seed=42,
            )

        with self.assertRaises(
            TypeError
        ):
            apply(
                self.df,
                rules={
                    "balance": {
                        "action": "noise",
                        "scale": "abc",
                    }
                },
                seed=42,
            )

    def test_invalid_seed_is_rejected(self):
        with self.assertRaises(
            TypeError
        ):
            apply(
                self.df,
                rules={
                    "balance": "noise",
                },
                seed="not-an-int",
            )

    def test_invalid_dataframe_is_rejected(self):
        with self.assertRaises(
            TypeError
        ):
            apply(
                [
                    {
                        "name": "Ali"
                    }
                ],
                rules={
                    "name": "mask",
                },
            )

        with self.assertRaises(
            TypeError
        ):
            detect_pii_columns(
                [
                    {
                        "email": "a@example.com"
                    }
                ]
            )

    def test_invalid_rules_mapping_is_rejected(self):
        with self.assertRaises(
            TypeError
        ):
            apply(
                self.df,
                rules=[
                    "name",
                    "mask",
                ],
            )

    def test_missing_columns_in_rules_are_ignored(self):
        df = pd.DataFrame(
            {
                "normal_text": [
                    "hello",
                    "world",
                    "test",
                ]
            }
        )

        result = apply(
            df,
            rules={
                "does_not_exist": "mask",
            },
        )

        pd.testing.assert_frame_equal(
            result,
            df,
        )

    def test_multiple_explicit_rules_work_together(self):
        result = apply(
            self.df,
            rules={
                "name": "mask",
                "email": "hash",
                "balance": {
                    "action": "noise",
                    "scale": 2,
                },
                "category": "none",
            },
            salt="salt",
            seed=99,
        )

        self.assertEqual(
            result.loc[
                0,
                "name",
            ],
            "XXXX",
        )

        self.assertNotEqual(
            result.loc[
                0,
                "email",
            ],
            self.df.loc[
                0,
                "email",
            ],
        )

        self.assertNotEqual(
            result.loc[
                0,
                "balance",
            ],
            self.df.loc[
                0,
                "balance",
            ],
        )

        self.assertEqual(
            result.loc[
                0,
                "category",
            ],
            self.df.loc[
                0,
                "category",
            ],
        )

    def test_null_values_remain_null_for_mask_and_hash(self):
        result = apply(
            self.df,
            rules={
                "name": "mask",
                "email": "hash",
            },
            salt="salt",
        )

        self.assertTrue(
            pd.isna(
                result.loc[
                    2,
                    "name",
                ]
            )
        )

        self.assertTrue(
            pd.isna(
                result.loc[
                    2,
                    "email",
                ]
            )
        )

    def test_auto_detection_empty_column_does_not_crash(self):
        df = pd.DataFrame(
            {
                "unknown": [
                    None,
                    None,
                    None,
                ]
            }
        )

        detected = detect_pii_columns(
            df
        )

        self.assertEqual(
            detected,
            {},
        )

        result = apply(
            df
        )

        pd.testing.assert_frame_equal(
            result,
            df,
        )

    def test_dataframe_index_is_preserved(self):
        df = pd.DataFrame(
            {
                "balance": [
                    10.0,
                    20.0,
                    30.0,
                ]
            },
            index=[
                10,
                20,
                30,
            ],
        )

        result = apply(
            df,
            rules={
                "balance": "noise",
            },
            seed=42,
        )

        self.assertEqual(
            list(result.index),
            [
                10,
                20,
                30,
            ],
        )

    def test_hash_prefix_and_length_are_deterministic(self):
        first = apply(
            self.df,
            rules={
                "email": {
                    "action": "hash",
                    "length": 10,
                    "prefix": "id_",
                }
            },
            salt="same",
        )

        second = apply(
            self.df,
            rules={
                "email": {
                    "action": "hash",
                    "length": 10,
                    "prefix": "id_",
                }
            },
            salt="same",
        )

        self.assertEqual(
            first.loc[
                0,
                "email",
            ],
            second.loc[
                0,
                "email",
            ],
        )

        self.assertTrue(
            first.loc[
                0,
                "email",
            ].startswith("id_")
        )

        self.assertEqual(
            len(
                first.loc[
                    0,
                    "email",
                ]
            ),
            13,
        )


if __name__ == "__main__":
    unittest.main()