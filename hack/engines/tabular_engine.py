"""Tabular synthetic-data engine for HackDataV2."""

from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from typing import Any, Optional

import pandas as pd
from faker import Faker

from agents.generation_agent import (
    DEFAULT_CHUNK_SIZE,
    DEFAULT_LLM_ROW_CAP,
    GenerationAgent,
    GenerationSpec,
    normalize_spec,
    parse_generation_json,
)
from agents.validator_agent import (
    ValidationReport,
    validate_and_correct,
)
from config import (
    DEFAULT_CALL_BUDGET,
    AllProvidersFailed,
    LLMRouter,
    RouterResult,
)


@dataclass
class GenerationResult:
    """Common generation result contract for engines."""

    data: pd.DataFrame
    provider: str
    used_fallback: bool
    report: Optional[ValidationReport] = None
    warnings: list[str] = field(
        default_factory=list
    )


class TabularEngine:
    """Generate flat synthetic tables using LLMs with Faker fallback."""

    def __init__(
        self,
        router: Optional[LLMRouter] = None,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        llm_row_cap: int = DEFAULT_LLM_ROW_CAP,
        call_budget: int = DEFAULT_CALL_BUDGET,
    ) -> None:
        if (
            not isinstance(
                chunk_size,
                int,
            )
            or isinstance(
                chunk_size,
                bool,
            )
            or chunk_size < 1
        ):
            raise ValueError(
                "chunk_size must be a positive integer"
            )

        if (
            not isinstance(
                llm_row_cap,
                int,
            )
            or isinstance(
                llm_row_cap,
                bool,
            )
            or llm_row_cap < 1
        ):
            raise ValueError(
                "llm_row_cap must be a positive integer"
            )

        if (
            not isinstance(
                call_budget,
                int,
            )
            or isinstance(
                call_budget,
                bool,
            )
            or call_budget < 1
        ):
            raise ValueError(
                "call_budget must be a positive integer"
            )

        self.router = (
            router
            if router is not None
            else LLMRouter()
        )

        self.chunk_size = chunk_size
        self.llm_row_cap = llm_row_cap
        self.call_budget = call_budget

        self.generation_agent = GenerationAgent(
            router=self.router,
            chunk_size=chunk_size,
            llm_row_cap=llm_row_cap,
        )

    def generate(
        self,
        spec: dict[str, Any],
    ) -> GenerationResult:
        """Generate a tabular DataFrame from a public specification."""
        normalized = normalize_spec(
            spec
        )

        if normalized.task_type != "tabular":
            raise ValueError(
                "TabularEngine requires task_type='tabular'"
            )

        if normalized.rows == 0:
            return GenerationResult(
                data=self._empty_dataframe(
                    normalized
                ),
                provider="none",
                used_fallback=False,
                report=None,
                warnings=[],
            )

        budget_remaining = [
            self.call_budget
        ]

        warnings: list[str] = []
        provider_names: list[str] = []
        used_fallback = False
        reports: list[ValidationReport] = []

        if normalized.rows > self.llm_row_cap:
            seed_rows = min(
                self.chunk_size,
                self.llm_row_cap,
                normalized.rows,
            )

            seed_spec = GenerationSpec(
                task_type="tabular",
                schema=normalized.schema,
                rows=seed_rows,
                locale=normalized.locale,
                rules=normalized.rules,
                edge_cases=normalized.edge_cases,
                seed=normalized.seed,
                null_rate=normalized.null_rate,
                outlier_rate=normalized.outlier_rate,
            )

            try:
                (
                    seed_data,
                    provider,
                    report,
                    fallback_used,
                ) = self._generate_and_validate_chunk(
                    seed_spec,
                    budget_remaining,
                )

                reports.append(
                    report
                )

                if provider:
                    provider_names.append(
                        provider
                    )

                used_fallback = (
                    used_fallback
                    or fallback_used
                )

                if report.used_fallback:
                    # A failed seed generation should not be repeatedly
                    # scaled. Generate the full requested table locally.
                    warnings.append(
                        "Seed generation failed; generated the requested "
                        "rows with the deterministic Faker fallback."
                    )

                    fallback_df = self._faker_dataframe(
                        normalized,
                        normalized.rows,
                    )

                    fallback_df = self._apply_post_processing(
                        fallback_df,
                        normalized,
                    )

                    return GenerationResult(
                        data=fallback_df,
                        provider="faker",
                        used_fallback=True,
                        report=report,
                        warnings=warnings,
                    )

                seed_df = self._to_dataframe(
                    seed_data,
                    normalized,
                )

                scaled_df = self._scale_dataframe(
                    seed_df,
                    normalized.rows,
                )

                scaled_df = self._apply_post_processing(
                    scaled_df,
                    normalized,
                )

                warnings.append(
                    (
                        f"Requested {normalized.rows} rows; "
                        f"LLM generated a {seed_rows}-row seed sample "
                        "and the remainder was scaled locally."
                    )
                )

                return GenerationResult(
                    data=scaled_df,
                    provider=_combine_providers(
                        provider_names
                    ),
                    used_fallback=used_fallback,
                    report=report,
                    warnings=warnings,
                )

            except AllProvidersFailed:
                fallback_df = self._faker_dataframe(
                    normalized,
                    normalized.rows,
                )

                fallback_df = self._apply_post_processing(
                    fallback_df,
                    normalized,
                )

                warnings.append(
                    "Generated offline."
                )

                return GenerationResult(
                    data=fallback_df,
                    provider="faker",
                    used_fallback=True,
                    report=None,
                    warnings=warnings,
                )

        frames: list[pd.DataFrame] = []
        last_report: Optional[
            ValidationReport
        ] = None

        remaining_rows = normalized.rows

        while remaining_rows > 0:
            chunk_rows = min(
                self.chunk_size,
                remaining_rows,
            )

            chunk_spec = GenerationSpec(
                task_type="tabular",
                schema=normalized.schema,
                rows=chunk_rows,
                locale=normalized.locale,
                rules=normalized.rules,
                edge_cases=normalized.edge_cases,
                seed=normalized.seed,
                null_rate=normalized.null_rate,
                outlier_rate=normalized.outlier_rate,
            )

            try:
                (
                    chunk_data,
                    provider,
                    report,
                    fallback_used,
                ) = self._generate_and_validate_chunk(
                    chunk_spec,
                    budget_remaining,
                )

            except AllProvidersFailed:
                fallback_df = self._faker_dataframe(
                    normalized,
                    normalized.rows,
                )

                fallback_df = self._apply_post_processing(
                    fallback_df,
                    normalized,
                )

                warnings.append(
                    "Generated offline."
                )

                return GenerationResult(
                    data=fallback_df,
                    provider="faker",
                    used_fallback=True,
                    report=last_report,
                    warnings=warnings,
                )

            last_report = report
            reports.append(
                report
            )

            if provider:
                provider_names.append(
                    provider
                )

            used_fallback = (
                used_fallback
                or fallback_used
            )

            chunk_df = self._to_dataframe(
                chunk_data,
                chunk_spec,
            )

            frames.append(
                chunk_df
            )

            remaining_rows -= chunk_rows

        if frames:
            dataframe = pd.concat(
                frames,
                ignore_index=True,
            )
        else:
            dataframe = self._empty_dataframe(
                normalized
            )

        dataframe = self._ensure_row_count(
            dataframe,
            normalized,
        )

        dataframe = self._apply_post_processing(
            dataframe,
            normalized,
        )

        if used_fallback:
            warnings.append(
                "One or more chunks used the deterministic Faker fallback."
            )

        return GenerationResult(
            data=dataframe,
            provider=_combine_providers(
                provider_names
            ),
            used_fallback=used_fallback,
            report=last_report,
            warnings=warnings,
        )

    def faker_fallback(
        self,
        spec: GenerationSpec,
        rows: Optional[int] = None,
    ) -> pd.DataFrame:
        """Public fallback callable suitable for injected generation flows."""
        requested_rows = (
            rows
            if rows is not None
            else spec.rows
        )

        return self._faker_dataframe(
            spec,
            requested_rows,
        )

    def _generate_and_validate_chunk(
        self,
        spec: GenerationSpec,
        budget_remaining: list[int],
    ) -> tuple[
        Any,
        str,
        ValidationReport,
        bool,
    ]:
        """Generate one chunk, validate it, and fallback after 3 failures."""
        if budget_remaining[0] <= 0:
            fallback_data = self._faker_records(
                spec,
                spec.rows,
            )

            report = ValidationReport(
                passed=False,
                tries=0,
                errors_per_try=[
                    [
                        "Shared request call budget exhausted"
                    ]
                ],
                used_fallback=True,
                provider="faker",
                data={
                    "data": fallback_data
                },
            )

            return (
                {
                    "data": fallback_data
                },
                "faker",
                report,
                True,
            )

        prompt = self.generation_agent.build_prompt(
            {
                "task_type": "tabular",
                "schema": spec.schema,
                "rows": spec.rows,
                "locale": spec.locale,
                "rules": spec.rules,
                "edge_cases": spec.edge_cases,
                "seed": spec.seed,
                "null_rate": spec.null_rate,
                "outlier_rate": spec.outlier_rate,
            }
        )

        system_prompt = (
            "You are the semantic generation component of HackDataV2. "
            "Return synthetic data as valid JSON only. No markdown, "
            "prose, comments, or code fences."
        )

        initial_result = self._router_generate(
            prompt,
            system_prompt,
            budget_remaining,
        )

        initial_text = initial_result.text
        current_provider = initial_result.provider

        def regenerate(
            corrective_prompt: str,
        ) -> RouterResult:
            result = self._router_generate(
                corrective_prompt,
                system_prompt,
                budget_remaining,
            )
            return result

        fallback_fn = lambda: {
            "data": self._faker_records(
                spec,
                spec.rows,
            )
        }

        validation_rows = self._raw_record_count(
            initial_text,
            default=spec.rows,
        )

        report = validate_and_correct(
            raw_text=initial_text,
            spec={
                "columns": spec.schema.get(
                    "columns",
                    [],
                ),
                # Row-count mismatch is repaired deterministically by the
                # engine after validation. The validator therefore validates
                # the rows actually returned by the provider.
                "rows": validation_rows,
                "records_key": "data",
            },
            regenerate_fn=regenerate,
            fallback_fn=fallback_fn,
            max_tries=3,
        )

        provider = (
            report.provider
            if report.provider
            else current_provider
        )

        if report.used_fallback:
            provider = "faker"

        return (
            report.data,
            provider,
            report,
            report.used_fallback,
        )

    @staticmethod
    def _raw_record_count(
        raw_text: Any,
        default: int,
    ) -> int:
        """Return the row count present in parseable provider JSON."""
        if not isinstance(
            raw_text,
            str,
        ):
            return default

        cleaned = raw_text.strip()

        if cleaned.startswith("```"):
            lines = cleaned.splitlines()

            if lines and lines[0].strip().startswith("```"):
                lines = lines[1:]

            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]

            cleaned = "\n".join(lines).strip()

        try:
            parsed = json.loads(cleaned)
        except (
            TypeError,
            ValueError,
            json.JSONDecodeError,
        ):
            return default

        if isinstance(
            parsed,
            list,
        ):
            rows = parsed
        elif isinstance(
            parsed,
            dict,
        ):
            rows = parsed.get(
                "data",
                parsed.get(
                    "rows",
                    parsed.get(
                        "records"
                    )
                ),
            )
        else:
            rows = None

        if isinstance(
            rows,
            list,
        ):
            return len(rows)

        return default

    def _router_generate(
        self,
        prompt: str,
        system: str,
        budget_remaining: list[int],
    ) -> RouterResult:
        """Consume from the shared request budget before each router call."""
        if budget_remaining[0] <= 0:
            raise AllProvidersFailed(
                "Shared request call budget exhausted"
            )

        status_log = getattr(
            self.router,
            "status_log",
            [],
        )
        try:
            before_status_count = len(status_log)
        except TypeError:
            # Test doubles may expose status_log as an unsized Mock.
            before_status_count = 0

        try:
            result = self.router.generate(
                prompt=prompt,
                system=system,
                budget=budget_remaining[0],
            )

            consumed = max(
                1,
                result.attempts,
            )

            budget_remaining[0] = max(
                0,
                budget_remaining[0] - consumed,
            )

            return result

        except AllProvidersFailed:
            status_log = getattr(
                self.router,
                "status_log",
                [],
            )
            try:
                after_status_count = len(status_log)
            except TypeError:
                # Test doubles may expose status_log as an unsized Mock.
                after_status_count = before_status_count

            recorded_attempts = max(
                0,
                after_status_count
                - before_status_count,
            )

            consumed = (
                recorded_attempts
                if recorded_attempts > 0
                else 1
            )

            budget_remaining[0] = max(
                0,
                budget_remaining[0] - consumed,
            )

            raise

    def _faker_dataframe(
        self,
        spec: GenerationSpec,
        rows: int,
    ) -> pd.DataFrame:
        records = self._faker_records(
            spec,
            rows,
        )

        return pd.DataFrame(
            records,
            columns=self._column_names(
                spec
            ),
        )

    def _faker_records(
        self,
        spec: GenerationSpec,
        rows: int,
    ) -> list[dict[str, Any]]:
        """Create deterministic local records for all PRD common types."""
        columns = self._column_specs(
            spec
        )

        fake = self._build_faker(
            spec.locale,
            spec.seed,
        )

        rng = random.Random(
            0
            if spec.seed is None
            else spec.seed
        )

        records: list[
            dict[str, Any]
        ] = []

        unique_values: dict[
            str,
            set[Any],
        ] = {
            str(column["name"]): set()
            for column in columns
            if self._column_rules(
                column
            ).get(
                "unique",
                False,
            )
        }

        for row_index in range(rows):
            record: dict[
                str,
                Any
            ] = {}

            for column in columns:
                name = str(
                    column["name"]
                )

                column_type = str(
                    column.get(
                        "type",
                        "string",
                    )
                ).lower()

                rules = self._column_rules(
                    column
                )

                value = self._faker_value(
                    fake=fake,
                    rng=rng,
                    column=column,
                    column_type=column_type,
                    row_index=row_index,
                )

                if self._should_generate_null(
                    rng,
                    rules,
                    spec.null_rate,
                ):
                    value = None

                if rules.get(
                    "unique",
                    False,
                ) and value is not None:
                    value = self._make_unique(
                        value,
                        name,
                        unique_values,
                        column_type,
                        row_index,
                    )

                record[name] = value

            records.append(
                record
            )

        return records

    @staticmethod
    def _build_faker(
        locale: str,
        seed: Optional[int],
    ) -> Faker:
        try:
            fake = Faker(
                locale
            )
        except Exception:
            fake = Faker(
                "en_US"
            )

        fake.seed_instance(
            0
            if seed is None
            else seed
        )

        return fake

    @staticmethod
    def _faker_value(
        fake: Faker,
        rng: random.Random,
        column: dict[str, Any],
        column_type: str,
        row_index: int,
    ) -> Any:
        rules = (
            column.get(
                "rules",
                {},
            )
            or {}
        )

        if column_type in {
            "id",
            "int",
            "integer",
        }:
            minimum = rules.get(
                "min",
                1,
            )
            maximum = rules.get(
                "max",
                max(
                    minimum + 100000,
                    row_index + 1,
                ),
            )

            if rules.get(
                "unique",
                False,
            ):
                return (
                    int(minimum)
                    + row_index
                )

            return rng.randint(
                int(minimum),
                int(maximum),
            )

        if column_type in {
            "float",
            "amount",
            "number",
            "numeric",
        }:
            minimum = float(
                rules.get(
                    "min",
                    0,
                )
            )
            maximum = float(
                rules.get(
                    "max",
                    10000,
                )
            )

            return round(
                rng.uniform(
                    minimum,
                    maximum,
                ),
                2,
            )

        if column_type in {
            "boolean",
            "bool",
        }:
            return bool(
                rng.getrandbits(
                    1
                )
            )

        if column_type == "name":
            return fake.name()

        if column_type == "email":
            return fake.safe_email()

        if column_type == "phone":
            return fake.phone_number()

        if column_type == "address":
            return fake.address().replace(
                "\n",
                ", ",
            )

        if column_type in {
            "date",
            "datetime",
        }:
            return fake.date(
                pattern="%Y-%m-%d"
            )

        if column_type == "category":
            allowed = (
                rules.get(
                    "allowed"
                )
                or rules.get(
                    "categories"
                )
                or [
                    "A",
                    "B",
                    "C",
                ]
            )

            if not isinstance(
                allowed,
                (list, tuple),
            ) or not allowed:
                allowed = [
                    "A",
                    "B",
                    "C",
                ]

            return rng.choice(
                list(
                    allowed
                )
            )

        if column_type in {
            "free_text",
            "text",
            "string",
        }:
            return fake.sentence(
                nb_words=8
            )

        return fake.sentence(
            nb_words=8
        )

    @staticmethod
    def _column_rules(
        column: dict[str, Any],
    ) -> dict[str, Any]:
        rules = column.get(
            "rules",
            {},
        )

        return (
            rules
            if isinstance(
                rules,
                dict,
            )
            else {}
        )

    @staticmethod
    def _should_generate_null(
        rng: random.Random,
        rules: dict[str, Any],
        null_rate: float,
    ) -> bool:
        if null_rate <= 0:
            return False

        if rules.get(
            "allow_null",
            True,
        ) is False:
            return False

        if rules.get(
            "nullable",
            True,
        ) is False:
            return False

        if rules.get(
            "required",
            False,
        ):
            return False

        return (
            rng.random()
            < null_rate
        )

    @staticmethod
    def _make_unique(
        value: Any,
        column_name: str,
        unique_values: dict[
            str,
            set[Any],
        ],
        column_type: str,
        row_index: int,
    ) -> Any:
        seen = unique_values[
            column_name
        ]

        candidate = value

        if candidate not in seen:
            seen.add(
                candidate
            )
            return candidate

        if column_type in {
            "id",
            "int",
            "integer",
        }:
            candidate = (
                int(candidate)
                + row_index
                + 1
            )

            while candidate in seen:
                candidate += 1

            seen.add(
                candidate
            )

            return candidate

        suffix = 1

        while candidate in seen:
            candidate = (
                f"{value}_{suffix}"
            )
            suffix += 1

        seen.add(
            candidate
        )

        return candidate

    def _apply_post_processing(
        self,
        dataframe: pd.DataFrame,
        spec: GenerationSpec,
    ) -> pd.DataFrame:
        """Apply deterministic null/outlier rules after generation."""
        result = dataframe.copy(
            deep=True
        )

        result = self._repair_null_rate(
            result,
            spec,
        )

        result = self._inject_outliers(
            result,
            spec,
        )

        return result

    def _repair_null_rate(
        self,
        dataframe: pd.DataFrame,
        spec: GenerationSpec,
    ) -> pd.DataFrame:
        """Apply the configured null rate deterministically after LLM output."""
        if spec.null_rate <= 0:
            return dataframe

        result = dataframe.copy(
            deep=True
        )

        total_rows = len(
            result
        )

        if total_rows == 0:
            return result

        for column in self._column_specs(
            spec
        ):
            name = str(
                column["name"]
            )

            if name not in result.columns:
                continue

            rules = self._column_rules(
                column
            )

            if not self._nulls_allowed(
                rules
            ):
                continue

            desired = int(
                round(
                    total_rows
                    * spec.null_rate
                )
            )

            if desired <= 0:
                continue

            rng = random.Random(
                self._column_seed(
                    spec.seed,
                    name,
                    "nulls",
                )
            )

            candidate_indexes = [
                index
                for index in result.index
                if not pd.isna(
                    result.at[
                        index,
                        name,
                    ]
                )
            ]

            if not candidate_indexes:
                continue

            desired = min(
                desired,
                len(
                    candidate_indexes
                ),
            )

            selected = rng.sample(
                candidate_indexes,
                desired,
            )

            for index in selected:
                result.at[
                    index,
                    name,
                ] = None

        return result

    def _inject_outliers(
        self,
        dataframe: pd.DataFrame,
        spec: GenerationSpec,
    ) -> pd.DataFrame:
        """Inject bounded deterministic numeric edge values."""
        if spec.outlier_rate <= 0:
            return dataframe

        result = dataframe.copy(
            deep=True
        )

        total_rows = len(
            result
        )

        if total_rows == 0:
            return result

        desired = int(
            round(
                total_rows
                * spec.outlier_rate
            )
        )

        if desired <= 0:
            return result

        numeric_specs = [
            column
            for column in self._column_specs(
                spec
            )
            if str(
                column.get(
                    "type",
                    "",
                )
            ).lower()
            in {
                "int",
                "integer",
                "float",
                "amount",
                "number",
                "numeric",
            }
        ]

        for column in numeric_specs:
            name = str(
                column["name"]
            )

            if name not in result.columns:
                continue

            rules = self._column_rules(
                column
            )

            minimum = rules.get(
                "min"
            )

            maximum = rules.get(
                "max"
            )

            rng = random.Random(
                self._column_seed(
                    spec.seed,
                    name,
                    "outliers",
                )
            )

            candidate_indexes = [
                index
                for index in result.index
                if not pd.isna(
                    result.at[
                        index,
                        name,
                    ]
                )
                and not self._is_existing_outlier_value(
                    result.at[
                        index,
                        name,
                    ],
                    minimum,
                    maximum,
                )
            ]

            if not candidate_indexes:
                continue

            count = min(
                desired,
                len(
                    candidate_indexes
                ),
            )

            selected = rng.sample(
                candidate_indexes,
                count,
            )

            for index in selected:
                current = result.at[
                    index,
                    name,
                ]

                result.at[
                    index,
                    name,
                ] = self._outlier_value(
                    current,
                    minimum,
                    maximum,
                    str(
                        column.get(
                            "type",
                            "float",
                        )
                    ).lower(),
                )

        return result

    @staticmethod
    def _is_existing_outlier_value(
        value: Any,
        minimum: Any,
        maximum: Any,
    ) -> bool:
        if value is None or pd.isna(value):
            return True

        try:
            numeric = float(value)
        except (TypeError, ValueError):
            return True

        if minimum is not None and numeric == float(minimum):
            return True

        if maximum is not None and numeric == float(maximum):
            return True

        return False

    @staticmethod
    def _outlier_value(
        current: Any,
        minimum: Any,
        maximum: Any,
        column_type: str,
    ) -> Any:
        numeric = float(
            current
        )

        if (
            minimum is not None
            and maximum is not None
        ):
            lower = float(
                minimum
            )
            upper = float(
                maximum
            )

            midpoint = (
                lower + upper
            ) / 2.0

            if numeric <= midpoint:
                value = upper
            else:
                value = lower

        elif maximum is not None:
            value = float(
                maximum
            )

        elif minimum is not None:
            value = float(
                minimum
            )

        else:
            magnitude = max(
                abs(numeric),
                1.0,
            )

            if numeric >= 0:
                value = numeric + (
                    magnitude * 3.0
                )
            else:
                value = numeric - (
                    magnitude * 3.0
                )

        if column_type in {
            "int",
            "integer",
            "id",
        }:
            return int(
                round(
                    value
                )
            )

        return round(
            float(value),
            2,
        )

    @staticmethod
    def _nulls_allowed(
        rules: dict[str, Any],
    ) -> bool:
        if rules.get(
            "allow_null",
            True,
        ) is False:
            return False

        if rules.get(
            "nullable",
            True,
        ) is False:
            return False

        if rules.get(
            "required",
            False,
        ):
            return False

        return True

    def _to_dataframe(
        self,
        data: Any,
        spec: GenerationSpec,
    ) -> pd.DataFrame:
        """Convert supported LLM JSON shapes into a DataFrame."""
        if isinstance(
            data,
            dict,
        ):
            rows = data.get(
                "data",
                data.get(
                    "rows",
                    data.get(
                        "records"
                    )
                ),
            )
        else:
            rows = data

        if not isinstance(
            rows,
            list,
        ):
            raise ValueError(
                "Tabular generation did not return a record array"
            )

        normalized_rows = []

        for row in rows:
            if not isinstance(
                row,
                dict,
            ):
                raise ValueError(
                    "Every tabular record must be a JSON object"
                )

            normalized_rows.append(
                row
            )

        columns = self._column_names(
            spec
        )

        dataframe = pd.DataFrame(
            normalized_rows
        )

        for column in columns:
            if column not in dataframe.columns:
                dataframe[column] = None

        return dataframe[
            columns
        ]

    def _ensure_row_count(
        self,
        dataframe: pd.DataFrame,
        spec: GenerationSpec,
    ) -> pd.DataFrame:
        """Ensure the final table contains exactly the requested rows."""
        result = dataframe.copy(
            deep=True
        )

        expected = spec.rows

        if len(result) > expected:
            return result.iloc[
                :expected
            ].reset_index(
                drop=True
            )

        if len(result) == expected:
            return result.reset_index(
                drop=True
            )

        missing = (
            expected
            - len(result)
        )

        # If the provider omitted an entire requested schema column, keep
        # that column null even on Faker-padded rows. The schema is preserved
        # without inventing values for a column the LLM never supplied.
        null_only_columns = [
            column
            for column in result.columns
            if result[column].isna().all()
        ]

        filler = self._faker_dataframe(
            spec,
            missing,
        )

        repaired = pd.concat(
            [
                result,
                filler,
            ],
            ignore_index=True,
        ).iloc[
            :expected
        ].reset_index(
            drop=True
        )

        for column in null_only_columns:
            if column in repaired.columns:
                repaired[column] = None

        return repaired

    def _scale_dataframe(
        self,
        seed_dataframe: pd.DataFrame,
        target_rows: int,
    ) -> pd.DataFrame:
        """Deterministically repeat a validated seed sample."""
        if target_rows <= 0:
            return seed_dataframe.iloc[
                :0
            ].copy()

        if seed_dataframe.empty:
            return seed_dataframe.copy()

        indexes = [
            index
            for index in range(
                target_rows
            )
        ]

        selected = [
            seed_dataframe.iloc[
                index
                % len(seed_dataframe)
            ]
            for index in indexes
        ]

        return pd.DataFrame(
            selected
        ).reset_index(
            drop=True
        )

    @staticmethod
    def _column_specs(
        spec: GenerationSpec,
    ) -> list[dict[str, Any]]:
        columns = spec.schema.get(
            "columns",
            [],
        )

        if not isinstance(
            columns,
            list,
        ):
            return []

        return [
            column
            for column in columns
            if isinstance(
                column,
                dict,
            )
            and isinstance(
                column.get(
                    "name"
                ),
                str,
            )
            and column.get(
                "name"
            )
        ]

    def _column_names(
        self,
        spec: GenerationSpec,
    ) -> list[str]:
        return [
            str(
                column["name"]
            )
            for column in self._column_specs(
                spec
            )
        ]

    def _empty_dataframe(
        self,
        spec: GenerationSpec,
    ) -> pd.DataFrame:
        return pd.DataFrame(
            columns=self._column_names(
                spec
            )
        )

    @staticmethod
    def _column_seed(
        seed: Optional[int],
        column_name: str,
        operation: str,
    ) -> int:
        base = (
            0
            if seed is None
            else int(seed)
        )

        material = (
            f"{base}:"
            f"{column_name}:"
            f"{operation}"
        )

        value = 0

        for character in material:
            value = (
                value * 31
                + ord(character)
            ) % (
                2**32
            )

        return value


def _combine_providers(
    providers: list[str],
) -> str:
    unique: list[str] = []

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


__all__ = [
    "GenerationResult",
    "TabularEngine",
]