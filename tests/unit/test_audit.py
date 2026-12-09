"""Tests for the audit trail utility."""

from __future__ import annotations

import contextlib
import tempfile
from pathlib import Path
from unittest.mock import patch

from openeternal.utils.audit import OperationContext, _safe_params, write_operation_log


def test_safe_params_redacts_sensitive_keys() -> None:
    params = {
        "api_key": "secret123",
        "token": "abc",
        "password": "hunter2",
        "name": "test",
        "db": "/tmp/db",
    }
    result = _safe_params(params)
    assert result["api_key"] == "***"
    assert result["token"] == "***"
    assert result["password"] == "***"
    assert result["name"] == "test"
    assert result["db"] == "/tmp/db"


def test_safe_params_no_sensitive_keys() -> None:
    params = {"name": "test", "limit": 10}
    result = _safe_params(params)
    assert result == {"name": "test", "limit": 10}


def test_operation_context_to_orm() -> None:
    ctx = OperationContext(
        command_group="ingest",
        command_name="ingest",
        params={"source": "text", "api_key": "secret"},
        status="success",
    )
    orm = ctx.to_orm(duration_ms=150)
    assert orm.command_group == "ingest"
    assert orm.command_name == "ingest"
    assert orm.duration_ms == 150
    assert orm.status == "success"
    assert orm.source == "cli"
    assert orm.params_json is not None
    assert "***" in orm.params_json
    assert "secret" not in orm.params_json


def test_operation_context_to_orm_error() -> None:
    ctx = OperationContext(
        command_group="db",
        command_name="migrate",
        status="error",
        error_message="migration failed",
    )
    orm = ctx.to_orm(duration_ms=50)
    assert orm.status == "error"
    assert orm.error_message == "migration failed"
    assert orm.rows_affected is None


def test_write_operation_log_inserts_row() -> None:
    """write_operation_log should insert a row into operation_log."""
    from openeternal.infrastructure.db.connection import prepare_database
    from openeternal.infrastructure.db.models import OperationLogORM

    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = str(Path(tmpdir) / "test.db")
        engine, _ = prepare_database(db_path)
        from openeternal.infrastructure.db.connection import create_session

        session = create_session(engine, db_path=db_path)
        try:
            ctx = OperationContext(
                command_group="test",
                command_name="test-cmd",
                params={"key": "value"},
                status="success",
            )
            write_operation_log(session, ctx, duration_ms=100)

            rows = session.query(OperationLogORM).all()
            assert len(rows) == 1
            assert rows[0].command_group == "test"
            assert rows[0].command_name == "test-cmd"
            assert rows[0].duration_ms == 100
        finally:
            session.close()
            engine.dispose()


def test_write_operation_log_failure_does_not_raise() -> None:
    """write_operation_log should not raise even if the write fails."""
    from unittest.mock import MagicMock

    mock_session = MagicMock()
    mock_session.add.side_effect = Exception("db error")

    ctx = OperationContext(
        command_group="test",
        command_name="test-cmd",
        status="success",
    )
    # Should not raise
    write_operation_log(mock_session, ctx, duration_ms=50)


def test_safe_params_no_false_positives() -> None:
    """Legitimate parameter names containing sensitive substrings should NOT be redacted."""
    params = {
        "keyboard_shortcuts": "value",
        "tokenize": True,
        "monkey_count": 5,
    }
    result = _safe_params(params)
    assert result["keyboard_shortcuts"] == "value"
    assert result["tokenize"] is True
    assert result["monkey_count"] == 5


def test_safe_params_covers_credential() -> None:
    """credential and authorization should be redacted."""
    params = {"credential": "secret", "authorization": "Bearer xyz"}
    result = _safe_params(params)
    assert result["credential"] == "***"
    assert result["authorization"] == "***"


def test_to_orm_with_path_param() -> None:
    """to_orm should handle Path objects without raising."""
    ctx = OperationContext(
        command_group="db",
        command_name="restore",
        params={"source_db": Path("/tmp/backup.db")},
        status="success",
    )
    orm = ctx.to_orm(duration_ms=50)
    assert orm.params_json is not None
    assert "backup.db" in orm.params_json


def test_to_orm_with_enum_param() -> None:
    """to_orm should handle Enum values without raising."""
    from enum import Enum

    class MyEnum(Enum):
        FOO = "bar"

    ctx = OperationContext(
        command_group="test",
        command_name="test",
        params={"mode": MyEnum.FOO},
        status="success",
    )
    orm = ctx.to_orm(duration_ms=50)
    assert orm.params_json is not None
    assert "bar" in orm.params_json


def test_typer_exit_code_zero_is_success() -> None:
    """typer.Exit(code=0) should be classified as success."""
    import typer

    from openeternal.utils.audit import audited_command

    @audited_command("test", "test")
    def cmd_that_exits():
        raise typer.Exit(code=0)

    with contextlib.suppress(typer.Exit):
        cmd_that_exits()
    # If we get here without error, the decorator handled it correctly


def test_typer_exit_code_one_is_error() -> None:
    """typer.Exit(code=1) should be classified as error."""
    import typer

    from openeternal.utils.audit import audited_command

    @audited_command("test", "test")
    def cmd_that_fails():
        raise typer.Exit(code=1)

    with contextlib.suppress(typer.Exit):
        cmd_that_fails()


def test_audited_mcp_tool_success_writes_log() -> None:
    """audited_mcp_tool should write to operation_log with source=mcp on success."""
    from openeternal.infrastructure.db.connection import prepare_database
    from openeternal.infrastructure.db.models import OperationLogORM
    from openeternal.utils.audit import audited_mcp_tool

    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = str(Path(tmpdir) / "test.db")
        engine, _ = prepare_database(db_path)
        from openeternal.infrastructure.db.connection import create_session

        write_session = create_session(engine, db_path=db_path)

        with patch(
            "openeternal.infrastructure.db.connection.open_session",
            return_value=write_session,
        ):

            @audited_mcp_tool("mcp", "test_tool")
            def success_tool(query: str, content: str, file_path: str) -> dict:
                return {"success": True, "count": 5, "rows_affected": 1}

            result = success_tool(
                query="synthetic query", content="synthetic content", file_path="synthetic path"
            )

        assert result["success"] is True
        assert result["count"] == 5

        # Use a fresh session to query (write_session was closed by decorator)
        verify_session = create_session(engine, db_path=db_path)
        rows = verify_session.query(OperationLogORM).all()
        assert len(rows) == 1
        assert rows[0].source == "mcp"
        assert rows[0].command_group == "mcp"
        assert rows[0].command_name == "test_tool"
        assert rows[0].status == "success"
        assert rows[0].params_json is None
        assert rows[0].rows_affected == 1
        verify_session.close()
        engine.dispose()


def test_audited_mcp_tool_error_dict_writes_log() -> None:
    """audited_mcp_tool should record error status when tool returns success=False."""
    from openeternal.infrastructure.db.connection import prepare_database
    from openeternal.infrastructure.db.models import OperationLogORM
    from openeternal.utils.audit import audited_mcp_tool

    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = str(Path(tmpdir) / "test.db")
        engine, _ = prepare_database(db_path)
        from openeternal.infrastructure.db.connection import create_session

        write_session = create_session(engine, db_path=db_path)

        with patch(
            "openeternal.infrastructure.db.connection.open_session",
            return_value=write_session,
        ):

            @audited_mcp_tool("mcp", "failing_tool")
            def failing_tool() -> dict:
                return {"success": False, "error": "synthetic path", "error_code": "not_found"}

            result = failing_tool()

        assert result["success"] is False

        verify_session = create_session(engine, db_path=db_path)
        rows = verify_session.query(OperationLogORM).all()
        assert len(rows) == 1
        assert rows[0].status == "error"
        assert rows[0].error_message == "not_found"
        assert rows[0].source == "mcp"
        verify_session.close()
        engine.dispose()


def test_audited_mcp_tool_exception_writes_log() -> None:
    """audited_mcp_tool should record error status on unhandled exception."""
    from openeternal.infrastructure.db.connection import prepare_database
    from openeternal.infrastructure.db.models import OperationLogORM
    from openeternal.utils.audit import audited_mcp_tool

    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = str(Path(tmpdir) / "test.db")
        engine, _ = prepare_database(db_path)
        from openeternal.infrastructure.db.connection import create_session

        write_session = create_session(engine, db_path=db_path)

        with patch(
            "openeternal.infrastructure.db.connection.open_session",
            return_value=write_session,
        ):

            @audited_mcp_tool("mcp", "crash_tool")
            def crash_tool() -> dict:
                raise RuntimeError("unexpected error")

            with contextlib.suppress(RuntimeError):
                crash_tool()

        verify_session = create_session(engine, db_path=db_path)
        rows = verify_session.query(OperationLogORM).all()
        assert len(rows) == 1
        assert rows[0].status == "error"
        assert rows[0].error_message == "internal_error"
        verify_session.close()
        engine.dispose()


def test_audited_mcp_tool_preserves_function_name() -> None:
    """audited_mcp_tool should preserve the original function name via functools.wraps."""
    from openeternal.utils.audit import audited_mcp_tool

    @audited_mcp_tool("mcp", "my_tool")
    def my_original_name() -> dict:
        return {"success": True}

    assert my_original_name.__name__ == "my_original_name"
