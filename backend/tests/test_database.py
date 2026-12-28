"""Unit and opt-in PostgreSQL integration tests for M3-02 database integration."""

import logging
import os
from collections.abc import Iterator
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    text,
)
from sqlalchemy import create_engine as sa_create_engine
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app import main as main_module
from app import models as models_module  # noqa: F401 - registers finalized M3 security models
from app.api.dependencies import DbSessionDep
from app.core.config import Settings, get_settings
from app.db import (
    NAMING_CONVENTION,
    Base,
    check_database_connectivity,
    dispose_engine,
    get_db_session,
    get_engine,
    get_session_factory,
)
from app.db import session as session_module
from app.main import create_application

RUN_DB_INTEGRATION = os.getenv("RUN_DB_INTEGRATION_TESTS") == "1"


@pytest.fixture(autouse=True)
def _reset_engine_caches() -> Iterator[None]:
    """Ensure SQLAlchemy engine/sessionmaker lru_caches do not leak across tests."""
    dispose_engine()
    yield
    dispose_engine()


def test_base_metadata_uses_schema_baseline_naming_conventions() -> None:
    assert Base.metadata.naming_convention == NAMING_CONVENTION
    assert set(Base.metadata.tables) == {
        "customer",
        "device",
        "service_request",
        "service_job",
        "job_status_history",
        "job_handover",
        "diagnosis",
        "technician",
        "technician_assignment",
        "technician_availability",
        "skill",
        "technician_skill",
        "appointment",
        "part",
        "stock_location",
        "stock_balance",
        "part_request",
        "part_request_item",
        "part_issue",
        "part_issue_item",
        "part_consumption",
        "part_return",
        "part_return_item",
        "stock_movement",
        "warranty",
        "payment",
        "app_user",
        "role",
        "user_role",
        "audit_log",
    }

    app_user_table = Base.metadata.tables["app_user"]
    role_table = Base.metadata.tables["role"]
    user_role_table = Base.metadata.tables["user_role"]
    audit_log_table = Base.metadata.tables["audit_log"]

    assert app_user_table.primary_key.name == "pk_app_user"
    assert role_table.primary_key.name == "pk_role"
    assert user_role_table.primary_key.name == "pk_user_role"
    assert audit_log_table.primary_key.name == "pk_audit_log"
    assert {idx.name for idx in app_user_table.indexes} >= {
        "uq_app_user_email_ci",
        "uq_app_user_username_ci",
    }
    assert {
        c.name for c in role_table.constraints if c.__class__.__name__ == "CheckConstraint"
    } >= {"ck_role_role_name_allowed"}

    registered = set(Base.metadata.tables)
    isolated = MetaData(naming_convention=NAMING_CONVENTION)
    Table(
        "parent_item",
        isolated,
        Column("parent_id", Integer, primary_key=True),
    )
    child = Table(
        "child_item",
        isolated,
        Column("child_id", Integer, primary_key=True),
        Column("parent_id", Integer, ForeignKey("parent_item.parent_id"), nullable=False),
        Column("code", String(32), unique=True, nullable=False),
        Column("quantity", Integer, nullable=False),
        CheckConstraint("quantity > 0", name="positive_qty"),
        Index(None, "parent_id"),
    )

    pk_name = child.primary_key.name
    fk_names = {fk.constraint.name for fk in child.foreign_keys}
    uq_names = {c.name for c in child.constraints if c.__class__.__name__ == "UniqueConstraint"}
    ck_names = {c.name for c in child.constraints if c.__class__.__name__ == "CheckConstraint"}
    idx_names = {idx.name for idx in child.indexes}

    assert pk_name == "pk_child_item"
    assert "fk_child_item_parent_id_parent_item" in fk_names
    assert "uq_child_item_code" in uq_names
    assert "ck_child_item_positive_qty" in ck_names
    assert "idx_child_item_parent_id" in idx_names
    assert set(Base.metadata.tables) == registered


def test_get_engine_passes_pool_and_timeout_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    custom_settings = Settings(
        _env_file=None,
        app_env="test",
        database_url="postgresql+psycopg://serviceflow_app:secret@localhost:5432/silverline_serviceflow",
        db_echo=True,
        db_pool_size=7,
        db_max_overflow=14,
        db_pool_timeout=25,
        db_pool_recycle=900,
        db_connect_timeout=4,
    )
    captured: dict[str, Any] = {}
    fake_engine = MagicMock(name="FakeEngine")

    def fake_create_engine(url: str, **kwargs: Any) -> Any:
        captured["url"] = url
        captured["kwargs"] = kwargs
        return fake_engine

    monkeypatch.setattr(session_module, "get_settings", lambda: custom_settings)
    monkeypatch.setattr(session_module, "create_engine", fake_create_engine)

    first = get_engine()
    second = get_engine()

    assert first is fake_engine
    assert second is fake_engine
    assert captured["url"] == custom_settings.database_url
    assert captured["kwargs"] == {
        "echo": True,
        "hide_parameters": True,
        "pool_pre_ping": True,
        "pool_size": 7,
        "max_overflow": 14,
        "pool_timeout": 25,
        "pool_recycle": 900,
        "connect_args": {"connect_timeout": 4},
    }


def test_get_session_factory_configures_expected_flags(monkeypatch: pytest.MonkeyPatch) -> None:
    sqlite_engine = sa_create_engine("sqlite+pysqlite:///:memory:")
    try:
        monkeypatch.setattr(session_module, "get_engine", lambda: sqlite_engine)
        factory = get_session_factory()
        assert factory.kw["bind"] is sqlite_engine
        assert factory.kw["autoflush"] is False
        assert factory.kw["autocommit"] is False
        assert factory.kw["expire_on_commit"] is False
    finally:
        sqlite_engine.dispose()


def test_dispose_engine_handles_uninitialized_and_initialized_states(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    create_calls = 0
    fake_engine = MagicMock(name="DisposableEngine")

    def fake_create_engine(_url: str, **_kwargs: Any) -> Any:
        nonlocal create_calls
        create_calls += 1
        return fake_engine

    monkeypatch.setattr(session_module, "create_engine", fake_create_engine)

    # Calling dispose_engine() before get_engine() must not create an engine.
    dispose_engine()
    assert create_calls == 0
    fake_engine.dispose.assert_not_called()

    # After get_engine() initializes the cache, dispose_engine() disposes and clears caches.
    assert get_engine() is fake_engine
    assert create_calls == 1
    dispose_engine()
    fake_engine.dispose.assert_called_once()
    assert get_engine.cache_info().currsize == 0
    assert get_session_factory.cache_info().currsize == 0


def test_dispose_engine_clears_caches_even_when_dispose_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    failing_engine = MagicMock(name="FailingDisposableEngine")
    failing_engine.dispose.side_effect = RuntimeError("dispose failed")
    monkeypatch.setattr(session_module, "create_engine", lambda _url, **_kw: failing_engine)

    assert get_engine() is failing_engine
    with pytest.raises(RuntimeError, match="dispose failed"):
        dispose_engine()

    assert get_engine.cache_info().currsize == 0
    assert get_session_factory.cache_info().currsize == 0


def test_app_lifespan_disposes_engine_on_shutdown(
    test_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dispose_calls = 0

    def spy_dispose() -> None:
        nonlocal dispose_calls
        dispose_calls += 1

    monkeypatch.setattr(main_module, "dispose_engine", spy_dispose)
    app = create_application(settings=test_settings)
    with TestClient(app) as client:
        assert client.get("/health/live").status_code == 200
        assert dispose_calls == 0

    assert dispose_calls == 1


def test_get_db_session_closes_on_normal_completion(monkeypatch: pytest.MonkeyPatch) -> None:
    spy_session = MagicMock(spec=Session)
    monkeypatch.setattr(session_module, "get_session_factory", lambda: lambda: spy_session)

    gen = get_db_session()
    yielded = next(gen)
    assert yielded is spy_session

    with pytest.raises(StopIteration):
        next(gen)

    spy_session.rollback.assert_not_called()
    spy_session.close.assert_called_once()


def test_get_db_session_rolls_back_uncommitted_write_and_closes_on_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sqlite_engine = sa_create_engine("sqlite+pysqlite:///:memory:")
    with sqlite_engine.begin() as conn:
        conn.execute(text("CREATE TABLE tx_probe (id INTEGER PRIMARY KEY, label TEXT NOT NULL)"))

    factory = sessionmaker(
        bind=sqlite_engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
        class_=Session,
    )
    monkeypatch.setattr(session_module, "get_session_factory", lambda: factory)

    gen = get_db_session()
    db_session = next(gen)
    db_session.execute(text("INSERT INTO tx_probe (id, label) VALUES (1, 'uncommitted')"))

    with pytest.raises(RuntimeError, match="boom"):
        gen.throw(RuntimeError("boom"))

    # Confirm uncommitted insert was rolled back and not persisted.
    with sqlite_engine.connect() as conn:
        row_count = conn.execute(text("SELECT COUNT(*) FROM tx_probe")).scalar_one()
    assert row_count == 0
    sqlite_engine.dispose()


def test_get_db_session_preserves_original_error_if_rollback_fails(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    spy_session = MagicMock(spec=Session)
    spy_session.rollback.side_effect = SQLAlchemyError("connection already closed")
    monkeypatch.setattr(session_module, "get_session_factory", lambda: lambda: spy_session)

    caplog.set_level(logging.WARNING, logger="app.db.session")
    gen = get_db_session()
    next(gen)

    with pytest.raises(ValueError, match="original failure"):
        gen.throw(ValueError("original failure"))

    spy_session.rollback.assert_called_once()
    spy_session.close.assert_called_once()
    assert any("rollback failed" in record.getMessage().lower() for record in caplog.records)


def test_db_session_dependency_lifecycle_in_fastapi_route(
    test_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created_sessions: list[MagicMock] = []

    def fake_factory() -> MagicMock:
        s = MagicMock(spec=Session)
        created_sessions.append(s)
        return s

    monkeypatch.setattr(session_module, "get_session_factory", lambda: fake_factory)

    app = create_application(settings=test_settings)

    @app.get("/test/db-ok")
    def db_ok(db: DbSessionDep) -> dict[str, bool]:
        return {"has_session": db is not None}

    @app.get("/test/db-fail")
    def db_fail(_db: DbSessionDep) -> None:
        raise RuntimeError("simulated service failure")

    with TestClient(app, raise_server_exceptions=False) as client:
        ok_resp = client.get("/test/db-ok")
        fail_resp = client.get("/test/db-fail")

    assert ok_resp.status_code == 200
    assert ok_resp.json() == {"has_session": True}
    created_sessions[0].rollback.assert_not_called()
    created_sessions[0].close.assert_called_once()

    assert fail_resp.status_code == 500
    created_sessions[1].rollback.assert_called_once()
    created_sessions[1].close.assert_called_once()


def test_check_database_connectivity_returns_true_on_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sqlite_engine = sa_create_engine("sqlite+pysqlite:///:memory:")
    try:
        monkeypatch.setattr(session_module, "get_engine", lambda: sqlite_engine)
        assert check_database_connectivity() is True
    finally:
        sqlite_engine.dispose()


@pytest.mark.parametrize(
    "exc",
    [
        OperationalError(
            "SELECT 1",
            {"password": "super_secret_password"},
            Exception("connection refused password=super_secret_password"),
        ),
        SQLAlchemyError("generic sqlalchemy error"),
        OSError("network unreachable"),
    ],
)
def test_check_database_connectivity_returns_false_and_logs_on_failure(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    exc: Exception,
) -> None:
    failing_engine = MagicMock()
    failing_engine.connect.side_effect = exc
    monkeypatch.setattr(session_module, "get_engine", lambda: failing_engine)

    caplog.set_level(logging.WARNING, logger="app.db.session")
    assert check_database_connectivity() is False
    assert any("connectivity check failed" in r.getMessage().lower() for r in caplog.records)
    assert all("super_secret_password" not in r.getMessage() for r in caplog.records)
    assert all(r.exc_info is None for r in caplog.records)


@pytest.mark.integration
@pytest.mark.skipif(
    not RUN_DB_INTEGRATION,
    reason="Set RUN_DB_INTEGRATION_TESTS=1 to run live PostgreSQL 17 integration tests.",
)
def test_postgres_live_connectivity_and_health_ready() -> None:
    get_settings.cache_clear()
    dispose_engine()

    assert check_database_connectivity() is True

    with get_engine().connect() as conn:
        row = conn.execute(
            text(
                "SELECT current_database(), current_user, "
                "CAST(current_setting('server_version_num') AS INTEGER)"
            )
        ).one()
    db_name, db_user, version_num = row
    assert db_name == "silverline_serviceflow"
    assert db_user == "serviceflow_app"
    assert 170000 <= version_num < 180000

    app = create_application()
    with TestClient(app) as client:
        response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "connected"}


@pytest.mark.integration
@pytest.mark.skipif(
    not RUN_DB_INTEGRATION,
    reason="Set RUN_DB_INTEGRATION_TESTS=1 to run live PostgreSQL 17 integration tests.",
)
def test_postgres_session_rollback_and_close() -> None:
    get_settings.cache_clear()
    dispose_engine()

    gen = get_db_session()
    db_session = next(gen)
    db_session.execute(
        text("CREATE TEMP TABLE m302_rollback_probe (id INTEGER PRIMARY KEY) ON COMMIT DROP")
    )
    db_session.execute(text("INSERT INTO m302_rollback_probe (id) VALUES (42)"))

    with pytest.raises(RuntimeError, match="trigger rollback"):
        gen.throw(RuntimeError("trigger rollback"))

    # Confirm a subsequent session works cleanly and sees no leftover probe table.
    gen2 = get_db_session()
    db_session2 = next(gen2)
    exists = db_session2.execute(text("SELECT to_regclass('pg_temp.m302_rollback_probe')")).scalar()
    assert exists is None
    with pytest.raises(StopIteration):
        next(gen2)


@pytest.mark.integration
@pytest.mark.skipif(not RUN_DB_INTEGRATION, reason="Requires a migrated PostgreSQL 17 database")
def test_migrated_baseline_and_roles() -> None:
    from sqlalchemy import inspect

    from app.core.rbac import APPROVED_ROLE_NAMES

    with get_engine().connect() as conn:
        assert set(Base.metadata.tables) <= set(inspect(conn).get_table_names())
        assert set(conn.scalars(text("SELECT role_name FROM role"))) == APPROVED_ROLE_NAMES
        indexes = set(
            conn.scalars(text("SELECT indexname FROM pg_indexes WHERE schemaname='public'"))
        )
        assert {
            "uq_active_job_technician",
            "uq_active_technician_custody_location",
            "uq_app_user_email_ci",
            "uq_app_user_username_ci",
        } <= indexes
        sequences = set(
            conn.scalars(text("SELECT sequencename FROM pg_sequences WHERE schemaname='public'"))
        )
        assert {"customer_code_seq", "request_number_seq", "job_number_seq"} <= sequences
