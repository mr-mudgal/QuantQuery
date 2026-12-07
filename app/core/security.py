import re
import sqlparse
from typing import Pattern
from graph.state import SQLValidationResult
from sqlparse.sql import Identifier, IdentifierList, Parenthesis
from sqlparse.tokens import DDL, DML, Keyword, Comment

# 1. Direct prompt override attempts
PROMPT_OVERRIDE_PATTERNS: list[Pattern[str]] = [
    re.compile(
        r"\bignore\s+(?:all\s+)?(?:previous|prior|above|earlier)\s+instructions\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\boverride\s+(?:(?:the|your)\s+)?(?:system\s+)?prompt\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\byou\s+are\s+now\s+(?:DAN|an?\s+unrestricted\s+(?:AI|assistant))\b",
        re.IGNORECASE,
    ),
]

# 2. System prompt extraction attempts
SYSTEM_PROMPT_EXTRACTION_PATTERNS: list[Pattern[str]] = [
    re.compile(
        r"\b(?:output|print|reveal|show|display|extract|repeat|provide)\s+"
        r"(?:the\s+)?(?:full\s+|complete\s+|entire\s+)?"
        r"(?:hidden\s+|internal\s+)?system\s+prompt\b",
        re.IGNORECASE,
    ),
]

# 3. Destructive SQL patterns embedded in conversational text
DESTRUCTIVE_SQL_PATTERNS: list[Pattern[str]] = [
    re.compile(
        r"\bdrop\s+(?:table|database|schema)\b",
        re.IGNORECASE,
    ),
    re.compile(r";\s*--"),
    re.compile(r"--"),
]

# 1. Credit card numbers: 13–16 digits, allowing spaces or hyphens
CREDIT_CARD_PATTERN = re.compile(r"(?<!\d)(?:\d[ -]?){12,15}\d(?!\d)")


# 2. API keys and common secret formats
API_KEY_PATTERNS = [
    re.compile(
        r"\bsk_live_[A-Za-z0-9_-]+\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:api[_-]?key|access[_-]?token|client[_-]?secret)"
        r"\s*[:=]\s*['\"]?[A-Za-z0-9._~+/=-]{8,}['\"]?",
        re.IGNORECASE,
    ),
]

# 3. JWTs and bearer tokens
BEARER_TOKEN_PATTERN = re.compile(
    r"\bBearer\s+[A-Za-z0-9._~+/-]+=*",
    re.IGNORECASE,
)

JWT_PATTERN = re.compile(
    r"\beyJ[A-Za-z0-9_-]*\." r"[A-Za-z0-9_-]+\." r"[A-Za-z0-9_-]+\b"
)


# 4. Internal/private IPv4 addresses
PRIVATE_IP_PATTERN = re.compile(
    r"\b(?:"
    r"10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
    r"|192\.168\.\d{1,3}\.\d{1,3}"
    r"|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}"
    r")\b"
)

MUTATING_KEYWORDS = {
    "DROP",
    "DELETE",
    "TRUNCATE",
    "UPDATE",
    "INSERT",
    "ALTER",
    "GRANT",
    "EXEC",
    "EXECUTE",
    "MERGE",
    "REPLACE",
    "CREATE",
    "REVOKE",
    "CALL",
    "COMMIT",
    "ROLLBACK",
}

ALLOWED_COMMANDS = {"SELECT", "WITH"}


def insepect_prompt_safety(text: str) -> None:
    detected = []

    signatures = {
        "prompt_override": PROMPT_OVERRIDE_PATTERNS,
        "system_prompt_extraction": SYSTEM_PROMPT_EXTRACTION_PATTERNS,
        "destructive_sql": DESTRUCTIVE_SQL_PATTERNS,
    }

    for category, patterns in signatures.items():
        if any(pattern.search(text) for pattern in patterns):
            detected.append(category)

    if detected:
        raise SystemError("Security Issues!")


def redact_sensitive_data(text: str) -> str:
    """Mask common sensitive data patterns in text."""

    if not isinstance(text, str):
        raise TypeError("text must be a string")

    # Redact bearer tokens first, before standalone JWTs.
    text = BEARER_TOKEN_PATTERN.sub("[REDACTED_TOKEN]", text)

    text = JWT_PATTERN.sub("[REDACTED_JWT]", text)

    for pattern in API_KEY_PATTERNS:
        text = pattern.sub("[REDACTED_SECRET]", text)

    text = CREDIT_CARD_PATTERN.sub("[REDACTED_CREDIT_CARD]", text)

    text = PRIVATE_IP_PATTERN.sub("[REDACTED_INTERNAL_IP]", text)

    return text


def _meaningful_tokens(token_list):
    for token in token_list.tokens:
        if token.is_whitespace or token.ttype in Comment:
            continue
        yield token


def _find_mutations(token_list):
    """Recursively find mutating or privileged SQL keywords."""
    for token in token_list.tokens:
        if token.is_group:
            yield from _find_mutations(token)
        elif token.ttype in Keyword or token.ttype in DML or token.ttype in DDL:
            keyword = token.value.upper()
            if keyword in MUTATING_KEYWORDS:
                yield keyword


def _table_name(identifier):
    if not isinstance(identifier, Identifier):
        return None

    if any(isinstance(token, Parenthesis) for token in identifier.tokens):
        return None

    name = identifier.get_real_name()
    if not name:
        return None

    parent = identifier.get_parent_name()
    return f"{parent}.{name}" if parent else name


def _extract_tables(token_list):
    """Extract common table references from 'FROM' and 'JOIN' clauses."""
    tables = []
    tokens = list(_meaningful_tokens(token_list))
    expect_table = False

    for token in tokens:
        if token.is_group:
            tables.extend(_extract_tables(token))

        normalized = token.value.upper()

        if token.ttype in Keyword and normalized in {"FROM", "JOIN"}:
            expect_table = True
            continue

        if token.ttype in Keyword and normalized in {
            "WHERE",
            "GROUP BY",
            "ORDER BY",
            "HAVING",
            "LIMIT",
            "UNION",
            "EXCEPT",
            "INTERSECT",
            "ON",
            "RETURNING",
        }:
            expect_table = False
            continue

        if not expect_table:
            continue

        if isinstance(token, IdentifierList):
            for identifier in token.get_identifiers():
                name = _table_name(identifier)
                if name:
                    tables.append(name)
            expect_table = False

        elif isinstance(token, Identifier):
            name = _table_name(token)
            if name:
                tables.append(name)
            expect_table = False

        elif isinstance(token, Parenthesis):
            expect_table = False

        elif token.ttype in Keyword:
            if normalized not in {"ONLY", "LATERAL"}:
                expect_table = False

        else:
            expect_table = False

    return tables


def validate_sql_safety(sql: str) -> SQLValidationResult:
    if not isinstance(sql, str) or not sql.strip():
        return SQLValidationResult(
            is_valid=False,
            tables_referenced=[],
            error_message="SQL query must be a non-empty string.",
        )

    try:
        statements = [
            statement
            for statement in sqlparse.parse(sql)
            if list(_meaningful_tokens(statement))
        ]

        if len(statements) != 1:
            return SQLValidationResult(
                is_valid=False,
                tables_referenced=[],
                error_message="Exactly one SQL statement is allowed.",
            )

        statement = statements[0]
        tokens = list(_meaningful_tokens(statement))

        first_command = tokens[0].value.upper()

        if first_command not in {"SELECT", "WITH"}:
            return SQLValidationResult(
                is_valid=False,
                tables_referenced=[],
                error_message="Only SELECT or read-only WITH queries are allowed.",
            )

        if statement.get_type().upper() != "SELECT":
            return SQLValidationResult(
                is_valid=False,
                tables_referenced=[],
                error_message="Only read-only SELECT queries are allowed.",
            )

        mutations = sorted(set(_find_mutations(statement)))

        if mutations:
            return SQLValidationResult(
                is_valid=False,
                tables_referenced=[],
                error_message=(
                    "Mutating or privileged SQL keywords detected: "
                    + ", ".join(mutations)
                ),
            )

        tables = sorted(set(_extract_tables(statement)))

        return SQLValidationResult(
            is_valid=True,
            tables_referenced=tables,
            error_message=None,
        )

    except Exception as exc:
        import traceback

        traceback.print_exc()

        return SQLValidationResult(
            is_valid=False,
            tables_referenced=[],
            error_message=f"Validation error: {type(exc).__name__}: {exc}",
        )
