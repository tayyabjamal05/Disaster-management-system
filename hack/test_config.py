"""Standalone tests for config.py.

All provider calls are mocked. No network access is used.
"""

from __future__ import annotations

import contextlib
import io
import os
import unittest
from unittest.mock import patch

from config import (
    AllProvidersFailed,
    LLMRouter,
    ProviderStatus,
    RouterResult,
    Settings,
)


class ConfigTests(unittest.TestCase):

    def test_settings_load_from_environment_and_runtime_overrides(self):
        env = {
            "GEMINI_API_KEY": "gem-key",
            "OPENAI_API_KEY": "openai-key",
            "ANTHROPIC_API_KEY": "anthropic-key",
            "GEMINI_MODEL": "gemini-test",
            "OPENAI_MODEL": "openai-test",
            "ANTHROPIC_MODEL": "claude-test",
        }

        with patch.dict(
            os.environ,
            env,
            clear=True,
        ):
            settings = Settings.from_env()

        self.assertEqual(
            settings.gemini_api_key,
            "gem-key",
        )
        self.assertEqual(
            settings.openai_api_key,
            "openai-key",
        )
        self.assertEqual(
            settings.anthropic_api_key,
            "anthropic-key",
        )

        self.assertEqual(
            settings.gemini_model,
            "gemini-test",
        )
        self.assertEqual(
            settings.openai_model,
            "openai-test",
        )
        self.assertEqual(
            settings.anthropic_model,
            "claude-test",
        )

        overridden = settings.with_overrides(
            openai_model="runtime-model",
            openai_api_key="runtime-key",
        )

        self.assertEqual(
            overridden.openai_model,
            "runtime-model",
        )
        self.assertEqual(
            overridden.openai_api_key,
            "runtime-key",
        )

        # Original settings stay unchanged.
        self.assertEqual(
            settings.openai_model,
            "openai-test",
        )

    def test_settings_use_prd_defaults_when_environment_is_empty(self):
        with patch.dict(
            os.environ,
            {},
            clear=True,
        ):
            settings = Settings.from_env()

        self.assertIsNone(
            settings.gemini_api_key
        )
        self.assertIsNone(
            settings.openai_api_key
        )
        self.assertIsNone(
            settings.anthropic_api_key
        )

        self.assertEqual(
            settings.gemini_model,
            "gemini-1.5-flash",
        )
        self.assertEqual(
            settings.openai_model,
            "gpt-4o-mini",
        )
        self.assertEqual(
            settings.anthropic_model,
            "claude-3-5-haiku-latest",
        )

        settings_with_key = settings.with_overrides(
            openai_api_key="super-secret"
        )

        # Secrets must never appear in configuration output.
        self.assertNotIn(
            "super-secret",
            repr(settings_with_key),
        )
        self.assertIn(
            "***configured***",
            repr(settings_with_key),
        )

    def test_router_failover_happens_without_leaking_provider_exception(self):
        settings = Settings(
            gemini_api_key="g",
            openai_api_key="o",
            anthropic_api_key="a",
        )

        router = LLMRouter(settings)

        def build_calls(
            name: str,
            key: str,
            model: str,
        ):
            if name == "gemini":

                def gemini_call(
                    prompt,
                    system,
                    max_tokens,
                ):
                    raise RuntimeError(
                        "simulated network outage "
                        "with secret gem-key"
                    )

                return gemini_call

            if name == "openai":
                return (
                    lambda prompt, system, max_tokens:
                    '{"ok": true}'
                )

            return (
                lambda prompt, system, max_tokens:
                "unused"
            )

        with patch.object(
            router,
            "_build_provider_call",
            side_effect=build_calls,
        ):
            result = router.generate(
                "generate json",
                system="system",
                budget=4,
            )

        self.assertIsInstance(
            result,
            RouterResult,
        )
        self.assertEqual(
            result.text,
            '{"ok": true}',
        )
        self.assertEqual(
            result.provider,
            "openai",
        )
        self.assertEqual(
            result.attempts,
            2,
        )

        self.assertEqual(
            [
                status.provider
                for status in router.status_log
            ],
            [
                "gemini",
                "openai",
            ],
        )

        self.assertEqual(
            router.status_log[0].error_type,
            "network_error",
        )

        self.assertTrue(
            router.status_log[1].ok
        )

        # Secret must not appear in trace output.
        self.assertNotIn(
            "gem-key",
            str(router.status_log),
        )

    def test_429_retries_same_provider_once_then_succeeds(self):
        settings = Settings(
            gemini_api_key="g"
        )

        router = LLMRouter(settings)

        calls = []

        class RateLimitError(Exception):
            status_code = 429

        def gemini_call(
            prompt,
            system,
            max_tokens,
        ):
            calls.append(1)

            if len(calls) == 1:
                raise RateLimitError("429")

            return "success"

        with patch.object(
            router,
            "_build_provider_call",
            return_value=gemini_call,
        ):
            with patch(
                "config.time.sleep"
            ) as sleep_mock:

                result = router.generate(
                    "prompt",
                    budget=2,
                )

        self.assertEqual(
            result.provider,
            "gemini",
        )
        self.assertEqual(
            result.attempts,
            2,
        )
        self.assertEqual(
            len(calls),
            2,
        )

        sleep_mock.assert_called_once_with(
            0.15
        )

        self.assertEqual(
            router.status_log[0].error_type,
            "rate_limit_429",
        )

        self.assertTrue(
            router.status_log[1].ok
        )

    def test_429_does_not_retry_when_budget_is_exhausted(self):
        settings = Settings(
            gemini_api_key="g",
            openai_api_key="o",
        )

        router = LLMRouter(settings)

        class RateLimitError(Exception):
            status_code = 429

        def always_429(
            prompt,
            system,
            max_tokens,
        ):
            raise RateLimitError("429")

        with patch.object(
            router,
            "_build_provider_call",
            return_value=always_429,
        ):
            with patch(
                "config.time.sleep"
            ) as sleep_mock:

                with self.assertRaises(
                    AllProvidersFailed
                ):
                    router.generate(
                        "prompt",
                        budget=1,
                    )

        self.assertEqual(
            len(router.status_log),
            1,
        )

        self.assertEqual(
            router.status_log[0].error_type,
            "rate_limit_429",
        )

        sleep_mock.assert_not_called()

    def test_missing_sdk_is_skipped_and_recorded(self):
        settings = Settings(
            gemini_api_key="g",
            openai_api_key="o",
        )

        router = LLMRouter(settings)

        with patch.object(
            router,
            "_build_provider_call",
            side_effect=[
                ImportError("missing"),
                lambda prompt, system, max_tokens:
                "openai ok",
            ],
        ):
            result = router.generate(
                "prompt",
                budget=2,
            )

        self.assertEqual(
            result.provider,
            "openai",
        )

        self.assertEqual(
            result.attempts,
            1,
        )

        self.assertEqual(
            router.status_log[0].provider,
            "gemini",
        )

        self.assertEqual(
            router.status_log[0].error_type,
            "missing_sdk",
        )

    def test_empty_response_fails_over(self):
        settings = Settings(
            gemini_api_key="g",
            openai_api_key="o",
        )

        router = LLMRouter(settings)

        responses = iter(
            [
                "   ",
                "valid",
            ]
        )

        with patch.object(
            router,
            "_build_provider_call",
            side_effect=[
                lambda prompt, system, max_tokens:
                next(responses),
                lambda prompt, system, max_tokens:
                next(responses),
            ],
        ):
            result = router.generate(
                "prompt",
                budget=2,
            )

        self.assertEqual(
            result.provider,
            "openai",
        )

        self.assertEqual(
            result.attempts,
            2,
        )

        self.assertEqual(
            router.status_log[0].error_type,
            "empty_response",
        )

    def test_all_providers_failed_uses_documented_terminal_exception(self):
        settings = Settings(
            gemini_api_key="g",
            openai_api_key="o",
            anthropic_api_key="a",
        )

        router = LLMRouter(settings)

        def fail(
            prompt,
            system,
            max_tokens,
        ):
            raise TimeoutError(
                "network timeout"
            )

        with patch.object(
            router,
            "_build_provider_call",
            return_value=fail,
        ):
            with self.assertRaises(
                AllProvidersFailed
            ):
                router.generate(
                    "prompt",
                    budget=6,
                )

        self.assertEqual(
            [
                status.error_type
                for status in router.status_log
            ],
            [
                "timeout",
                "timeout",
                "timeout",
            ],
        )

    def test_no_configured_providers_fails_cleanly(self):
        router = LLMRouter(
            Settings()
        )

        with self.assertRaises(
            AllProvidersFailed
        ):
            router.generate("prompt")

        self.assertEqual(
            router.status_log,
            [],
        )

    def test_invalid_prompt_and_budget_fail_cleanly(self):
        router = LLMRouter(
            Settings(
                openai_api_key="o"
            )
        )

        with patch.object(
            router,
            "_build_provider_call",
            return_value=(
                lambda p, s, m: "ok"
            ),
        ):
            with self.assertRaises(
                AllProvidersFailed
            ):
                router.generate("   ")

            with self.assertRaises(
                AllProvidersFailed
            ):
                router.generate(
                    "prompt",
                    budget=0,
                )

    def test_provider_check_calls_every_configured_provider_with_one_token(self):
        settings = Settings(
            gemini_api_key="g",
            openai_api_key="o",
            anthropic_api_key="a",
        )

        router = LLMRouter(settings)

        calls = []

        def fake_call(name):
            def call(
                prompt,
                system,
                max_tokens,
            ):
                calls.append(
                    (
                        name,
                        prompt,
                        system,
                        max_tokens,
                    )
                )

                return "ok"

            return call

        with patch.object(
            router,
            "_build_provider_call",
            side_effect=[
                fake_call("gemini"),
                fake_call("openai"),
                fake_call("anthropic"),
            ],
        ):
            statuses = (
                router.check_providers()
            )

        self.assertEqual(
            len(statuses),
            3,
        )

        self.assertTrue(
            all(
                status.ok
                for status in statuses
            )
        )

        self.assertEqual(
            calls,
            [
                (
                    "gemini",
                    "ping",
                    None,
                    1,
                ),
                (
                    "openai",
                    "ping",
                    None,
                    1,
                ),
                (
                    "anthropic",
                    "ping",
                    None,
                    1,
                ),
            ],
        )

    def test_provider_check_retains_missing_sdk_warning(self):
        settings = Settings(
            openai_api_key="o"
        )

        router = LLMRouter(settings)

        with patch.object(
            router,
            "_build_provider_call",
            side_effect=ImportError(
                "missing sdk"
            ),
        ):
            statuses = (
                router.check_providers()
            )

        self.assertEqual(
            len(statuses),
            1,
        )

        self.assertEqual(
            statuses[0].provider,
            "openai",
        )

        self.assertEqual(
            statuses[0].error_type,
            "missing_sdk",
        )

        self.assertFalse(
            statuses[0].ok
        )

    def test_cli_check_has_no_secret_in_output(self):
        settings = Settings(
            openai_api_key="super-secret"
        )

        router = LLMRouter(settings)

        fake_status = [
            ProviderStatus(
                "openai",
                True,
                None,
                1.23,
            )
        ]

        with patch(
            "config.Settings.from_env",
            return_value=settings,
        ):
            with patch.object(
                router,
                "check_providers",
                return_value=fake_status,
            ):
                with patch(
                    "config.LLMRouter",
                    return_value=router,
                ):
                    from config import main

                    buffer = io.StringIO()

                    with contextlib.redirect_stdout(
                        buffer
                    ):
                        code = main(
                            ["--check"]
                        )

        self.assertEqual(
            code,
            0,
        )

        self.assertIn(
            "openai: OK",
            buffer.getvalue(),
        )

        self.assertNotIn(
            "super-secret",
            buffer.getvalue(),
        )


if __name__ == "__main__":
    unittest.main()