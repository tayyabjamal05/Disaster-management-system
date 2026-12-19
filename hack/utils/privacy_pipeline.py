"""Column-level privacy pipeline for HackDataV2.

The pipeline is intentionally self-contained and does not depend on any
generation engine. It returns a new DataFrame and never mutates the input.
"""

from __future__ import annotations

import hashlib
from typing import Any, Mapping, Optional

import pandas as pd


DEFAULT_HASH_LENGTH = 12
DEFAULT_NOISE_SCALE = 1.0

SUPPORTED_ACTIONS = {
    "mask",
    "hash",
    "noise",
    "none",
}

_PII_NAME_RULES = {
    "name": "mask",
    "full_name": "mask",
    "first_name": "mask",
    "last_name": "mask",
    "firstname": "mask",
    "lastname": "mask",
    "email": "hash",
    "email_address": "hash",
    "e_mail": "hash",
    "phone": "mask",
    "phone_number": "mask",
    "mobile": "mask",
    "mobile_number": "mask",
    "address": "mask",
    "street_address": "mask",
    "home_address": "mask",
    "ssn": "mask",
    "social_security_number": "mask",
}

_EMAIL_MARKERS = (
    "@",
)

_PHONE_DIGITS_MIN = 7
_SSN_DIGITS = 9


def apply(
    df: pd.DataFrame,
    rules: Optional[Mapping[str, Any]] = None,
    salt: str = "",
    seed: Optional[int] = None,
) -> pd.DataFrame:
    """Apply privacy rules to a DataFrame without mutating the input.

    Parameters
    ----------
    df:
        Source DataFrame.
    rules:
        Optional column-level rule mapping.

        Examples:
            {
                "name": "mask",
                "email": "hash",
                "balance": "noise",
            }

        A rule may also be a dictionary:

            {
                "email": {
                    "action": "hash",
                    "length": 16,
                },
                "balance": {
                    "action": "noise",
                    "scale": 5,
                },
            }

        The special action ``none`` explicitly disables transformation.

        When a column is not present in ``rules``, PII columns are
        auto-detected and receive the PRD default action.
    salt:
        Salt used for deterministic SHA-256 hashing.
    seed:
        Seed used by deterministic numeric noise.

    Returns
    -------
    pandas.DataFrame
        A deep copy containing the privacy-transformed values.
    """
    if not isinstance(
        df,
        pd.DataFrame,
    ):
        raise TypeError(
            "df must be a pandas DataFrame"
        )

    if rules is not None and not isinstance(
        rules,
        Mapping,
    ):
        raise TypeError(
            "rules must be a mapping of column names to privacy rules"
        )

    if not isinstance(
        salt,
        str,
    ):
        salt = str(salt)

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

    result = df.copy(
        deep=True
    )

    explicit_rules = (
        dict(rules)
        if rules is not None
        else {}
    )

    auto_rules = detect_pii_columns(
        result
    )

    resolved_rules: dict[str, Any] = {}

    for column in result.columns:
        column_name = str(
            column
        )

        if column_name in explicit_rules:
            resolved_rules[column_name] = (
                explicit_rules[column_name]
            )
        elif column_name in auto_rules:
            resolved_rules[column_name] = (
                auto_rules[column_name]
            )

    for column, rule in resolved_rules.items():
        if column not in result.columns:
            continue

        action, options = normalize_rule(
            rule
        )

        if action == "none":
            continue

        if action == "mask":
            result[column] = _mask_series(
                result[column],
                options,
            )

        elif action == "hash":
            result[column] = _hash_series(
                result[column],
                salt=salt,
                options=options,
            )

        elif action == "noise":
            result[column] = _noise_series(
                result[column],
                seed=seed,
                column_name=str(column),
                options=options,
            )

        else:
            raise ValueError(
                f"Unsupported privacy action: {action}"
            )

    return result


def detect_pii_columns(
    df: pd.DataFrame,
) -> dict[str, str]:
    """Automatically detect common PII columns by name and value pattern.

    Name-based detection is preferred. Pattern checks are used for columns
    with generic names whose values clearly resemble email, phone, or SSN
    data.
    """
    if not isinstance(
        df,
        pd.DataFrame,
    ):
        raise TypeError(
            "df must be a pandas DataFrame"
        )

    detected: dict[str, str] = {}

    for column in df.columns:
        column_name = str(
            column
        )

        normalized_name = _normalize_column_name(
            column_name
        )

        name_rule = _name_based_rule(
            normalized_name
        )

        if name_rule is not None:
            detected[column_name] = name_rule
            continue

        pattern_rule = _pattern_based_rule(
            df[column]
        )

        if pattern_rule is not None:
            detected[column_name] = pattern_rule

    return detected


def normalize_rule(
    rule: Any,
) -> tuple[str, dict[str, Any]]:
    """Normalize string/dict privacy rules into action + options."""
    if isinstance(
        rule,
        str,
    ):
        action = rule.strip().lower()

        if action not in SUPPORTED_ACTIONS:
            raise ValueError(
                f"Unsupported privacy action: {rule}"
            )

        return action, {}

    if isinstance(
        rule,
        Mapping,
    ):
        action = rule.get(
            "action",
            rule.get(
                "type"
            ),
        )

        if action is None:
            raise ValueError(
                "Privacy rule dictionary must contain 'action' or 'type'"
            )

        action = str(
            action
        ).strip().lower()

        if action not in SUPPORTED_ACTIONS:
            raise ValueError(
                f"Unsupported privacy action: {action}"
            )

        options = {
            str(key): value
            for key, value in rule.items()
            if key not in {
                "action",
                "type",
            }
        }

        return action, options

    if rule is None:
        return "none", {}

    raise TypeError(
        "Privacy rule must be a string, mapping, or None"
    )


def _mask_series(
    series: pd.Series,
    options: Mapping[str, Any],
) -> pd.Series:
    """Mask non-null values while preserving nulls."""
    replacement = options.get(
        "replacement",
        "XXXX",
    )

    return series.map(
        lambda value: (
            value
            if _is_null(value)
            else replacement
        )
    )


def _hash_series(
    series: pd.Series,
    salt: str,
    options: Mapping[str, Any],
) -> pd.Series:
    """Apply salted SHA-256 hashing with configurable truncation."""
    length = options.get(
        "length",
        DEFAULT_HASH_LENGTH,
    )

    if (
        not isinstance(
            length,
            int,
        )
        or isinstance(
            length,
            bool,
        )
        or length < 1
        or length > 64
    ):
        raise ValueError(
            "Hash length must be an integer between 1 and 64"
        )

    prefix = options.get(
        "prefix",
        "",
    )

    if prefix is None:
        prefix = ""

    prefix = str(
        prefix
    )

    def hash_value(
        value: Any,
    ) -> Any:
        if _is_null(value):
            return value

        material = (
            salt
            + ":"
            + _stringify(value)
        )

        digest = hashlib.sha256(
            material.encode(
                "utf-8"
            )
        ).hexdigest()

        return prefix + digest[
            :length
        ]

    return series.map(
        hash_value
    )


def _noise_series(
    series: pd.Series,
    seed: Optional[int],
    column_name: str,
    options: Mapping[str, Any],
) -> pd.Series:
    """Apply deterministic hash-derived numeric noise.

    The noise is deterministic for the same DataFrame order, column name,
    seed, and options. A symmetric bounded perturbation is used so this
    utility remains dependency-light and does not require NumPy.
    """
    if not pd.api.types.is_numeric_dtype(
        series
    ):
        raise TypeError(
            f"Noise rule requires a numeric column: '{column_name}'"
        )

    scale = options.get(
        "scale",
        DEFAULT_NOISE_SCALE,
    )

    try:
        scale = float(
            scale
        )
    except (
        TypeError,
        ValueError,
    ) as exc:
        raise TypeError(
            "Noise scale must be numeric"
        ) from exc

    if scale < 0:
        raise ValueError(
            "Noise scale cannot be negative"
        )

    if seed is None:
        seed_material = "0"
    else:
        seed_material = str(
            seed
        )

    values = []

    for index, value in series.items():
        if _is_null(value):
            values.append(
                value
            )
            continue

        material = (
            seed_material
            + ":"
            + column_name
            + ":"
            + str(index)
        )

        digest = hashlib.sha256(
            material.encode(
                "utf-8"
            )
        ).digest()

        # Map the first 8 digest bytes to a deterministic integer.
        integer = int.from_bytes(
            digest[:8],
            byteorder="big",
            signed=False,
        )

        # Convert to a deterministic value in [-1, +1].
        fraction = (
            integer
            / 18446744073709551615
        )

        perturbation = (
            (fraction * 2.0) - 1.0
        ) * scale

        values.append(
            value + perturbation
        )

    return pd.Series(
        values,
        index=series.index,
        name=series.name,
    )


def _name_based_rule(
    normalized_name: str,
) -> Optional[str]:
    """Return an automatic rule from a normalized column name."""
    if normalized_name in _PII_NAME_RULES:
        return _PII_NAME_RULES[
            normalized_name
        ]

    tokens = set(
        normalized_name.split("_")
    )

    if "email" in tokens:
        return "hash"

    if (
        "phone" in tokens
        or "mobile" in tokens
    ):
        return "mask"

    if (
        "ssn" in tokens
        or (
            "social" in tokens
            and "security" in tokens
        )
    ):
        return "mask"

    if (
        "address" in tokens
        or "street" in tokens
        and "addr" in tokens
    ):
        return "mask"

    if (
        "name" in tokens
        or (
            "first" in tokens
            and "last" in tokens
        )
    ):
        return "mask"

    return None


def _pattern_based_rule(
    series: pd.Series,
) -> Optional[str]:
    """Detect PII from representative non-null values."""
    non_null = series[
        series.notna()
    ]

    if non_null.empty:
        return None

    samples = non_null.head(
        25
    )

    email_matches = 0
    phone_matches = 0
    ssn_matches = 0

    for value in samples:
        text = str(
            value
        ).strip()

        if not text:
            continue

        if _looks_like_email(
            text
        ):
            email_matches += 1

        if _looks_like_phone(
            text
        ):
            phone_matches += 1

        if _looks_like_ssn(
            text
        ):
            ssn_matches += 1

    sample_count = len(
        samples
    )

    if (
        email_matches >= 1
        and email_matches / sample_count >= 0.5
    ):
        return "hash"

    if (
        ssn_matches >= 1
        and ssn_matches / sample_count >= 0.5
    ):
        return "mask"

    if (
        phone_matches >= 1
        and phone_matches / sample_count >= 0.5
    ):
        return "mask"

    return None


def _looks_like_email(
    text: str,
) -> bool:
    """Detect a basic email-shaped string without external dependencies."""
    if text.count("@") != 1:
        return False

    local, domain = text.split(
        "@",
        1,
    )

    if not local or not domain:
        return False

    if "." not in domain:
        return False

    if (
        domain.startswith(".")
        or domain.endswith(".")
    ):
        return False

    return True


def _looks_like_phone(
    text: str,
) -> bool:
    """Detect a basic phone-shaped string by digit count."""
    digits = "".join(
        character
        for character in text
        if character.isdigit()
    )

    if len(digits) < _PHONE_DIGITS_MIN:
        return False

    allowed_characters = set(
        "0123456789 +()-."
    )

    return all(
        character in allowed_characters
        for character in text
    )


def _looks_like_ssn(
    text: str,
) -> bool:
    """Detect the common XXX-XX-XXXX SSN format."""
    digits = "".join(
        character
        for character in text
        if character.isdigit()
    )

    if len(digits) != _SSN_DIGITS:
        return False

    if (
        text.count("-") == 2
        and len(text) == 11
    ):
        return (
            text[3] == "-"
            and text[6] == "-"
        )

    return False


def _normalize_column_name(
    name: str,
) -> str:
    """Normalize separators and capitalization for PII detection."""
    text = str(
        name
    ).strip().lower()

    for character in (
        "-",
        " ",
        ".",
        "/",
    ):
        text = text.replace(
            character,
            "_",
        )

    while "__" in text:
        text = text.replace(
            "__",
            "_",
        )

    return text.strip(
        "_"
    )


def _is_null(
    value: Any,
) -> bool:
    """Safely detect null-like scalar values."""
    if value is None:
        return True

    try:
        result = pd.isna(
            value
        )
    except (
        TypeError,
        ValueError,
    ):
        return False

    return (
        isinstance(
            result,
            bool,
        )
        and result
    )


def _stringify(
    value: Any,
) -> str:
    """Convert a scalar to deterministic text for hashing."""
    if isinstance(
        value,
        bytes,
    ):
        return value.decode(
            "utf-8",
            errors="replace",
        )

    return str(
        value
    )


__all__ = [
    "DEFAULT_HASH_LENGTH",
    "DEFAULT_NOISE_SCALE",
    "SUPPORTED_ACTIONS",
    "apply",
    "detect_pii_columns",
    "normalize_rule",
]