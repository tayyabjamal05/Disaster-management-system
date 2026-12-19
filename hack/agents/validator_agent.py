"""Validation and self-correction agent for HackDataV2.

This module contains no engine imports. Generation/recovery behavior is
provided through injected callables, which keeps dependency direction safe.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Optional


DEFAULT_MAX_TRIES = 3
DEFAULT_ROW_TOLERANCE = 0


@dataclass
class ValidationReport:
    """Result of validation and correction attempts."""

    passed: bool
    tries: int
    errors_per_try: list[list[str]] = field(default_factory=list)
    used_fallback: bool = False
    provider: Optional[str] = None

    # The validated/fallback data is kept here so callers can consume the
    # successful result without breaking the PRD's ValidationReport contract.
    data: Any = None


def validate_and_correct(
    raw_text: Any,
    spec: dict[str, Any],
    regenerate_fn: Callable[[str], Any],
    fallback_fn: Callable[[], Any],
    max_tries: int = DEFAULT_MAX_TRIES,
) -> ValidationReport:
    """Validate generated JSON and ask the generator to correct failures.

    Parameters
    ----------
    raw_text:
        Initial LLM response. It may contain markdown fences around JSON.
    spec:
        Generation specification containing expected structure and rules.
    regenerate_fn:
        Injected callable used to regenerate/correct the response. It must
        accept a corrective prompt and return either:
          - raw JSON text,
          - (raw_text, provider),
          - an object with ``text`` and optional ``provider`` attributes.
    fallback_fn:
        Injected callable used after the final failed validation attempt.
    max_tries:
        Maximum number of validation attempts. The PRD default is 3.

    Returns
    -------
    ValidationReport
        Validation state, detailed errors, fallback status, provider, and
        validated/fallback data.

    Notes
    -----
    The function never imports any engine. The fallback implementation is
    injected by the caller, preventing circular imports.
    """
    if not isinstance(spec, dict):
        raise TypeError("spec must be a dictionary")

    if not callable(regenerate_fn):
        raise TypeError("regenerate_fn must be callable")

    if not callable(fallback_fn):
        raise TypeError("fallback_fn must be callable")

    if (
        not isinstance(max_tries, int)
        or isinstance(max_tries, bool)
        or max_tries < 1
    ):
        raise ValueError("max_tries must be a positive integer")

    current_raw = raw_text
    errors_per_try: list[list[str]] = []
    last_provider: Optional[str] = None

    for attempt in range(1, max_tries + 1):
        parsed, parse_errors = _parse_json(current_raw)

        if parse_errors:
            errors = parse_errors
        else:
            errors = validate_data(
                parsed,
                spec,
            )

        errors_per_try.append(errors)

        if not errors:
            provider = (
                last_provider
                if last_provider is not None
                else _extract_provider(current_raw)
            )

            return ValidationReport(
                passed=True,
                tries=attempt,
                errors_per_try=errors_per_try,
                used_fallback=False,
                provider=provider,
                data=parsed,
            )

        if attempt == max_tries:
            break

        corrective_prompt = build_corrective_prompt(
            raw_text=current_raw,
            spec=spec,
            errors=errors,
            attempt=attempt,
            max_tries=max_tries,
        )

        regeneration = regenerate_fn(
            corrective_prompt
        )

        current_raw, last_provider = _extract_regeneration(
            regeneration
        )

    fallback_data = fallback_fn()

    return ValidationReport(
        passed=False,
        tries=max_tries,
        errors_per_try=errors_per_try,
        used_fallback=True,
        provider=last_provider,
        data=fallback_data,
    )


def validate_data(
    data: Any,
    spec: dict[str, Any],
) -> list[str]:
    """Validate structure, row count, and column rules."""
    errors: list[str] = []

    errors.extend(
        _validate_expected_keys(
            data,
            spec,
        )
    )

    records = _extract_records(
        data,
        spec,
    )

    if records is None:
        errors.append(
            "Expected a JSON object or array containing records"
        )
        return _deduplicate(errors)

    errors.extend(
        _validate_row_count(
            records,
            spec,
        )
    )

    columns = spec.get(
        "columns",
        [],
    )

    if columns and not isinstance(columns, list):
        errors.append(
            "spec.columns must be a list"
        )
        return _deduplicate(errors)

    for index, column in enumerate(columns):
        if not isinstance(column, dict):
            errors.append(
                f"Column specification at index {index} is not an object"
            )
            continue

        name = column.get("name")

        if not isinstance(name, str) or not name:
            errors.append(
                f"Column specification at index {index} has no valid name"
            )
            continue

        column_type = column.get(
            "type",
            "string",
        )

        rules = column.get(
            "rules",
            {},
        )

        if rules is None:
            rules = {}

        if not isinstance(rules, dict):
            errors.append(
                f"Column '{name}' rules must be an object"
            )
            rules = {}

        _validate_column_name_and_type(
            records=records,
            name=name,
            column_type=column_type,
            errors=errors,
        )

        _validate_column_rules(
            records=records,
            name=name,
            column_type=column_type,
            rules=rules,
            errors=errors,
        )

    errors.extend(
        _validate_duplicate_rows(
            records,
            columns,
            spec,
        )
    )

    return _deduplicate(errors)


def build_corrective_prompt(
    raw_text: Any,
    spec: dict[str, Any],
    errors: list[str],
    attempt: int,
    max_tries: int,
) -> str:
    """Build a corrective prompt containing the exact validation failures."""
    spec_json = json.dumps(
        spec,
        ensure_ascii=False,
        indent=2,
        default=str,
    )

    raw_json = _strip_code_fences(
        _stringify(raw_text)
    )

    error_lines = "\n".join(
        f"{index}. {error}"
        for index, error in enumerate(
            errors,
            start=1,
        )
    )

    return (
        "Correct the generated synthetic data according to the validation "
        "errors below.\n\n"
        f"Validation attempt: {attempt} of {max_tries}\n\n"
        "SPECIFICATION:\n"
        f"{spec_json}\n\n"
        "VALIDATION ERRORS:\n"
        f"{error_lines}\n\n"
        "PREVIOUS RESPONSE:\n"
        f"{raw_json}\n\n"
        "Return JSON only. Do not return markdown fences. Do not return "
        "explanation or prose. Preserve valid values and change only what "
        "is necessary to satisfy the specification and the listed errors."
    )


def strip_code_fences(raw_text: Any) -> str:
    """Public helper that strips common markdown JSON fences."""
    return _strip_code_fences(
        _stringify(raw_text)
    ).strip()


def _parse_json(
    raw_text: Any,
) -> tuple[Any, list[str]]:
    """Strip markdown fences and parse JSON."""
    cleaned = strip_code_fences(
        raw_text
    )

    if not cleaned:
        return None, [
            "Generated response is empty"
        ]

    try:
        return (
            json.loads(cleaned),
            [],
        )
    except json.JSONDecodeError as exc:
        return None, [
            "Malformed JSON: "
            f"{exc.msg} at line {exc.lineno}, column {exc.colno}"
        ]


def _validate_expected_keys(
    data: Any,
    spec: dict[str, Any],
) -> list[str]:
    """Check required top-level keys when the specification defines them."""
    errors: list[str] = []

    expected_keys = spec.get(
        "expected_keys"
    )

    if expected_keys is None:
        return errors

    if not isinstance(expected_keys, list):
        return [
            "spec.expected_keys must be a list"
        ]

    if not isinstance(data, dict):
        return [
            "Expected a JSON object because expected_keys are defined"
        ]

    expected = {
        str(key)
        for key in expected_keys
    }

    actual = set(data.keys())

    missing = sorted(
        expected - actual
    )

    extra = spec.get(
        "allow_extra_keys",
        True,
    )

    unexpected = (
        sorted(actual - expected)
        if extra is False
        else []
    )

    for key in missing:
        errors.append(
            f"Missing expected key: '{key}'"
        )

    for key in unexpected:
        errors.append(
            f"Unexpected key: '{key}'"
        )

    return errors


def _extract_records(
    data: Any,
    spec: dict[str, Any],
) -> Optional[list[dict[str, Any]]]:
    """Normalize supported JSON shapes into a list of row dictionaries."""
    if isinstance(data, list):
        if all(
            isinstance(item, dict)
            for item in data
        ):
            return data

        return None

    if not isinstance(data, dict):
        return None

    configured_key = spec.get(
        "records_key"
    )

    candidate_keys = []

    if configured_key:
        candidate_keys.append(
            configured_key
        )

    candidate_keys.extend(
        [
            "data",
            "rows",
            "records",
            "items",
        ]
    )

    for key in candidate_keys:
        value = data.get(key)

        if isinstance(value, list):
            if all(
                isinstance(item, dict)
                for item in value
            ):
                return value

    # A single object can represent one record.
    columns = spec.get("columns")

    if isinstance(columns, list):
        column_names = {
            column.get("name")
            for column in columns
            if isinstance(column, dict)
            and isinstance(
                column.get("name"),
                str,
            )
        }

        if column_names and column_names.issubset(
            data.keys()
        ):
            return [data]

    return None


def _validate_row_count(
    records: list[dict[str, Any]],
    spec: dict[str, Any],
) -> list[str]:
    """Check row count using the requested tolerance."""
    expected = spec.get("rows")

    if expected is None:
        expected = spec.get(
            "row_count"
        )

    if expected is None:
        return []

    if (
        not isinstance(expected, int)
        or isinstance(expected, bool)
        or expected < 0
    ):
        return [
            "spec.rows/row_count must be a non-negative integer"
        ]

    tolerance = spec.get(
        "row_tolerance",
        DEFAULT_ROW_TOLERANCE,
    )

    if (
        not isinstance(tolerance, int)
        or isinstance(tolerance, bool)
        or tolerance < 0
    ):
        tolerance = DEFAULT_ROW_TOLERANCE

    actual = len(records)

    lower = max(
        0,
        expected - tolerance,
    )
    upper = expected + tolerance

    if not (
        lower <= actual <= upper
    ):
        return [
            f"Row count mismatch: expected {expected} "
            f"± {tolerance}, got {actual}"
        ]

    return []


def _validate_column_name_and_type(
    records: list[dict[str, Any]],
    name: str,
    column_type: Any,
    errors: list[str],
) -> None:
    """Validate required column presence and basic value types."""
    normalized_type = str(
        column_type
    ).lower()

    supported_types = {
        "int",
        "integer",
        "float",
        "number",
        "numeric",
        "bool",
        "boolean",
        "string",
        "text",
        "free_text",
        "name",
        "email",
        "phone",
        "address",
        "date",
        "datetime",
        "amount",
        "category",
        "id",
    }

    if normalized_type not in supported_types:
        errors.append(
            f"Column '{name}' has unsupported type "
            f"'{column_type}'"
        )
        return

    for row_index, row in enumerate(records):
        if name not in row:
            errors.append(
                f"Row {row_index + 1} is missing column '{name}'"
            )
            continue

        value = row[name]

        if _is_null(value):
            # Nullability is checked separately through rules.
            continue

        if not _value_matches_type(
            value,
            normalized_type,
        ):
            errors.append(
                f"Column '{name}', row {row_index + 1}: "
                f"value {value!r} does not match type '{column_type}'"
            )


def _validate_column_rules(
    records: list[dict[str, Any]],
    name: str,
    column_type: Any,
    rules: dict[str, Any],
    errors: list[str],
) -> None:
    """Validate nullability, ranges, categories and date formats."""
    allow_null = rules.get(
        "allow_null",
        True,
    )

    if (
        "nullable" in rules
        and not bool(rules["nullable"])
    ):
        allow_null = False

    if (
        "required" in rules
        and bool(rules["required"])
    ):
        allow_null = False

    minimum = rules.get(
        "min",
        rules.get(
            "minimum"
        ),
    )

    maximum = rules.get(
        "max",
        rules.get(
            "maximum"
        ),
    )

    allowed = rules.get(
        "allowed",
        rules.get(
            "categories",
            rules.get(
                "enum"
            ),
        ),
    )

    date_format = rules.get(
        "date_format",
        rules.get(
            "format"
        ),
    )

    normalized_type = str(
        column_type
    ).lower()

    for row_index, row in enumerate(records):
        if name not in row:
            continue

        value = row[name]

        if _is_null(value):
            if not allow_null:
                errors.append(
                    f"Column '{name}', row {row_index + 1} "
                    "cannot be null"
                )
            continue

        numeric_value = _coerce_number(
            value
        )

        if (
            minimum is not None
            and numeric_value is not None
            and numeric_value < minimum
        ):
            errors.append(
                f"Column '{name}', row {row_index + 1}: "
                f"value {value!r} is below minimum {minimum}"
            )

        if (
            maximum is not None
            and numeric_value is not None
            and numeric_value > maximum
        ):
            errors.append(
                f"Column '{name}', row {row_index + 1}: "
                f"value {value!r} exceeds maximum {maximum}"
            )

        if (
            allowed is not None
            and isinstance(allowed, (list, tuple, set))
            and value not in allowed
        ):
            errors.append(
                f"Column '{name}', row {row_index + 1}: "
                f"value {value!r} is not an allowed category"
            )

        if (
            date_format
            and normalized_type
            in {
                "date",
                "datetime",
            }
            and not _matches_date_format(
                value,
                str(date_format),
            )
        ):
            errors.append(
                f"Column '{name}', row {row_index + 1}: "
                f"value {value!r} does not match date format "
                f"'{date_format}'"
            )


def _validate_duplicate_rows(
    records: list[dict[str, Any]],
    columns: list[Any],
    spec: dict[str, Any],
) -> list[str]:
    """Check uniqueness when a column has rules.unique=True."""
    errors: list[str] = []

    for column in columns:
        if not isinstance(
            column,
            dict,
        ):
            continue

        name = column.get("name")
        rules = column.get(
            "rules",
            {},
        )

        if not name or not isinstance(
            rules,
            dict,
        ):
            continue

        if not rules.get(
            "unique",
            False,
        ):
            continue

        seen: set[Any] = set()

        for row_index, row in enumerate(
            records
        ):
            if name not in row:
                continue

            value = row[name]

            if _is_null(value):
                continue

            try:
                duplicate = value in seen
            except TypeError:
                duplicate = False

            if duplicate:
                errors.append(
                    f"Column '{name}' must be unique; "
                    f"duplicate value {value!r} at row {row_index + 1}"
                )
            else:
                try:
                    seen.add(value)
                except TypeError:
                    errors.append(
                        f"Column '{name}', row {row_index + 1}: "
                        "value cannot be checked for uniqueness"
                    )

    return errors


def _value_matches_type(
    value: Any,
    column_type: str,
) -> bool:
    """Return whether a value matches a supported basic type."""
    if column_type in {
        "int",
        "integer",
        "id",
    }:
        return (
            isinstance(value, int)
            and not isinstance(value, bool)
        )

    if column_type in {
        "float",
        "number",
        "numeric",
        "amount",
    }:
        return (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
        )

    if column_type in {
        "bool",
        "boolean",
    }:
        return isinstance(
            value,
            bool,
        )

    if column_type in {
        "string",
        "text",
        "free_text",
        "name",
        "email",
        "phone",
        "address",
        "date",
        "datetime",
        "category",
    }:
        return isinstance(
            value,
            str,
        )

    return True


def _matches_date_format(
    value: Any,
    date_format: str,
) -> bool:
    """Validate a date/datetime string with datetime.strptime."""
    if not isinstance(
        value,
        str,
    ):
        return False

    try:
        datetime.strptime(
            value,
            date_format,
        )
        return True
    except (
        TypeError,
        ValueError,
    ):
        return False


def _coerce_number(
    value: Any,
) -> Optional[float]:
    """Convert numeric values into a comparison-friendly float."""
    if isinstance(value, bool):
        return None

    if isinstance(
        value,
        (int, float),
    ):
        return float(value)

    return None


def _is_null(
    value: Any,
) -> bool:
    """Handle JSON null and common null-like values safely."""
    return value is None


def _strip_code_fences(
    raw_text: str,
) -> str:
    """Remove markdown code fences and surrounding whitespace."""
    text = raw_text.strip()

    fenced = re.fullmatch(
        r"```(?:json|JSON)?\s*(.*?)\s*```",
        text,
        flags=re.DOTALL,
    )

    if fenced:
        return fenced.group(1).strip()

    # Handles text containing one fenced JSON block.
    embedded = re.search(
        r"```(?:json|JSON)?\s*(.*?)\s*```",
        text,
        flags=re.DOTALL,
    )

    if embedded:
        return embedded.group(1).strip()

    return text


def _stringify(
    value: Any,
) -> str:
    """Convert provider values to text without exposing implementation data."""
    if value is None:
        return ""

    if isinstance(
        value,
        str,
    ):
        return value

    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            default=str,
        )
    except (
        TypeError,
        ValueError,
    ):
        return str(value)


def _extract_regeneration(
    result: Any,
) -> tuple[Any, Optional[str]]:
    """Normalize common regenerate_fn return shapes."""
    if isinstance(
        result,
        tuple,
    ) and len(result) == 2:
        return result[0], (
            str(result[1])
            if result[1] is not None
            else None
        )

    if hasattr(
        result,
        "text",
    ):
        provider = getattr(
            result,
            "provider",
            None,
        )

        return (
            getattr(
                result,
                "text",
                "",
            ),
            str(provider)
            if provider is not None
            else None,
        )

    return result, None


def _extract_provider(
    value: Any,
) -> Optional[str]:
    """Extract provider metadata when supplied on an object."""
    provider = getattr(
        value,
        "provider",
        None,
    )

    if provider is None:
        return None

    return str(provider)


def _deduplicate(
    errors: list[str],
) -> list[str]:
    """Keep error order while removing duplicates."""
    seen: set[str] = set()
    result: list[str] = []

    for error in errors:
        if error not in seen:
            seen.add(error)
            result.append(error)

    return result