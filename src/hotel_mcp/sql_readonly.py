"""Validation helpers for SQL exposed to read-only query tools."""

from __future__ import annotations

import re


def validate_select_sql(sql: str) -> str:
    """Return one SELECT statement with comments removed, or raise ValueError."""
    if not isinstance(sql, str) or not sql.strip():
        raise ValueError("SQL wajib berisi satu perintah SELECT.")

    cleaned: list[str] = []
    quote: str | None = None
    bracket_identifier = False
    separator_index: int | None = None
    i = 0

    while i < len(sql):
        char = sql[i]
        next_char = sql[i + 1] if i + 1 < len(sql) else ""

        if quote:
            cleaned.append(char)
            if char == quote:
                if next_char == quote:
                    cleaned.append(next_char)
                    i += 1
                else:
                    quote = None
        elif bracket_identifier:
            cleaned.append(char)
            if char == "]":
                bracket_identifier = False
        elif char in {"'", '"', "`"}:
            quote = char
            cleaned.append(char)
        elif char == "[":
            bracket_identifier = True
            cleaned.append(char)
        elif char == "-" and next_char == "-":
            cleaned.append(" ")
            i += 2
            while i < len(sql) and sql[i] not in "\r\n":
                i += 1
            continue
        elif char == "/" and next_char == "*":
            end = sql.find("*/", i + 2)
            if end < 0:
                raise ValueError("Komentar SQL tidak lengkap.")
            cleaned.append(" ")
            i = end + 1
        elif char == ";":
            if separator_index is not None:
                raise ValueError("Hanya satu perintah SQL yang diizinkan per panggilan.")
            separator_index = len(cleaned)
            cleaned.append(char)
        else:
            cleaned.append(char)
        i += 1

    if quote or bracket_identifier:
        raise ValueError("String atau identifier SQL tidak lengkap.")

    statement = "".join(cleaned).strip()
    if separator_index is not None:
        statement = "".join(cleaned[:separator_index]).strip()
        trailing = "".join(cleaned[separator_index + 1 :]).strip()
        if trailing:
            raise ValueError("Hanya satu perintah SQL yang diizinkan per panggilan.")

    if not re.match(r"^SELECT\b", statement, re.IGNORECASE):
        raise ValueError("Hanya perintah SELECT yang diizinkan.")

    return statement
