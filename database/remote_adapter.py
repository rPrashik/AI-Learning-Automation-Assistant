"""Small DB-API compatibility layer for the libsql-py remote driver."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from typing import Any


def _name_character(character: str) -> bool:
    return character == "_" or character.isalnum()


def bind_parameters(sql: str, parameters: Any) -> tuple[str, Any]:
    """Translate named mapping binds while ignoring SQL strings and comments."""
    if not isinstance(parameters, Mapping):
        return sql, () if parameters is None else parameters

    output: list[str] = []
    values: list[Any] = []
    index = 0
    length = len(sql)
    quote: str | None = None

    while index < length:
        character = sql[index]

        if quote is not None:
            output.append(character)
            if character == quote:
                if index + 1 < length and sql[index + 1] == quote:
                    output.append(sql[index + 1])
                    index += 2
                    continue
                quote = None
            elif quote == "]" and character == "]":
                quote = None
            index += 1
            continue

        if character in ("'", '"', "`", "["):
            quote = "]" if character == "[" else character
            output.append(character)
            index += 1
            continue

        if sql.startswith("--", index):
            end = sql.find("\n", index + 2)
            if end < 0:
                output.append(sql[index:])
                break
            output.append(sql[index:end + 1])
            index = end + 1
            continue

        if sql.startswith("/*", index):
            end = sql.find("*/", index + 2)
            if end < 0:
                output.append(sql[index:])
                break
            output.append(sql[index:end + 2])
            index = end + 2
            continue

        if character == "?":
            raise sqlite3.ProgrammingError(
                "Cannot mix named mapping parameters with positional placeholders."
            )

        if (character in (":", "@", "$") and index + 1 < length
                and _name_character(sql[index + 1])
                and not (character == ":" and index > 0 and sql[index - 1] == ":")):
            end = index + 2
            while end < length and _name_character(sql[end]):
                end += 1
            name = sql[index + 1:end]
            if name not in parameters:
                raise sqlite3.ProgrammingError(
                    f"You did not supply a value for binding parameter {character}{name}."
                )
            output.append("?")
            values.append(parameters[name])
            index = end
            continue

        output.append(character)
        index += 1

    return "".join(output), tuple(values)


class RemoteRow(Sequence):
    """Tuple-like row supporting sqlite3.Row-style named lookups and dict()."""

    def __init__(self, values: Sequence[Any], description: Sequence[Sequence[Any]]):
        self._values = tuple(values)
        self._columns = tuple(column[0] for column in description)

    def __getitem__(self, key: int | slice | str) -> Any:
        if isinstance(key, str):
            try:
                return self._values[self._columns.index(key)]
            except ValueError:
                normalized = key.lower()
                for index, column in enumerate(self._columns):
                    if column.lower() == normalized:
                        return self._values[index]
                raise IndexError(f"No item with that key: {key}") from None
        return self._values[key]

    def __len__(self) -> int:
        return len(self._values)

    def __iter__(self):
        return iter(self._values)

    def keys(self) -> tuple[str, ...]:
        return self._columns


class RemoteCursor:
    """Wrap a libsql cursor while preserving its DB-API cursor surface."""

    def __init__(self, cursor: Any):
        self._cursor = cursor

    def __getattr__(self, name: str) -> Any:
        return getattr(self._cursor, name)

    def _adapt(self, row: Any) -> RemoteRow | None:
        if row is None:
            return None
        return RemoteRow(row, self._cursor.description)

    def fetchone(self) -> RemoteRow | None:
        return self._adapt(self._cursor.fetchone())

    def fetchall(self) -> list[RemoteRow]:
        return [self._adapt(row) for row in self._cursor.fetchall()]

    def fetchmany(self, size: int | None = None) -> list[RemoteRow]:
        rows = self._cursor.fetchmany() if size is None else self._cursor.fetchmany(size)
        return [self._adapt(row) for row in rows]

    def __iter__(self):
        while True:
            row = self.fetchone()
            if row is None:
                return
            yield row


class RemoteConnection:
    """Adapt libsql-py to the subset of sqlite3 used by the application."""

    def __init__(self, connection: Any):
        self._connection = connection
        self.row_factory = None

    def __getattr__(self, name: str) -> Any:
        return getattr(self._connection, name)

    def execute(self, sql: str, parameters: Any = ()) -> RemoteCursor:
        bound_sql, bound_parameters = bind_parameters(sql, parameters)
        return RemoteCursor(self._connection.execute(bound_sql, bound_parameters))

    def executemany(self, sql: str, parameter_sets: Sequence[Any]) -> RemoteCursor:
        parameter_sets = list(parameter_sets)
        if not parameter_sets:
            return RemoteCursor(self._connection.executemany(sql, []))
        bound_sql, first_values = bind_parameters(sql, parameter_sets[0])
        bound_sets = [first_values]
        for parameters in parameter_sets[1:]:
            next_sql, values = bind_parameters(sql, parameters)
            if next_sql != bound_sql:
                raise sqlite3.ProgrammingError("Inconsistent SQL parameter bindings.")
            bound_sets.append(values)
        return RemoteCursor(self._connection.executemany(bound_sql, bound_sets))

    def cursor(self) -> RemoteCursor:
        return RemoteCursor(self._connection.cursor())

    def commit(self) -> None:
        self._connection.commit()

    def rollback(self) -> None:
        self._connection.rollback()

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> RemoteConnection:
        self._connection.__enter__()
        return self

    def __exit__(self, exc_type, exc, traceback) -> Any:
        return self._connection.__exit__(exc_type, exc, traceback)
