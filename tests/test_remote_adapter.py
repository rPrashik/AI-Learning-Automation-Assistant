import sqlite3

import libsql
import pytest

from database.remote_adapter import RemoteConnection, RemoteRow, bind_parameters


def test_named_parameter_binding_ignores_quoted_text_and_comments():
    sql = """SELECT :value AS value, ':literal' AS literal, "quoted:name" AS quoted
        /* :block */ WHERE :value > :minimum -- :line
    """

    bound_sql, parameters = bind_parameters(
        sql, {"value": 8, "minimum": 1, "literal": "unused"}
    )

    assert bound_sql.count("?") == 3
    assert "':literal'" in bound_sql
    assert '"quoted:name"' in bound_sql
    assert "/* :block */" in bound_sql
    assert "-- :line" in bound_sql
    assert parameters == (8, 8, 1)


def test_named_parameter_binding_rejects_missing_or_mixed_parameters():
    with pytest.raises(sqlite3.ProgrammingError, match="did not supply"):
        bind_parameters("SELECT :missing", {})
    with pytest.raises(sqlite3.ProgrammingError, match="Cannot mix"):
        bind_parameters("SELECT :named, ?", {"named": 1})


def test_remote_row_supports_sequence_names_and_dict_conversion():
    row = RemoteRow((4, "Synthetic"), (("id",), ("full_name",)))

    assert row[0] == 4
    assert row["id"] == 4
    assert row["FULL_NAME"] == "Synthetic"
    assert dict(row) == {"id": 4, "full_name": "Synthetic"}
    assert row.keys() == ("id", "full_name")


def test_remote_connection_cursor_executemany_and_transactions():
    remote = RemoteConnection(
        libsql.connect(":memory:", isolation_level="IMMEDIATE")
    )
    remote.row_factory = sqlite3.Row
    try:
        remote.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY, name TEXT)")
        cursor = remote.executemany(
            "INSERT INTO sample (name) VALUES (:name)",
            [{"name": "first"}, {"name": "second"}],
        )
        assert cursor.lastrowid == 2
        remote.commit()

        cursor = remote.execute("SELECT id, name FROM sample ORDER BY id")
        assert cursor.description[0][0] == "id"
        assert cursor.fetchone()["name"] == "first"
        assert [dict(row) for row in cursor] == [{"id": 2, "name": "second"}]

        remote.execute("INSERT INTO sample (name) VALUES (?)", ("rolled back",))
        remote.rollback()
        assert remote.execute(
            "SELECT COUNT(*) AS total FROM sample WHERE name = ?", ("rolled back",)
        ).fetchone()["total"] == 0
        assert [row["name"] for row in remote.execute(
            "SELECT name FROM sample ORDER BY id"
        ).fetchall()] == ["first", "second"]
    finally:
        remote.close()


def test_remote_connection_context_manager_commits_and_rolls_back():
    raw = libsql.connect(":memory:", isolation_level="IMMEDIATE")
    remote = RemoteConnection(raw)
    remote.execute("CREATE TABLE sample (value TEXT)")
    with remote:
        remote.execute("INSERT INTO sample VALUES (?)", ("committed",))
    assert remote.execute("SELECT value FROM sample").fetchone()[0] == "committed"

    with pytest.raises(RuntimeError):
        with remote:
            remote.execute("INSERT INTO sample VALUES (?)", ("rolled back",))
            raise RuntimeError("synthetic rollback")
    assert remote.execute("SELECT COUNT(*) FROM sample").fetchone()[0] == 1
    remote.close()
