"""Prompt and generation engine for HackDataV2."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable, Optional

from config import AllProvidersFailed, LLMRouter, RouterResult


DEFAULT_CHUNK_SIZE = 25
DEFAULT_LLM_ROW_CAP = 200


@dataclass(frozen=True)
class GenerationSpec:
    """Normalized specification for a generation request."""

    task_type: str
    schema: dict[str, Any]
    rows: int
    locale: str
    rules: dict[str, Any]
    edge_cases: dict[str, Any]
    seed: Optional[int] = None
    null_rate: float = 0.0
    outlier_rate: float = 0.0


@dataclass(frozen=True)
class GenerationChunkResult:
    """Result of one LLM generation chunk."""

    data: Any
    provider: str
    attempts: int


@dataclass(frozen=True)
class GenerationOutput:
    """Complete generation-agent output."""

    data: Any
    provider: str
    used_fallback: bool
    chunks: int
    generated_with_llm: int
    warnings: list[str]


class GenerationAgent:
    """Build prompts and generate semantic synthetic data through the router."""

    SUPPORTED_TASKS = {
        "tabular",
        "relational",
        "document",
    }

    def __init__(
        self,
        router: Optional[LLMRouter] = None,
        fallback_fn: Optional[Callable[..., Any]] = None,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        llm_row_cap: int = DEFAULT_LLM_ROW_CAP,
    ) -> None:
        if router is None:
            router = LLMRouter()

        if not isinstance(
            chunk_size,
            int,
        ) or isinstance(
            chunk_size,
            bool,
        ) or chunk_size < 1:
            raise ValueError(
                "chunk_size must be a positive integer"
            )

        if not isinstance(
            llm_row_cap,
            int,
        ) or isinstance(
            llm_row_cap,
            bool,
        ) or llm_row_cap < 1:
            raise ValueError(
                "llm_row_cap must be a positive integer"
            )

        if fallback_fn is None:
            fallback_fn = self._default_fallback

        if not callable(fallback_fn):
            raise TypeError(
                "fallback_fn must be callable"
            )

        self.router = router
        self.fallback_fn = fallback_fn
        self.chunk_size = chunk_size
        self.llm_row_cap = llm_row_cap

    def generate(
        self,
        spec: dict[str, Any],
    ) -> GenerationOutput:
        """Generate data for a tabular, relational, or document task."""
        normalized = normalize_spec(spec)

        if normalized.task_type not in self.SUPPORTED_TASKS:
            raise ValueError(
                f"Unsupported task_type: {normalized.task_type}"
            )

        if normalized.rows == 0:
            return GenerationOutput(
                data=[],
                provider="none",
                used_fallback=False,
                chunks=0,
                generated_with_llm=0,
                warnings=[],
            )

        if normalized.rows > self.llm_row_cap:
            seed_rows = min(
                self.chunk_size,
                self.llm_row_cap,
                normalized.rows,
            )

            try:
                result = self._generate_rows(
                    normalized,
                    seed_rows,
                    seed_sample=True,
                )

                scaled = self._scale_seed_sample(
                    result.data,
                    normalized.rows,
                )

                return GenerationOutput(
                    data=scaled,
                    provider=result.provider,
                    used_fallback=False,
                    chunks=1,
                    generated_with_llm=seed_rows,
                    warnings=[
                        (
                            f"Requested {normalized.rows} rows; "
                            f"LLM generated a {seed_rows}-row seed sample "
                            "and the caller can scale it locally."
                        )
                    ],
                )

            except AllProvidersFailed:
                fallback = self._call_fallback(
                    normalized,
                    normalized.rows,
                )

                return GenerationOutput(
                    data=fallback,
                    provider="faker",
                    used_fallback=True,
                    chunks=0,
                    generated_with_llm=0,
                    warnings=[
                        "All LLM providers failed; generated offline."
                    ],
                )

        chunk_results: list[GenerationChunkResult] = []

        remaining = normalized.rows

        try:
            while remaining > 0:
                chunk_rows = min(
                    self.chunk_size,
                    remaining,
                )

                chunk_results.append(
                    self._generate_rows(
                        normalized,
                        chunk_rows,
                        seed_sample=False,
                    )
                )

                remaining -= chunk_rows

        except AllProvidersFailed:
            fallback = self._call_fallback(
                normalized,
                normalized.rows,
            )

            return GenerationOutput(
                data=fallback,
                provider="faker",
                used_fallback=True,
                chunks=len(chunk_results),
                generated_with_llm=sum(
                    _count_records(
                        result.data
                    )
                    for result in chunk_results
                ),
                warnings=[
                    "All LLM providers failed; generated offline."
                ],
            )

        merged = merge_generated_chunks(
            [
                result.data
                for result in chunk_results
            ]
        )

        provider = _combine_providers(
            [
                result.provider
                for result in chunk_results
            ]
        )

        return GenerationOutput(
            data=merged,
            provider=provider,
            used_fallback=False,
            chunks=len(chunk_results),
            generated_with_llm=sum(
                _count_records(
                    result.data
                )
                for result in chunk_results
            ),
            warnings=[],
        )

    def build_prompt(
        self,
        spec: dict[str, Any],
        row_count: Optional[int] = None,
        seed_sample: bool = False,
    ) -> str:
        """Build a task-specific JSON-only generation prompt."""
        normalized = normalize_spec(spec)

        if row_count is None:
            row_count = normalized.rows

        if (
            not isinstance(
                row_count,
                int,
            )
            or isinstance(
                row_count,
                bool,
            )
            or row_count < 0
        ):
            raise ValueError(
                "row_count must be a non-negative integer"
            )

        schema_json = json.dumps(
            normalized.schema,
            ensure_ascii=False,
            indent=2,
            default=str,
        )

        rules_json = json.dumps(
            normalized.rules,
            ensure_ascii=False,
            indent=2,
            default=str,
        )

        edge_cases_json = json.dumps(
            normalized.edge_cases,
            ensure_ascii=False,
            indent=2,
            default=str,
        )

        sample_instruction = (
            "This is a seed sample for local scaling. "
            "Make the sample diverse and representative."
            if seed_sample
            else
            "Generate exactly the requested number of records."
        )

        if normalized.task_type == "tabular":
            body = self._tabular_prompt_body(
                normalized
            )

        elif normalized.task_type == "relational":
            body = self._relational_prompt_body(
                normalized
            )

        else:
            body = self._document_prompt_body(
                normalized
            )

        return (
            "You are the semantic generation component of HackDataV2.\n"
            "Generate synthetic data only. Never use or reproduce real "
            "personal records.\n\n"
            f"TASK TYPE: {normalized.task_type}\n"
            f"LOCALE: {normalized.locale}\n"
            f"ROW COUNT: {row_count}\n"
            f"SEED: {normalized.seed}\n"
            f"NULL RATE TARGET: {normalized.null_rate}\n"
            f"OUTLIER RATE TARGET: {normalized.outlier_rate}\n\n"
            "SCHEMA:\n"
            f"{schema_json}\n\n"
            "USER RULES:\n"
            f"{rules_json}\n\n"
            "EDGE-CASE INSTRUCTIONS:\n"
            f"{edge_cases_json}\n\n"
            f"{sample_instruction}\n\n"
            f"{body}\n\n"
            "IMPORTANT OUTPUT CONTRACT:\n"
            "- Return JSON only.\n"
            "- Do not use markdown fences.\n"
            "- Do not return prose or explanations.\n"
            "- Do not return comments.\n"
            "- Keep all values synthetic.\n"
            "- Preserve the requested schema.\n"
            "- Do not invent top-level formats outside the task contract."
        )

    def _generate_rows(
        self,
        spec: GenerationSpec,
        row_count: int,
        seed_sample: bool,
    ) -> GenerationChunkResult:
        prompt = self.build_prompt(
            {
                "task_type": spec.task_type,
                "schema": spec.schema,
                "rows": row_count,
                "locale": spec.locale,
                "rules": spec.rules,
                "edge_cases": spec.edge_cases,
                "seed": spec.seed,
                "null_rate": spec.null_rate,
                "outlier_rate": spec.outlier_rate,
            },
            row_count=row_count,
            seed_sample=seed_sample,
        )

        system = (
            "You generate only synthetic semantic content for a data "
            "generation pipeline. Never output markdown. Never output prose. "
            "Return valid JSON only."
        )

        result = self.router.generate(
            prompt=prompt,
            system=system,
        )

        return GenerationChunkResult(
            data=parse_generation_json(
                result.text
            ),
            provider=result.provider,
            attempts=result.attempts,
        )

    def _call_fallback(
        self,
        spec: GenerationSpec,
        rows: int,
    ) -> Any:
        """Call the injected fallback without importing an engine."""
        try:
            return self.fallback_fn(
                spec=spec,
                rows=rows,
            )
        except TypeError:
            return self.fallback_fn(
                spec,
                rows,
            )

    @staticmethod
    def _scale_seed_sample(
        sample: Any,
        target_rows: int,
    ) -> Any:
        """Repeat a seed sample deterministically to the requested size."""
        if target_rows <= 0:
            return []

        if isinstance(
            sample,
            list,
        ):
            if not sample:
                return []

            return [
                sample[index % len(sample)]
                for index in range(target_rows)
            ]

        if isinstance(sample, dict):
            return {
                key: GenerationAgent._scale_seed_sample(
                    value,
                    target_rows,
                )
                if isinstance(value, list)
                else value
                for key, value in sample.items()
            }

        return [
            sample
            for _ in range(target_rows)
        ]

    @staticmethod
    def _default_fallback(
        spec: GenerationSpec,
        rows: int,
    ) -> Any:
        """Generate a deterministic minimal JSON structure.

        The real Faker-backed engine is injected later by the engines layer.
        This internal fallback only guarantees a valid callable during unit
        tests or isolated use and does not import engines.
        """
        if spec.task_type == "relational":
            return {
                "customers": [],
                "orders": [],
                "order_items": [],
            }

        if spec.task_type == "document":
            return []

        columns = _schema_columns(
            spec.schema
        )

        records = []

        for index in range(rows):
            record = {}

            for column in columns:
                name = column.get(
                    "name"
                )

                if not name:
                    continue

                column_type = str(
                    column.get(
                        "type",
                        "string",
                    )
                ).lower()

                record[name] = _fallback_value(
                    column_type,
                    index,
                    spec.seed,
                )

            records.append(record)

        return records

    @staticmethod
    def _tabular_prompt_body(
        spec: GenerationSpec,
    ) -> str:
        return (
            "For a tabular task, return an object with a top-level "
            "\"data\" array. Every object in that array must follow the "
            "specified column schema. Supply realistic semantic values, "
            "including requested nulls, outliers, rare categories, and "
            "boundary-style cases where appropriate. Arithmetic constraints "
            "that depend on deterministic post-processing should be left "
            "consistent but are not to be treated as LLM-owned guarantees."
        )

    @staticmethod
    def _relational_prompt_body(
        spec: GenerationSpec,
    ) -> str:
        return (
            "For a relational task, return a JSON object using the table "
            "names defined by the schema. Provide semantic customer "
            "profiles, product/SKU descriptions, and other realistic "
            "content. Foreign-key existence and arithmetic totals are "
            "validated and repaired by deterministic application code, so "
            "the semantic content should be coherent without pretending "
            "that the LLM owns final referential or arithmetic integrity."
        )

    @staticmethod
    def _document_prompt_body(
        spec: GenerationSpec,
    ) -> str:
        return (
            "For a document task, produce semantic content for the "
            "requested invoice or bank-statement records. Include realistic "
            "names, merchant descriptions, line-item descriptions, tax "
            "labels, currencies, and dates according to the schema. Numeric "
            "totals, running balances, and other arithmetic are computed by "
            "application code after this semantic generation step."
        )


def normalize_spec(
    spec: dict[str, Any],
) -> GenerationSpec:
    """Normalize and validate the public generation specification."""
    if not isinstance(
        spec,
        dict,
    ):
        raise TypeError(
            "spec must be a dictionary"
        )

    task_type = str(
        spec.get(
            "task_type",
            "tabular",
        )
    ).strip().lower()

    schema = spec.get(
        "schema",
        {},
    )

    if not isinstance(
        schema,
        dict,
    ):
        raise TypeError(
            "schema must be a dictionary"
        )

    rows = spec.get(
        "rows",
        1,
    )

    if (
        not isinstance(
            rows,
            int,
        )
        or isinstance(
            rows,
            bool,
        )
        or rows < 0
    ):
        raise ValueError(
            "rows must be a non-negative integer"
        )

    locale = str(
        spec.get(
            "locale",
            "en_US",
        )
    ).strip()

    if not locale:
        locale = "en_US"

    rules = spec.get(
        "rules",
        {},
    )

    if rules is None:
        rules = {}

    if not isinstance(
        rules,
        dict,
    ):
        raise TypeError(
            "rules must be a dictionary"
        )

    edge_cases = spec.get(
        "edge_cases",
        {},
    )

    if edge_cases is None:
        edge_cases = {}

    if isinstance(
        edge_cases,
        list,
    ):
        edge_cases = {
            "instructions": edge_cases
        }

    if not isinstance(
        edge_cases,
        dict,
    ):
        raise TypeError(
            "edge_cases must be a dictionary or list"
        )

    seed = spec.get(
        "seed"
    )

    if (
        seed is not None
        and (
            not isinstance(
                seed,
                int,
            )
            or isinstance(
                seed,
                bool,
            )
        )
    ):
        raise TypeError(
            "seed must be an integer or None"
        )

    null_rate = _validate_rate(
        "null_rate",
        spec.get(
            "null_rate",
            0.0,
        ),
    )

    outlier_rate = _validate_rate(
        "outlier_rate",
        spec.get(
            "outlier_rate",
            0.0,
        ),
    )

    return GenerationSpec(
        task_type=task_type,
        schema=schema,
        rows=rows,
        locale=locale,
        rules=rules,
        edge_cases=edge_cases,
        seed=seed,
        null_rate=null_rate,
        outlier_rate=outlier_rate,
    )


def parse_generation_json(
    raw_text: Any,
) -> Any:
    """Parse an LLM JSON response and reject malformed output."""
    if isinstance(
        raw_text,
        (dict, list),
    ):
        return raw_text

    if raw_text is None:
        raise ValueError(
            "Generation response is empty"
        )

    text = str(
        raw_text
    ).strip()

    if not text:
        raise ValueError(
            "Generation response is empty"
        )

    if text.startswith(
        "```"
    ):
        first_newline = text.find(
            "\n"
        )

        if first_newline == -1:
            raise ValueError(
                "Malformed fenced JSON response"
            )

        text = text[
            first_newline + 1:
        ]

        if text.endswith(
            "```"
        ):
            text = text[
                :-3
            ].strip()

    try:
        return json.loads(
            text
        )
    except json.JSONDecodeError as exc:
        raise ValueError(
            "LLM returned malformed JSON: "
            f"{exc.msg}"
        ) from exc


def merge_generated_chunks(
    chunks: list[Any],
) -> Any:
    """Merge chunked LLM responses while preserving their JSON shape."""
    if not chunks:
        return []

    if all(
        isinstance(
            chunk,
            list,
        )
        for chunk in chunks
    ):
        merged: list[Any] = []

        for chunk in chunks:
            merged.extend(
                chunk
            )

        return merged

    if all(
        isinstance(
            chunk,
            dict,
        )
        for chunk in chunks
    ):
        merged_dict: dict[str, Any] = {}

        for chunk in chunks:
            for key, value in chunk.items():
                if key not in merged_dict:
                    merged_dict[key] = (
                        [] if isinstance(
                            value,
                            list,
                        ) else value
                    )

                if isinstance(
                    value,
                    list,
                ):
                    if not isinstance(
                        merged_dict[key],
                        list,
                    ):
                        merged_dict[key] = []

                    merged_dict[key].extend(
                        value
                    )
                else:
                    merged_dict[key] = value

        return merged_dict

    raise ValueError(
        "Cannot merge incompatible generation chunk types"
    )


def _schema_columns(
    schema: dict[str, Any],
) -> list[dict[str, Any]]:
    columns = schema.get(
        "columns",
        [],
    )

    if isinstance(
        columns,
        list,
    ):
        return [
            column
            for column in columns
            if isinstance(
                column,
                dict,
            )
        ]

    return []


def _fallback_value(
    column_type: str,
    index: int,
    seed: Optional[int],
) -> Any:
    offset = (
        seed
        if seed is not None
        else 0
    )

    if column_type in {
        "int",
        "integer",
        "id",
    }:
        return index + 1

    if column_type in {
        "float",
        "amount",
        "number",
        "numeric",
    }:
        return float(
            index + 1 + offset
        )

    if column_type in {
        "bool",
        "boolean",
    }:
        return index % 2 == 0

    if column_type == "email":
        return (
            f"synthetic{index + 1}"
            "@example.test"
        )

    if column_type == "phone":
        return (
            "+100000"
            f"{index + 1:05d}"
        )

    if column_type in {
        "date",
        "datetime",
    }:
        return "2026-01-01"

    if column_type == "category":
        return "category_a"

    if column_type == "name":
        return (
            f"Synthetic Person "
            f"{index + 1}"
        )

    if column_type == "address":
        return (
            f"Synthetic Address "
            f"{index + 1}"
        )

    return (
        f"Synthetic value "
        f"{index + 1}"
    )


def _validate_rate(
    name: str,
    value: Any,
) -> float:
    if isinstance(
        value,
        bool,
    ):
        raise TypeError(
            f"{name} must be a number"
        )

    try:
        numeric = float(
            value
        )
    except (
        TypeError,
        ValueError,
    ) as exc:
        raise TypeError(
            f"{name} must be a number"
        ) from exc

    if not 0.0 <= numeric <= 1.0:
        raise ValueError(
            f"{name} must be between 0 and 1"
        )

    return numeric


def _count_records(
    data: Any,
) -> int:
    if isinstance(
        data,
        list,
    ):
        return len(data)

    if isinstance(
        data,
        dict,
    ):
        for key in (
            "data",
            "rows",
            "records",
            "items",
        ):
            value = data.get(
                key
            )

            if isinstance(
                value,
                list,
            ):
                return len(value)

    return 0


def _combine_providers(
    providers: list[str],
) -> str:
    unique = []

    for provider in providers:
        if provider not in unique:
            unique.append(
                provider
            )

    if not unique:
        return "none"

    if len(unique) == 1:
        return unique[0]

    return "mixed:" + ",".join(
        unique
    )