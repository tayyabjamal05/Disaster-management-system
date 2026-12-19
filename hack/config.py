"""Configuration and multi-provider LLM routing for HackDataV2.

Provider SDKs are imported lazily so a missing SDK disables that provider
instead of crashing the application.
"""

from __future__ import annotations

import argparse
import importlib
import os
import time
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Optional


DEFAULT_GEMINI_MODEL = "gemini-1.5-flash"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
DEFAULT_ANTHROPIC_MODEL = "claude-3-5-haiku-latest"

# Maximum possible provider calls when each of the three providers
# can receive one 429 retry.
DEFAULT_CALL_BUDGET = 6

PROVIDER_ORDER = ("gemini", "openai", "anthropic")


@dataclass(frozen=True)
class Settings:
    """Runtime configuration loaded from environment variables."""

    gemini_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    anthropic_api_key: Optional[str] = None

    gemini_model: str = DEFAULT_GEMINI_MODEL
    openai_model: str = DEFAULT_OPENAI_MODEL
    anthropic_model: str = DEFAULT_ANTHROPIC_MODEL

    @classmethod
    def from_env(cls, **overrides: Any) -> "Settings":
        """Load settings from environment variables with runtime overrides."""
        values = {
            "gemini_api_key": os.getenv("GEMINI_API_KEY") or None,
            "openai_api_key": os.getenv("OPENAI_API_KEY") or None,
            "anthropic_api_key": os.getenv("ANTHROPIC_API_KEY") or None,
            "gemini_model": (
                os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
                or DEFAULT_GEMINI_MODEL
            ),
            "openai_model": (
                os.getenv("OPENAI_MODEL", DEFAULT_OPENAI_MODEL)
                or DEFAULT_OPENAI_MODEL
            ),
            "anthropic_model": (
                os.getenv("ANTHROPIC_MODEL", DEFAULT_ANTHROPIC_MODEL)
                or DEFAULT_ANTHROPIC_MODEL
            ),
        }

        values.update(
            {
                key: value
                for key, value in overrides.items()
                if value is not None
            }
        )

        return cls(**values)

    def with_overrides(self, **overrides: Any) -> "Settings":
        """Return a new Settings object with runtime overrides."""
        values = {
            "gemini_api_key": self.gemini_api_key,
            "openai_api_key": self.openai_api_key,
            "anthropic_api_key": self.anthropic_api_key,
            "gemini_model": self.gemini_model,
            "openai_model": self.openai_model,
            "anthropic_model": self.anthropic_model,
        }

        values.update(
            {
                key: value
                for key, value in overrides.items()
                if value is not None
            }
        )

        return Settings(**values)

    def __repr__(self) -> str:
        """Return a safe representation that never exposes API keys."""
        gemini_key = "***configured***" if self.gemini_api_key else None
        openai_key = "***configured***" if self.openai_api_key else None
        anthropic_key = "***configured***" if self.anthropic_api_key else None

        return (
            "Settings("
            f"gemini_api_key={gemini_key!r}, "
            f"openai_api_key={openai_key!r}, "
            f"anthropic_api_key={anthropic_key!r}, "
            f"gemini_model={self.gemini_model!r}, "
            f"openai_model={self.openai_model!r}, "
            f"anthropic_model={self.anthropic_model!r}"
            ")"
        )


@dataclass(frozen=True)
class ProviderStatus:
    """Safe provider-attempt information for the UI trace."""

    provider: str
    ok: bool
    error_type: Optional[str]
    latency_ms: float


@dataclass(frozen=True)
class RouterResult:
    """Successful result returned by LLMRouter.generate()."""

    text: str
    provider: str
    attempts: int


class AllProvidersFailed(RuntimeError):
    """Terminal router error after all eligible providers fail."""


@dataclass
class _ProviderAdapter:
    """Internal normalized provider adapter."""

    name: str
    model: str
    api_key: str
    _call: Callable[[str, Optional[str], int], str]

    def generate(
        self,
        prompt: str,
        system: Optional[str],
        max_tokens: int,
    ) -> str:
        return self._call(prompt, system, max_tokens)


class LLMRouter:
    """Gemini -> OpenAI -> Anthropic provider router."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or Settings.from_env()
        self.status_log: list[ProviderStatus] = []

    def generate(
        self,
        prompt: str,
        system: Optional[str] = None,
        budget: int = DEFAULT_CALL_BUDGET,
    ) -> RouterResult:
        """Generate using configured providers with shared call budgeting.

        A 429 gets one retry for the same provider. Other provider failures
        immediately move to the next provider.
        """
        self.status_log.clear()

        try:
            if (
                not isinstance(budget, int)
                or isinstance(budget, bool)
                or budget < 1
            ):
                raise AllProvidersFailed("No provider call budget available")

            if not isinstance(prompt, str) or not prompt.strip():
                raise AllProvidersFailed("Prompt is empty")

            adapters = self._build_adapters()

            if not adapters:
                raise AllProvidersFailed("No configured providers")

            attempts = 0

            for adapter in adapters:
                retry_429_used = False

                while attempts < budget:
                    started = time.perf_counter()

                    try:
                        attempts += 1

                        text = adapter.generate(
                            prompt,
                            system,
                            max_tokens=4096,
                        )

                        text = self._clean_text(text)

                        if not text:
                            self._record(
                                adapter.name,
                                False,
                                "empty_response",
                                started,
                            )
                            break

                        self._record(
                            adapter.name,
                            True,
                            None,
                            started,
                        )

                        return RouterResult(
                            text=text,
                            provider=adapter.name,
                            attempts=attempts,
                        )

                    except Exception as exc:
                        error_type = self._classify_error(exc)

                        self._record(
                            adapter.name,
                            False,
                            error_type,
                            started,
                        )

                        if (
                            error_type == "rate_limit_429"
                            and not retry_429_used
                            and attempts < budget
                        ):
                            retry_429_used = True
                            time.sleep(0.15)
                            continue

                        break

                if attempts >= budget:
                    break

            raise AllProvidersFailed(
                "All configured providers failed or the call budget was exhausted"
            )

        except AllProvidersFailed:
            raise

        except Exception as exc:
            # Nothing except the documented terminal router exception
            # is allowed to escape to callers.
            raise AllProvidersFailed("Provider routing failed") from exc

    def check_providers(self) -> list[ProviderStatus]:
        """Ping every configured provider once using a one-token request."""
        self.status_log.clear()

        for adapter in self._build_adapters():
            started = time.perf_counter()

            try:
                text = self._clean_text(
                    adapter.generate(
                        "ping",
                        None,
                        max_tokens=1,
                    )
                )

                if not text:
                    status = self._make_status(
                        adapter.name,
                        False,
                        "empty_response",
                        started,
                    )
                else:
                    status = self._make_status(
                        adapter.name,
                        True,
                        None,
                        started,
                    )

            except Exception as exc:
                status = self._make_status(
                    adapter.name,
                    False,
                    self._classify_error(exc),
                    started,
                )

            self.status_log.append(status)

        return list(self.status_log)

    def _build_adapters(self) -> list[_ProviderAdapter]:
        """Build only providers whose API keys and SDKs are available."""
        adapters: list[_ProviderAdapter] = []

        for name in PROVIDER_ORDER:
            key = getattr(
                self.settings,
                f"{name}_api_key",
            )

            model = getattr(
                self.settings,
                f"{name}_model",
            )

            # Missing key = silently skip.
            if not key:
                continue

            try:
                call = self._build_provider_call(
                    name,
                    key,
                    model,
                )

            except ImportError:
                self.status_log.append(
                    ProviderStatus(
                        provider=name,
                        ok=False,
                        error_type="missing_sdk",
                        latency_ms=0.0,
                    )
                )
                continue

            except Exception as exc:
                self.status_log.append(
                    ProviderStatus(
                        provider=name,
                        ok=False,
                        error_type=self._classify_error(exc),
                        latency_ms=0.0,
                    )
                )
                continue

            adapters.append(
                _ProviderAdapter(
                    name=name,
                    model=model,
                    api_key=key,
                    _call=call,
                )
            )

        return adapters

    @staticmethod
    def _build_provider_call(
        name: str,
        api_key: str,
        model: str,
    ) -> Callable[[str, Optional[str], int], str]:

        if name == "gemini":
            sdk = importlib.import_module(
                "google.generativeai"
            )

            sdk.configure(api_key=api_key)

            def call(
                prompt: str,
                system: Optional[str],
                max_tokens: int,
            ) -> str:

                kwargs: dict[str, Any] = {}

                if system:
                    kwargs["system_instruction"] = system

                model_client = sdk.GenerativeModel(
                    model,
                    **kwargs,
                )

                response = model_client.generate_content(
                    prompt,
                    generation_config={
                        "max_output_tokens": max_tokens
                    },
                )

                return getattr(
                    response,
                    "text",
                    "",
                ) or ""

            return call

        if name == "openai":
            sdk = importlib.import_module("openai")

            client = sdk.OpenAI(
                api_key=api_key
            )

            def call(
                prompt: str,
                system: Optional[str],
                max_tokens: int,
            ) -> str:

                messages: list[dict[str, str]] = []

                if system:
                    messages.append(
                        {
                            "role": "system",
                            "content": system,
                        }
                    )

                messages.append(
                    {
                        "role": "user",
                        "content": prompt,
                    }
                )

                response = (
                    client.chat.completions.create(
                        model=model,
                        messages=messages,
                        max_tokens=max_tokens,
                    )
                )

                choices = getattr(
                    response,
                    "choices",
                    None,
                ) or []

                if not choices:
                    return ""

                message = getattr(
                    choices[0],
                    "message",
                    None,
                )

                return getattr(
                    message,
                    "content",
                    "",
                ) or ""

            return call

        if name == "anthropic":
            sdk = importlib.import_module(
                "anthropic"
            )

            client = sdk.Anthropic(
                api_key=api_key
            )

            def call(
                prompt: str,
                system: Optional[str],
                max_tokens: int,
            ) -> str:

                kwargs: dict[str, Any] = {
                    "model": model,
                    "max_tokens": max_tokens,
                    "messages": [
                        {
                            "role": "user",
                            "content": prompt,
                        }
                    ],
                }

                if system:
                    kwargs["system"] = system

                response = client.messages.create(
                    **kwargs
                )

                blocks = getattr(
                    response,
                    "content",
                    None,
                ) or []

                texts: list[str] = []

                for block in blocks:
                    block_text = getattr(
                        block,
                        "text",
                        None,
                    )

                    if block_text:
                        texts.append(
                            str(block_text)
                        )

                return "".join(texts)

            return call

        raise ValueError(
            f"Unsupported provider: {name}"
        )

    @staticmethod
    def _clean_text(value: Any) -> str:
        """Normalize provider output into a stripped string."""
        if value is None:
            return ""

        if isinstance(value, str):
            return value.strip()

        return str(value).strip()

    @classmethod
    def _classify_error(
        cls,
        exc: Exception,
    ) -> str:
        """Map provider exceptions into safe trace categories."""
        status_code = cls._status_code(exc)

        if status_code == 429:
            return "rate_limit_429"

        if (
            status_code is not None
            and 500 <= status_code <= 599
        ):
            return "http_5xx"

        name = type(exc).__name__.lower()
        message = str(exc).lower()

        if (
            "timeout" in name
            or "timed out" in message
            or "timeout" in message
        ):
            return "timeout"

        if (
            "ratelimit" in name
            or "rate limit" in message
            or "too many requests" in message
        ):
            return "rate_limit_429"

        network_terms = (
            "connection",
            "connecterror",
            "network",
            "dns",
            "socket",
            "unreachable",
            "temporarily unavailable",
        )

        if any(
            term in name or term in message
            for term in network_terms
        ):
            return "network_error"

        return "provider_error"

    @staticmethod
    def _status_code(
        exc: Exception,
    ) -> Optional[int]:
        """Extract a status code from common SDK exception shapes."""
        candidates: Iterable[Any] = (
            getattr(
                exc,
                "status_code",
                None,
            ),
            getattr(
                exc,
                "status",
                None,
            ),
            getattr(
                getattr(
                    exc,
                    "response",
                    None,
                ),
                "status_code",
                None,
            ),
        )

        for value in candidates:
            if isinstance(value, int):
                return value

            if (
                isinstance(value, str)
                and value.isdigit()
            ):
                return int(value)

        return None

    def _record(
        self,
        provider: str,
        ok: bool,
        error_type: Optional[str],
        started: float,
    ) -> None:
        self.status_log.append(
            self._make_status(
                provider,
                ok,
                error_type,
                started,
            )
        )

    @staticmethod
    def _make_status(
        provider: str,
        ok: bool,
        error_type: Optional[str],
        started: float,
    ) -> ProviderStatus:

        latency_ms = round(
            (
                time.perf_counter()
                - started
            )
            * 1000,
            2,
        )

        return ProviderStatus(
            provider=provider,
            ok=ok,
            error_type=error_type,
            latency_ms=latency_ms,
        )


def _format_check_output(
    statuses: list[ProviderStatus],
) -> str:
    """Format safe provider-check output."""
    if not statuses:
        return "No providers configured."

    lines = [
        "HackDataV2 provider check:"
    ]

    for status in statuses:
        result = (
            "OK"
            if status.ok
            else f"FAILED ({status.error_type})"
        )

        lines.append(
            f"- {status.provider}: "
            f"{result} "
            f"[{status.latency_ms:.2f} ms]"
        )

    return "\n".join(lines)


def main(
    argv: Optional[list[str]] = None,
) -> int:
    """CLI entry point for ``python -m config``."""
    parser = argparse.ArgumentParser(
        description=(
            "HackDataV2 configuration "
            "and provider checks"
        )
    )

    parser.add_argument(
        "--check",
        action="store_true",
        help=(
            "Ping every configured provider "
            "with a one-token request."
        ),
    )

    args = parser.parse_args(argv)

    if not args.check:
        print(Settings.from_env())
        return 0

    router = LLMRouter(
        Settings.from_env()
    )

    statuses = router.check_providers()

    print(
        _format_check_output(
            statuses
        )
    )

    return (
        0
        if statuses
        and all(
            status.ok
            for status in statuses
        )
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())