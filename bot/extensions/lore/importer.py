from __future__ import annotations

import codecs
import hashlib
import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

import asyncpg

MAX_IMPORT_ROWS = 25_000
IMPORT_LOCK_NAMESPACE = 0x4C4F5245
IMPORT_LOCK_KEY = 1
LORE_IMPORT_COLUMNS = (
    "id",
    "user_id",
    "content",
    "opted_out",
    "message_created_at",
    "guild_id",
    "channel_id",
    "reply_to_message_id",
    "reply_to_user_id",
    "reply_to_content",
    "legacy_metadata",
)
STAGING_COLUMNS = (
    "source_ordinal",
    "synthetic_id",
    *LORE_IMPORT_COLUMNS[:-1],
    "legacy_metadata",
)
STAGING_COLUMN_SQL = """
    source_ordinal BIGINT NOT NULL,
    synthetic_id BOOLEAN NOT NULL,
    id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    content TEXT NOT NULL,
    opted_out BOOLEAN NOT NULL,
    message_created_at TIMESTAMPTZ,
    guild_id BIGINT,
    channel_id BIGINT,
    reply_to_message_id BIGINT,
    reply_to_user_id BIGINT,
    reply_to_content TEXT,
    legacy_metadata TEXT NOT NULL
"""

_DEFAULT = object()
_INT64_MIN = -(2**63)
_INT64_MAX = 2**63 - 1
_NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
_INTEGER = re.compile(r"[+-]?\d+")
_IDENTIFIER_START = re.compile(r"[^\W\d]", re.UNICODE)
_IDENTIFIER_CONTINUE = re.compile(r"[\w$]", re.UNICODE)

FIELD_ALIASES: dict[str, frozenset[str]] = {
    "id": frozenset({"id", "message_id", "message_snowflake"}),
    "user_id": frozenset({"user_id", "author_id", "user", "author"}),
    "content": frozenset({"content", "message_content", "message", "text", "lore"}),
    "opted_out": frozenset({"opted_out"}),
    "message_created_at": frozenset(
        {
            "message_created_at",
            "message_timestamp",
            "sent_at",
            "timestamp",
            "created_at",
            "created",
        }
    ),
    "guild_id": frozenset({"guild_id", "server_id"}),
    "channel_id": frozenset({"channel_id"}),
    "reply_to_message_id": frozenset(
        {"reply_to_message_id", "reply_message_id", "reply_to_id", "reply_id"}
    ),
    "reply_to_user_id": frozenset({"reply_to_user_id", "reply_author_id"}),
    "reply_to_content": frozenset(
        {"reply_to_content", "reply_content", "reply_text", "context_content"}
    ),
    "legacy_metadata": frozenset({"legacy_metadata"}),
}
_KNOWN_SOURCE_COLUMNS = frozenset().union(*FIELD_ALIASES.values())
_DEFAULTABLE_FIELDS = (
    "id",
    "opted_out",
    "message_created_at",
    "guild_id",
    "channel_id",
    "reply_to_message_id",
    "reply_to_user_id",
    "reply_to_content",
    "legacy_metadata",
)
_SIGNED_SQL_TYPE_WORDS = {
    "date",
    "interval",
    "time",
    "timestamp",
    "timestamptz",
}


class LoreBackupError(ValueError):
    """The uploaded backup is not in the supported, data-only SQL format."""


class LoreImportSchemaError(RuntimeError):
    """The active Lore table does not match the importer requirements."""


class LoreImportConflictError(RuntimeError):
    """A synthetic legacy identifier conflicts with unrelated Lore data."""


class LoreImportInProgressError(RuntimeError):
    """Another process is already importing a Lore backup."""


@dataclass(frozen=True, slots=True)
class _Token:
    kind: str
    value: object
    line: int
    quoted: bool = False


@dataclass(frozen=True, slots=True)
class _RawRecord:
    values: dict[str, object]
    line: int


@dataclass(frozen=True, slots=True)
class _NormalizedRecord:
    values: tuple[object, ...]
    requires_defaults: bool


@dataclass(frozen=True, slots=True)
class LoreImportPlan:
    records_detected: int
    records: tuple[tuple[object, ...], ...]
    record_default_flags: tuple[bool, ...]
    records_requiring_defaults: int
    failed_records: int


@dataclass(frozen=True, slots=True)
class LoreImportSummary:
    records_detected: int
    imported: int
    skipped_duplicates: int
    records_requiring_defaults: int
    server_encoding: str
    untranslatable_records: int
    failed_records: int


def _read_quoted_string(
    source: str,
    quote_index: int,
    line: int,
    *,
    escape_sequences: bool,
) -> tuple[str, int, int]:
    index = quote_index + 1
    value: list[str] = []
    while index < len(source):
        character = source[index]
        if character == "'":
            if index + 1 < len(source) and source[index + 1] == "'":
                value.append("'")
                index += 2
                continue
            return "".join(value), index + 1, line
        if escape_sequences and character == "\\":
            if index + 1 >= len(source):
                raise LoreBackupError(f"Unterminated string near line {line}.")
            escaped = source[index + 1]
            simple_escapes = {
                "\\": "\\",
                "'": "'",
                "b": "\b",
                "f": "\f",
                "n": "\n",
                "r": "\r",
                "t": "\t",
                "v": "\v",
            }
            if escaped in simple_escapes:
                value.append(simple_escapes[escaped])
                index += 2
                continue
            if escaped in {"x", "u", "U"}:
                width = {"x": 2, "u": 4, "U": 8}[escaped]
                digits = source[index + 2 : index + 2 + width]
                if (
                    len(digits) != width
                    or re.fullmatch(r"[0-9a-fA-F]+", digits) is None
                ):
                    raise LoreBackupError(f"Invalid string escape near line {line}.")
                try:
                    value.append(chr(int(digits, 16)))
                except ValueError as error:
                    raise LoreBackupError(
                        f"Invalid string escape near line {line}."
                    ) from error
                index += 2 + width
                continue
            if escaped in "01234567":
                end = index + 2
                while end < min(index + 4, len(source)) and source[end] in "01234567":
                    end += 1
                value.append(chr(int(source[index + 1 : end], 8)))
                index = end
                continue
            value.append(escaped)
            index += 2
            continue
        value.append(character)
        if character == "\n":
            line += 1
        index += 1
    raise LoreBackupError(f"Unterminated string near line {line}.")


def _read_quoted_identifier(
    source: str,
    quote_index: int,
    line: int,
) -> tuple[str, int, int]:
    index = quote_index + 1
    value: list[str] = []
    while index < len(source):
        character = source[index]
        if character == '"':
            if index + 1 < len(source) and source[index + 1] == '"':
                value.append('"')
                index += 2
                continue
            return "".join(value), index + 1, line
        value.append(character)
        if character == "\n":
            line += 1
        index += 1
    raise LoreBackupError(f"Unterminated identifier near line {line}.")


def _tokenize_sql(source: str) -> list[list[_Token]]:
    statements: list[list[_Token]] = []
    current: list[_Token] = []
    index = 0
    line = 1

    while index < len(source):
        character = source[index]
        if character.isspace():
            if character == "\n":
                line += 1
            index += 1
            continue
        if source.startswith("--", index):
            newline = source.find("\n", index + 2)
            if newline == -1:
                break
            index = newline
            continue
        if source.startswith("/*", index):
            comment_line = line
            depth = 1
            index += 2
            while index < len(source) and depth:
                if source.startswith("/*", index):
                    depth += 1
                    index += 2
                elif source.startswith("*/", index):
                    depth -= 1
                    index += 2
                else:
                    if source[index] == "\n":
                        line += 1
                    index += 1
            if depth:
                raise LoreBackupError(f"Unterminated comment near line {comment_line}.")
            continue
        if character == ";":
            if current:
                statements.append(current)
                current = []
            index += 1
            continue
        if character == "'":
            value, index, line = _read_quoted_string(
                source,
                index,
                line,
                escape_sequences=False,
            )
            current.append(_Token("string", value, line))
            continue
        if (
            character in "eE"
            and index + 1 < len(source)
            and source[index + 1] == "'"
            and (index == 0 or not _IDENTIFIER_CONTINUE.fullmatch(source[index - 1]))
        ):
            string_line = line
            value, index, line = _read_quoted_string(
                source,
                index + 1,
                line,
                escape_sequences=True,
            )
            current.append(_Token("string", value, string_line))
            continue
        if character == '"':
            identifier_line = line
            value, index, line = _read_quoted_identifier(source, index, line)
            current.append(_Token("identifier", value, identifier_line, quoted=True))
            continue
        if (
            character.isdigit()
            or (
                character in "+-"
                and index + 1 < len(source)
                and (source[index + 1].isdigit() or source[index + 1] == ".")
            )
            or (
                character == "."
                and index + 1 < len(source)
                and source[index + 1].isdigit()
            )
        ):
            match = _NUMBER.match(source, index)
            if match is None:
                raise LoreBackupError(f"Invalid number near line {line}.")
            text = match.group()
            number: int | Decimal
            if any(part in text for part in ".eE"):
                number = Decimal(text)
            else:
                number = int(text)
            current.append(_Token("number", number, line))
            index = match.end()
            continue
        if _IDENTIFIER_START.fullmatch(character):
            start = index
            index += 1
            while index < len(source) and _IDENTIFIER_CONTINUE.fullmatch(source[index]):
                index += 1
            current.append(_Token("word", source[start:index], line))
            continue
        if source.startswith("::", index):
            current.append(_Token("symbol", "::", line))
            index += 2
            continue
        current.append(_Token("symbol", character, line))
        index += 1

    if current:
        statements.append(current)
    return statements


class _StatementParser:
    def __init__(self, tokens: list[_Token]) -> None:
        self.tokens = tokens
        self.index = 0

    def _peek(self) -> _Token | None:
        if self.index >= len(self.tokens):
            return None
        return self.tokens[self.index]

    def _take(self) -> _Token:
        token = self._peek()
        if token is None:
            line = self.tokens[-1].line if self.tokens else 1
            raise LoreBackupError(f"Incomplete statement near line {line}.")
        self.index += 1
        return token

    def _accept(self, kind: str, value: str | None = None) -> _Token | None:
        token = self._peek()
        if token is None or token.kind != kind:
            return None
        if value is not None and str(token.value).casefold() != value.casefold():
            return None
        self.index += 1
        return token

    def _expect(self, kind: str, value: str | None = None) -> _Token:
        token = self._accept(kind, value)
        if token is None:
            current = self._peek()
            line = current.line if current is not None else self.tokens[-1].line
            raise LoreBackupError(f"Unsupported SQL syntax near line {line}.")
        return token

    def _identifier(self) -> tuple[str, bool]:
        token = self._take()
        if token.kind not in {"word", "identifier"}:
            raise LoreBackupError(f"Expected an identifier near line {token.line}.")
        value = str(token.value)
        return (value if token.quoted else value.casefold()), token.quoted

    def _skip_cast(self) -> None:
        self._expect("symbol", "::")
        type_name, _ = self._identifier()
        if self._accept("symbol", ".") is not None:
            type_name, _ = self._identifier()
        if type_name in {"timestamp", "time"} and self._peek() is not None:
            timezone_modifier = self._accept("word", "with") or self._accept(
                "word",
                "without",
            )
            if timezone_modifier is not None:
                self._expect("word", "time")
                self._expect("word", "zone")
        if self._accept("symbol", "(") is not None:
            self._expect("number")
            if self._accept("symbol", ",") is not None:
                self._expect("number")
            self._expect("symbol", ")")
        while self._accept("symbol", "[") is not None:
            self._expect("symbol", "]")

    def _literal(self) -> object:
        token = self._take()
        if token.kind == "string" or token.kind == "number":
            value = token.value
        elif token.kind == "word":
            word = str(token.value).casefold()
            if word == "null":
                value = None
            elif word in {"true", "false"}:
                value = word == "true"
            elif word == "default":
                value = _DEFAULT
            elif word in _SIGNED_SQL_TYPE_WORDS:
                timezone_modifier = None
                if word in {"timestamp", "time"}:
                    timezone_modifier = self._accept(
                        "word",
                        "with",
                    ) or self._accept("word", "without")
                if timezone_modifier is not None:
                    self._expect("word", "time")
                    self._expect("word", "zone")
                typed_value = self._expect("string")
                value = typed_value.value
            else:
                raise LoreBackupError(f"Unsupported SQL value near line {token.line}.")
        else:
            raise LoreBackupError(f"Unsupported SQL value near line {token.line}.")

        while self._peek() is not None and self._peek().value == "::":
            self._skip_cast()
        return value

    def parse_insert(self) -> list[_RawRecord]:
        start = self._take()
        if start.kind != "word" or str(start.value).casefold() != "insert":
            raise LoreBackupError(f"Unsupported SQL statement near line {start.line}.")
        self._expect("word", "into")
        first_name, first_quoted = self._identifier()
        if self._accept("symbol", ".") is not None:
            table_name, table_quoted = self._identifier()
            if first_name.casefold() != "public":
                raise LoreBackupError(
                    f"Only the lore table can be imported (line {start.line})."
                )
        else:
            table_name, table_quoted = first_name, first_quoted
        if table_name.casefold() != "lore" or (table_quoted and table_name != "lore"):
            raise LoreBackupError(
                f"Only the lore table can be imported (line {start.line})."
            )

        self._expect("symbol", "(")
        columns: list[str] = []
        while True:
            column, _ = self._identifier()
            columns.append(column)
            if self._accept("symbol", ")") is not None:
                break
            self._expect("symbol", ",")
        if not columns or len({column.casefold() for column in columns}) != len(
            columns
        ):
            raise LoreBackupError(f"Invalid column list near line {start.line}.")
        self._expect("word", "values")

        rows: list[_RawRecord] = []
        while True:
            opening = self._expect("symbol", "(")
            values = [self._literal()]
            while self._accept("symbol", ",") is not None:
                values.append(self._literal())
            self._expect("symbol", ")")
            if len(values) != len(columns):
                raise LoreBackupError(
                    f"Column/value count mismatch near line {opening.line}."
                )
            rows.append(
                _RawRecord(dict(zip(columns, values, strict=True)), opening.line)
            )
            if len(rows) > MAX_IMPORT_ROWS:
                raise LoreBackupError(
                    f"Backups may contain at most {MAX_IMPORT_ROWS:,} rows."
                )
            if self._accept("symbol", ",") is None:
                break

        if self._peek() is not None:
            raise LoreBackupError(
                f"Unsupported SQL syntax near line {self._peek().line}."
            )
        return rows

    def parse_transaction_control(self, expected: str) -> None:
        token = self._take()
        if token.kind != "word" or str(token.value).casefold() != expected:
            raise LoreBackupError(f"Unsupported SQL statement near line {token.line}.")
        if self._accept("word", "transaction") is None:
            self._accept("word", "work")
        if self._peek() is not None:
            raise LoreBackupError(
                f"Unsupported transaction statement near line {token.line}."
            )


def parse_lore_backup(source: str) -> list[_RawRecord]:
    if "\x00" in source:
        raise LoreBackupError("The SQL file contains invalid null bytes.")
    records: list[_RawRecord] = []
    transaction_started = False
    transaction_ended = False

    for tokens in _tokenize_sql(source):
        parser = _StatementParser(tokens)
        first = tokens[0]
        keyword = str(first.value).casefold() if first.kind == "word" else ""
        if keyword == "begin" or keyword == "start":
            if transaction_started or transaction_ended:
                raise LoreBackupError(
                    f"Unexpected transaction start near line {first.line}."
                )
            if keyword == "start":
                parser._take()
                parser._expect("word", "transaction")
                if parser._peek() is not None:
                    raise LoreBackupError(
                        f"Unsupported transaction statement near line {first.line}."
                    )
            else:
                parser.parse_transaction_control("begin")
            transaction_started = True
            continue
        if keyword in {"commit", "end"}:
            if not transaction_started or transaction_ended:
                raise LoreBackupError(
                    f"Unexpected transaction end near line {first.line}."
                )
            parser.parse_transaction_control(keyword)
            transaction_ended = True
            continue
        if transaction_ended:
            raise LoreBackupError(
                f"Data appears after the transaction end near line {first.line}."
            )
        if keyword != "insert":
            raise LoreBackupError(
                f"Only lore INSERT statements are accepted (line {first.line})."
            )
        records.extend(parser.parse_insert())
        if len(records) > MAX_IMPORT_ROWS:
            raise LoreBackupError(
                f"Backups may contain at most {MAX_IMPORT_ROWS:,} rows."
            )

    if transaction_started and not transaction_ended:
        raise LoreBackupError("The SQL backup has an unterminated transaction.")
    return records


def _json_value(value: object) -> object:
    if value is _DEFAULT:
        return "DEFAULT"
    if isinstance(value, Decimal):
        if value.is_finite():
            return str(value)
        return str(value)
    return value


def _canonical_record(values: dict[str, object]) -> str:
    normalized = {
        key: _json_value(value)
        for key, value in sorted(values.items(), key=lambda item: item[0].casefold())
    }
    return json.dumps(
        normalized,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _validate_json_text(value: object) -> None:
    if isinstance(value, str):
        if any(
            character == "\x00" or 0xD800 <= ord(character) <= 0xDFFF
            for character in value
        ):
            raise ValueError("Text cannot be represented safely in PostgreSQL.")
    elif isinstance(value, dict):
        for key, item in value.items():
            _validate_json_text(key)
            _validate_json_text(item)
    elif isinstance(value, list):
        for item in value:
            _validate_json_text(item)


def _postgres_encoding_codec(server_encoding: str) -> str | None:
    normalized = server_encoding.upper().replace("_", "").replace("-", "")
    if normalized == "SQLASCII":
        return None

    latin_codec_numbers = {
        1: 1,
        2: 2,
        3: 3,
        4: 4,
        5: 9,
        6: 10,
        7: 13,
        8: 14,
        9: 15,
        10: 16,
    }
    latin_match = re.fullmatch(r"LATIN(\d+)", normalized)
    if latin_match is not None:
        codec_number = latin_codec_numbers.get(int(latin_match.group(1)))
        if codec_number is not None:
            return f"iso8859-{codec_number}"

    windows_match = re.fullmatch(r"WIN(866|874|125[0-8])", normalized)
    if windows_match is not None:
        return f"cp{windows_match.group(1)}"

    codecs_by_encoding = {
        "UTF8": "utf-8",
        "BIG5": "big5",
        "EUCCN": "gb2312",
        "EUCJP": "euc_jp",
        "EUCKR": "euc_kr",
        "EUCTW": "euc_tw",
        "GB18030": "gb18030",
        "GBK": "gbk",
        "JOHAB": "johab",
        "KOI8R": "koi8-r",
        "KOI8U": "koi8-u",
        "SJIS": "shift_jis",
        "UHC": "cp949",
    }
    codec = codecs_by_encoding.get(normalized)
    if codec is None:
        raise LoreImportSchemaError(
            "The Lore database server encoding cannot be validated safely."
        )
    try:
        codecs.lookup(codec)
    except LookupError as error:
        raise LoreImportSchemaError(
            "The Lore database server encoding cannot be validated safely."
        ) from error
    return codec


def _record_is_encodable(record: tuple[object, ...], codec: str | None) -> bool:
    if codec is None:
        return True
    for index in (4, 11, 12):
        value = record[index]
        if isinstance(value, str):
            try:
                value.encode(codec)
            except UnicodeEncodeError:
                return False
    return True


def make_text_representable(text: str, server_encoding: str) -> str:
    codec = _postgres_encoding_codec(server_encoding)
    if codec is None:
        return text
    return text.encode(codec, errors="replace").decode(codec)


def _filter_records_for_encoding(
    plan: LoreImportPlan,
    server_encoding: str,
) -> tuple[tuple[tuple[object, ...], ...], int, int]:
    codec = _postgres_encoding_codec(server_encoding)
    records: list[tuple[object, ...]] = []
    records_requiring_defaults = 0
    failed_records = 0
    for record, requires_defaults in zip(
        plan.records,
        plan.record_default_flags,
        strict=True,
    ):
        if not _record_is_encodable(record, codec):
            failed_records += 1
            continue
        records.append(record)
        records_requiring_defaults += int(requires_defaults)
    return tuple(records), records_requiring_defaults, failed_records


def _source_value(values: dict[str, object], field: str) -> object:
    aliases = FIELD_ALIASES[field]
    matches = [
        value
        for name, value in values.items()
        if name.casefold() in aliases and value is not _DEFAULT
    ]
    if not matches:
        return _DEFAULT
    first = matches[0]
    if any(value != first for value in matches[1:]):
        raise ValueError(f"Conflicting source fields for {field}.")
    return first


def _integer(value: object, *, positive: bool = False) -> int:
    if isinstance(value, bool):
        raise TypeError("Boolean is not an identifier.")
    if isinstance(value, int):
        result = value
    elif (
        isinstance(value, Decimal)
        and value.is_finite()
        and value == value.to_integral_value()
    ):
        result = int(value)
    elif isinstance(value, str) and _INTEGER.fullmatch(value.strip()) is not None:
        result = int(value.strip())
    else:
        raise ValueError("Value is not an integer.")
    if not _INT64_MIN <= result <= _INT64_MAX or (positive and result <= 0):
        raise ValueError("Integer is outside the supported range.")
    return result


def _boolean(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and not isinstance(value, bool) and value in {0, 1}:
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().casefold()
        if normalized in {"true", "t", "1"}:
            return True
        if normalized in {"false", "f", "0"}:
            return False
    raise ValueError("Value is not a boolean.")


def _timestamp(value: object) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise TypeError("Boolean is not a timestamp.")
    if isinstance(value, (int, Decimal)):
        epoch_seconds = float(value)
        if not math.isfinite(epoch_seconds):
            raise ValueError("Timestamp is not finite.")
        if abs(epoch_seconds) >= 100_000_000_000:
            epoch_seconds /= 1000
        return datetime.fromtimestamp(epoch_seconds, tz=UTC)
    if not isinstance(value, str):
        raise TypeError("Value is not a timestamp.")
    normalized = value.strip()
    if normalized.endswith(("Z", "z")):
        normalized = f"{normalized[:-1]}+00:00"
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _legacy_metadata(values: dict[str, object]) -> str:
    extras = {
        name: _json_value(value)
        for name, value in values.items()
        if name.casefold() not in _KNOWN_SOURCE_COLUMNS and value is not _DEFAULT
    }
    metadata = _source_value(values, "legacy_metadata")
    if metadata is not _DEFAULT and metadata is not None:
        if isinstance(metadata, str):
            try:
                metadata = json.loads(metadata)
            except json.JSONDecodeError:
                pass
        _validate_json_text(metadata)
        extras["_legacy_metadata"] = _json_value(metadata)
    _validate_json_text(extras)
    return json.dumps(
        extras, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )


def _normalize_record(
    record: _RawRecord,
    *,
    ordinal: int,
    missing_id_occurrences: Counter[str],
    synthetic_id_fingerprints: dict[int, str],
) -> _NormalizedRecord:
    source_values = record.values
    fingerprint = _canonical_record(source_values)
    id_value = _source_value(source_values, "id")
    synthetic_id = id_value is _DEFAULT or id_value is None
    if synthetic_id:
        occurrence = missing_id_occurrences[fingerprint]
        missing_id_occurrences[fingerprint] += 1
        digest = hashlib.sha256(f"{fingerprint}\x00{occurrence}".encode()).digest()
        synthetic_value = int.from_bytes(digest[:8], "big") & _INT64_MAX
        lore_id = -max(1, synthetic_value)
        previous_fingerprint = synthetic_id_fingerprints.get(lore_id)
        if previous_fingerprint is not None and previous_fingerprint != fingerprint:
            raise ValueError("A stable identifier collision occurred.")
        synthetic_id_fingerprints[lore_id] = fingerprint
    else:
        lore_id = _integer(id_value)

    user_id = _integer(_source_value(source_values, "user_id"), positive=True)
    content = _source_value(source_values, "content")
    if not isinstance(content, str):
        raise TypeError("Lore content is missing or is not text.")
    _validate_json_text(content)

    opted_out_value = _source_value(source_values, "opted_out")
    defaulted_fields = [
        field
        for field in _DEFAULTABLE_FIELDS
        if _source_value(source_values, field) is _DEFAULT
    ]
    if opted_out_value is _DEFAULT or opted_out_value is None:
        opted_out = False
        if "opted_out" not in defaulted_fields:
            defaulted_fields.append("opted_out")
    else:
        opted_out = _boolean(opted_out_value)

    timestamp_value = _source_value(source_values, "message_created_at")
    message_created_at = (
        None if timestamp_value is _DEFAULT else _timestamp(timestamp_value)
    )
    nullable_ids: list[int | None] = []
    for field in (
        "guild_id",
        "channel_id",
        "reply_to_message_id",
        "reply_to_user_id",
    ):
        value = _source_value(source_values, field)
        nullable_ids.append(
            None
            if value is _DEFAULT or value is None
            else _integer(value, positive=True)
        )

    reply_content = _source_value(source_values, "reply_to_content")
    if reply_content is _DEFAULT or reply_content is None:
        reply_content = None
    elif not isinstance(reply_content, str):
        raise ValueError("Reply context is not text.")
    else:
        _validate_json_text(reply_content)

    metadata = _legacy_metadata(source_values)
    if (
        metadata == "{}"
        and _source_value(source_values, "legacy_metadata") is _DEFAULT
        and "legacy_metadata" not in defaulted_fields
    ):
        defaulted_fields.append("legacy_metadata")

    if synthetic_id and "id" not in defaulted_fields:
        defaulted_fields.append("id")

    values: tuple[object, ...] = (
        ordinal,
        synthetic_id,
        lore_id,
        user_id,
        content,
        opted_out,
        message_created_at,
        *nullable_ids,
        reply_content,
        metadata,
    )
    return _NormalizedRecord(
        values=values,
        requires_defaults=bool(defaulted_fields),
    )


def build_lore_import_plan(source: str) -> LoreImportPlan:
    raw_records = parse_lore_backup(source)
    normalized_records: list[_NormalizedRecord] = []
    missing_id_occurrences: Counter[str] = Counter()
    synthetic_id_fingerprints: dict[int, str] = {}
    failed_records = 0
    defaults_count = 0
    for ordinal, record in enumerate(raw_records, start=1):
        try:
            normalized = _normalize_record(
                record,
                ordinal=ordinal,
                missing_id_occurrences=missing_id_occurrences,
                synthetic_id_fingerprints=synthetic_id_fingerprints,
            )
        except (ValueError, TypeError, OverflowError, OSError):
            failed_records += 1
            continue
        normalized_records.append(normalized)
        defaults_count += int(normalized.requires_defaults)

    return LoreImportPlan(
        records_detected=len(raw_records),
        records=tuple(record.values for record in normalized_records),
        record_default_flags=tuple(
            record.requires_defaults for record in normalized_records
        ),
        records_requiring_defaults=defaults_count,
        failed_records=failed_records,
    )


def _check_target_schema(columns: list[asyncpg.Record]) -> set[str]:
    column_map = {str(column["column_name"]): column for column in columns}
    missing = set(LORE_IMPORT_COLUMNS).difference(column_map)
    if missing:
        raise LoreImportSchemaError(
            "The Lore database schema is not up to date. Apply schema.sql before importing."
        )
    expected_types = {
        "id": {"int8"},
        "user_id": {"int8"},
        "content": {"text", "varchar"},
        "opted_out": {"bool"},
        "message_created_at": {"timestamptz"},
        "guild_id": {"int8"},
        "channel_id": {"int8"},
        "reply_to_message_id": {"int8"},
        "reply_to_user_id": {"int8"},
        "reply_to_content": {"text", "varchar"},
        "legacy_metadata": {"jsonb"},
    }
    for name, allowed_types in expected_types.items():
        if column_map[name]["udt_name"] not in allowed_types:
            raise LoreImportSchemaError(
                "The Lore database schema has an unsupported column type."
            )
    if column_map["message_created_at"]["is_nullable"] != "YES":
        raise LoreImportSchemaError(
            "The Lore database must allow NULL message timestamps for legacy entries."
        )
    import_columns = set(LORE_IMPORT_COLUMNS)
    for name, column in column_map.items():
        if name in import_columns:
            continue
        if (
            column["is_nullable"] == "NO"
            and column["column_default"] is None
            and column["is_generated"] == "NEVER"
            and column["is_identity"] == "NO"
        ):
            raise LoreImportSchemaError(
                "The Lore database has a required column that this importer does not support."
            )
    return set(column_map)


async def import_lore_backup(
    pool: asyncpg.Pool,
    source: str,
) -> LoreImportSummary:
    plan = build_lore_import_plan(source)
    async with pool.acquire() as connection, connection.transaction():
        lock_acquired = await connection.fetchval(
            "SELECT pg_try_advisory_xact_lock($1, $2)",
            IMPORT_LOCK_NAMESPACE,
            IMPORT_LOCK_KEY,
        )
        if not lock_acquired:
            raise LoreImportInProgressError(
                "Another Lore import is already in progress. Try again when it finishes."
            )
        schema_columns = await connection.fetch(
            """
            SELECT
                column_name,
                udt_name,
                is_nullable,
                column_default,
                is_generated,
                is_identity
            FROM information_schema.columns
            WHERE table_schema = current_schema()
                AND table_name = 'lore'
            """
        )
        target_columns = _check_target_schema(schema_columns)
        imported = 0
        server_encoding = await connection.fetchval("SHOW server_encoding")
        if not isinstance(server_encoding, str):
            raise LoreImportSchemaError(
                "The Lore database server encoding could not be determined."
            )
        records, defaults_count, untranslatable_records = (
            _filter_records_for_encoding(plan, server_encoding)
        )
        if records:
            await connection.execute(
                f"CREATE TEMP TABLE lore_import_stage ({STAGING_COLUMN_SQL}) "
                "ON COMMIT DROP"
            )
            await connection.copy_records_to_table(
                "lore_import_stage",
                records=records,
                columns=STAGING_COLUMNS,
            )
            synthetic_id_conflict = await connection.fetchval(
                """
                SELECT stage.id
                FROM lore_import_stage AS stage
                JOIN lore AS existing ON existing.id = stage.id
                WHERE stage.synthetic_id IS TRUE
                    AND (
                        existing.user_id IS DISTINCT FROM stage.user_id
                        OR existing.content IS DISTINCT FROM stage.content
                        OR existing.opted_out IS DISTINCT FROM stage.opted_out
                        OR existing.message_created_at
                            IS DISTINCT FROM stage.message_created_at
                        OR existing.guild_id IS DISTINCT FROM stage.guild_id
                        OR existing.channel_id IS DISTINCT FROM stage.channel_id
                        OR existing.reply_to_message_id
                            IS DISTINCT FROM stage.reply_to_message_id
                        OR existing.reply_to_user_id
                            IS DISTINCT FROM stage.reply_to_user_id
                        OR existing.reply_to_content
                            IS DISTINCT FROM stage.reply_to_content
                        OR existing.legacy_metadata
                            IS DISTINCT FROM stage.legacy_metadata::jsonb
                    )
                LIMIT 1
                """
            )
            if synthetic_id_conflict is not None:
                raise LoreImportConflictError(
                    "A generated legacy identifier conflicts with existing Lore data."
                )
            columns = [name for name in LORE_IMPORT_COLUMNS if name in target_columns]
            target_sql = ", ".join(f'"{name}"' for name in columns)
            select_sql = ", ".join(
                '"legacy_metadata"::jsonb' if name == "legacy_metadata" else f'"{name}"'
                for name in columns
            )
            inserted_rows = await connection.fetch(
                f"""
                INSERT INTO lore ({target_sql})
                SELECT {select_sql}
                FROM lore_import_stage
                WHERE TRUE
                ORDER BY source_ordinal
                ON CONFLICT (id) DO NOTHING
                RETURNING id
                """
            )
            imported = len(inserted_rows)
            await connection.execute(
                """
                INSERT INTO lore_opt_out (user_id)
                SELECT DISTINCT stage.user_id
                FROM lore_import_stage AS stage
                WHERE stage.opted_out IS TRUE
                    AND NOT EXISTS (
                        SELECT 1
                        FROM lore_opt_in AS opted_in
                        WHERE opted_in.user_id = stage.user_id
                    )
                ON CONFLICT (user_id) DO NOTHING
                """
            )
            await connection.execute(
                """
                    INSERT INTO lore_opt_in (user_id)
                    SELECT DISTINCT stage.user_id
                    FROM lore_import_stage AS stage
                    WHERE stage.opted_out IS FALSE
                        AND NOT EXISTS (
                            SELECT 1
                            FROM lore_opt_out AS opted_out
                            WHERE opted_out.user_id = stage.user_id
                        )
                    ON CONFLICT (user_id) DO NOTHING
                    """
            )

    return LoreImportSummary(
        records_detected=plan.records_detected,
        imported=imported,
        skipped_duplicates=len(records) - imported,
        records_requiring_defaults=defaults_count,
        server_encoding=server_encoding,
        untranslatable_records=untranslatable_records,
        failed_records=plan.failed_records + untranslatable_records,
    )
