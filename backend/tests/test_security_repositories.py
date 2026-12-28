"""SQLAlchemy repository and end-to-end audit logging tests for finalized M3 tables.

Uses an isolated in-memory SQLite database with foreign keys enabled to verify the
SQLAlchemy 2.x ORM models (`app_user`, `role`, `user_role`, `audit_log`) and their
PostgreSQL repositories without requiring a live PostgreSQL instance or Alembic migration.
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies import (
    get_failed_login_tracker_dep,
    get_login_rate_limiter_dep,
    get_token_revocation_store_dep,
)
from app.core.config import Settings, get_settings
from app.core.exceptions import BusinessRuleError, ConflictError
from app.core.rbac import STANDARD_ROLE_DEFINITIONS, StaffRole
from app.core.security import (
    InMemoryFailedLoginTracker,
    InMemoryLoginRateLimiter,
    InMemoryTokenRevocationStore,
    hash_password,
)
from app.db.base import Base
from app.db.session import get_db_session
from app.main import create_application
from app.models.security import Role
from app.repositories.sqlalchemy_security import (
    SqlAlchemyAuditLogRepository,
    SqlAlchemyRoleRepository,
    SqlAlchemyStaffUserRepository,
)
from tests.conftest import TEST_JWT_SECRET, TEST_STAFF_PASSWORD


@pytest.fixture()
def sqlite_session_factory() -> Iterator[sessionmaker[Session]]:
    """Create an isolated SQLite in-memory database with finalized M3 tables."""
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    try:
        yield factory
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture()
def db_session(sqlite_session_factory: sessionmaker[Session]) -> Iterator[Session]:
    with sqlite_session_factory() as session:
        yield session


@pytest.fixture()
def seeded_sql_roles(db_session: Session) -> SqlAlchemyRoleRepository:
    repo = SqlAlchemyRoleRepository(db_session)
    for role_def in STANDARD_ROLE_DEFINITIONS:
        repo.ensure_role(role_def.role_name, role_def.description)
    return repo


class TestSqlAlchemyRoleRepository:
    def test_ensure_role_is_idempotent_and_lists_sorted(self, db_session: Session) -> None:
        repo = SqlAlchemyRoleRepository(db_session)

        r1 = repo.ensure_role(StaffRole.TECHNICIAN, "Tech role")
        r2 = repo.ensure_role(StaffRole.TECHNICIAN, "Duplicate description ignored")
        repo.ensure_role(StaffRole.MANAGER, "Owner / Manager role")
        repo.ensure_role(StaffRole.FRONT_DESK, "Front desk role")

        assert r1.role_id == r2.role_id
        assert [r.role_name for r in repo.list_roles()] == [
            StaffRole.FRONT_DESK,
            StaffRole.MANAGER,
            StaffRole.TECHNICIAN,
        ]
        fetched = repo.get_by_name(StaffRole.MANAGER)
        assert fetched is not None
        assert fetched.role_name is StaffRole.MANAGER

    @pytest.mark.parametrize("invalid_name", ["OWNER_MANAGER", "PARTS_CONTROLLER", "ADMIN"])
    def test_role_table_check_constraint_rejects_unapproved_roles(
        self,
        db_session: Session,
        invalid_name: str,
    ) -> None:
        db_session.add(Role(role_name=invalid_name, description="Unapproved"))
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()


class TestSqlAlchemyStaffUserRepository:
    def test_create_and_lookup_multi_role_staff_user(
        self,
        db_session: Session,
        seeded_sql_roles: SqlAlchemyRoleRepository,
    ) -> None:
        repo = SqlAlchemyStaffUserRepository(db_session)
        created = repo.create(
            full_name="  Amal Perera  ",
            email="  AMAL.Perera@Silverline.Example.COM ",
            username="  Amal.Manager ",
            password_hash=hash_password(TEST_STAFF_PASSWORD),
            phone=" +94771234567 ",
            roles=[StaffRole.TECHNICIAN, StaffRole.MANAGER, StaffRole.TECHNICIAN],
            is_active=True,
        )

        assert created.full_name == "Amal Perera"
        assert created.email == "amal.perera@silverline.example.com"
        assert created.username == "amal.manager"
        assert created.phone == "+94771234567"
        assert set(created.roles) == {StaffRole.MANAGER, StaffRole.TECHNICIAN}
        assert len(created.roles) == 2

        by_id = repo.get_by_id(created.user_id)
        by_user = repo.get_by_identifier("AMAL.MANAGER")
        by_email = repo.get_by_identifier("amal.perera@silverline.example.com")
        assert by_id is not None and by_user is not None and by_email is not None
        assert by_id.user_id == by_user.user_id == by_email.user_id
        assert repo.get_by_identifier("   ") is None

    def test_case_insensitive_duplicate_username_and_email_rejected(
        self,
        db_session: Session,
        seeded_sql_roles: SqlAlchemyRoleRepository,
    ) -> None:
        repo = SqlAlchemyStaffUserRepository(db_session)
        pw_hash = hash_password(TEST_STAFF_PASSWORD)
        repo.create(
            full_name="Staff One",
            email="staff.one@silverline.example.com",
            username="staff.one",
            password_hash=pw_hash,
            phone=None,
            roles=[StaffRole.FRONT_DESK],
        )

        with pytest.raises(ConflictError) as exc_user:
            repo.create(
                full_name="Staff Two",
                email="other@silverline.example.com",
                username="STAFF.ONE",
                password_hash=pw_hash,
                phone=None,
                roles=[StaffRole.TECHNICIAN],
            )
        assert exc_user.value.code == "DUPLICATE_USERNAME"

        with pytest.raises(ConflictError) as exc_email:
            repo.create(
                full_name="Staff Three",
                email="STAFF.ONE@SILVERLINE.EXAMPLE.COM",
                username="staff.three",
                password_hash=pw_hash,
                phone=None,
                roles=[StaffRole.TECHNICIAN],
            )
        assert exc_email.value.code == "DUPLICATE_EMAIL"

    def test_create_fails_when_role_catalog_not_seeded(self, db_session: Session) -> None:
        repo = SqlAlchemyStaffUserRepository(db_session)
        with pytest.raises(BusinessRuleError) as exc_info:
            repo.create(
                full_name="No Role Seeded",
                email="noseed@silverline.example.com",
                username="noseed",
                password_hash=hash_password(TEST_STAFF_PASSWORD),
                phone=None,
                roles=[StaffRole.MANAGER],
            )
        assert exc_info.value.code == "UNCONFIGURED_ROLE"

    def test_update_last_login_status_and_roles(
        self,
        db_session: Session,
        seeded_sql_roles: SqlAlchemyRoleRepository,
    ) -> None:
        repo = SqlAlchemyStaffUserRepository(db_session)
        created = repo.create(
            full_name="Kasun Silva",
            email="kasun@silverline.example.com",
            username="kasun.tech",
            password_hash=hash_password(TEST_STAFF_PASSWORD),
            phone=None,
            roles=[StaffRole.TECHNICIAN],
        )

        now = datetime(2026, 4, 10, 9, 30, tzinfo=UTC)
        logged = repo.update_last_login(created.user_id, now)
        assert logged is not None
        assert logged.last_login_at == now
        assert repo.update_last_login(uuid.uuid4(), now) is None

        deactivated = repo.set_active_status(created.user_id, False)
        assert deactivated is not None and deactivated.is_active is False
        assert repo.set_active_status(uuid.uuid4(), True) is None

        multi = repo.set_roles(created.user_id, [StaffRole.FRONT_DESK, StaffRole.MANAGER])
        assert multi is not None
        assert set(multi.roles) == {StaffRole.FRONT_DESK, StaffRole.MANAGER}

        single = repo.set_roles(created.user_id, [StaffRole.TECHNICIAN, StaffRole.TECHNICIAN])
        assert single is not None
        assert single.roles == (StaffRole.TECHNICIAN,)
        assert repo.set_roles(uuid.uuid4(), [StaffRole.MANAGER]) is None

    def test_list_users_supports_pagination_sorting_and_filters(
        self,
        db_session: Session,
        seeded_sql_roles: SqlAlchemyRoleRepository,
    ) -> None:
        repo = SqlAlchemyStaffUserRepository(db_session)
        pw_hash = hash_password(TEST_STAFF_PASSWORD)

        repo.create(
            full_name="Alice Manager",
            email="alice@silverline.example.com",
            username="alice.mgr",
            password_hash=pw_hash,
            phone=None,
            roles=[StaffRole.MANAGER, StaffRole.TECHNICIAN],
            is_active=True,
        )
        repo.create(
            full_name="Bob Desk",
            email="bob@silverline.example.com",
            username="bob.desk",
            password_hash=pw_hash,
            phone=None,
            roles=[StaffRole.FRONT_DESK],
            is_active=True,
        )
        repo.create(
            full_name="Charlie Tech",
            email="charlie@silverline.example.com",
            username="charlie.tech",
            password_hash=pw_hash,
            phone=None,
            roles=[StaffRole.TECHNICIAN],
            is_active=False,
        )

        page1, total = repo.list_users(page=1, page_size=2, sort_by="username", sort_order="asc")
        assert total == 3
        assert [u.username for u in page1] == ["alice.mgr", "bob.desk"]

        techs, tech_total = repo.list_users(page=1, page_size=10, role=StaffRole.TECHNICIAN)
        assert tech_total == 2
        assert {u.username for u in techs} == {"alice.mgr", "charlie.tech"}

        active_techs, active_tech_total = repo.list_users(
            page=1,
            page_size=10,
            role=StaffRole.TECHNICIAN,
            is_active=True,
        )
        assert active_tech_total == 1
        assert active_techs[0].username == "alice.mgr"

        searched, search_total = repo.list_users(page=1, page_size=10, search="DESK")
        assert search_total == 1
        assert searched[0].username == "bob.desk"


class TestSqlAlchemyAuditLogRepository:
    def test_record_and_filter_audit_entries_with_inet_normalization(
        self,
        db_session: Session,
        seeded_sql_roles: SqlAlchemyRoleRepository,
    ) -> None:
        user_repo = SqlAlchemyStaffUserRepository(db_session)
        audit_repo = SqlAlchemyAuditLogRepository(db_session)

        actor = user_repo.create(
            full_name="Audit Manager",
            email="audit.mgr@silverline.example.com",
            username="audit.mgr",
            password_hash=hash_password(TEST_STAFF_PASSWORD),
            phone=None,
            roles=[StaffRole.MANAGER],
        )

        e1 = audit_repo.record(
            actor_user_id=actor.user_id,
            action_type="LOGIN_SUCCESS",
            entity_type="app_user",
            entity_id=actor.user_id,
            new_values={"roles": ["MANAGER"]},
            ip_address="203.0.113.42",
        )
        e2 = audit_repo.record(
            actor_user_id=None,
            action_type="LOGIN_FAILED",
            entity_type="auth_session",
            entity_id=None,
            new_values={"reason": "invalid_credentials"},
            ip_address="not-a-valid-ip",
        )
        e3 = audit_repo.record(
            actor_user_id=actor.user_id,
            action_type="USER_ROLES_UPDATED",
            entity_type="app_user",
            entity_id=actor.user_id,
            old_values={"roles": ["MANAGER"]},
            new_values={"roles": ["MANAGER", "TECHNICIAN"]},
            ip_address="2001:0db8::0001",
        )

        assert e1.ip_address == "203.0.113.42"
        assert e2.ip_address is None
        assert e3.ip_address == "2001:db8::1"
        assert e3.old_values == {"roles": ["MANAGER"]}
        assert e3.new_values == {"roles": ["MANAGER", "TECHNICIAN"]}

        by_actor = audit_repo.list_entries(actor_user_id=actor.user_id)
        assert len(by_actor) == 2
        assert {e.action_type for e in by_actor} == {"LOGIN_SUCCESS", "USER_ROLES_UPDATED"}

        by_entity = audit_repo.list_entries(entity_type="auth_session")
        assert len(by_entity) == 1
        assert by_entity[0].action_type == "LOGIN_FAILED"

    def test_record_with_commit_false_flushes_without_committing_and_rolls_back(
        self,
        tmp_path,
    ) -> None:
        db_file = tmp_path / "audit_tx.db"
        engine = create_engine(
            f"sqlite+pysqlite:///{db_file}",
            connect_args={"check_same_thread": False},
            future=True,
        )

        @event.listens_for(engine, "connect")
        def _enable_fk(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        Base.metadata.create_all(engine)
        factory = sessionmaker(
            bind=engine,
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
        )
        try:
            with factory() as seed_session:
                role_repo = SqlAlchemyRoleRepository(seed_session)
                for role_def in STANDARD_ROLE_DEFINITIONS:
                    role_repo.ensure_role(role_def.role_name, role_def.description)
                actor = SqlAlchemyStaffUserRepository(seed_session).create(
                    full_name="Tx Manager",
                    email="tx.mgr@silverline.example.com",
                    username="tx.mgr",
                    password_hash=hash_password(TEST_STAFF_PASSWORD),
                    phone=None,
                    roles=[StaffRole.MANAGER],
                )

            with factory() as tx_session:
                audit_repo = SqlAlchemyAuditLogRepository(tx_session)
                flushed = audit_repo.record(
                    actor_user_id=actor.user_id,
                    action_type="STOCK_ADJUSTED",
                    entity_type="stock_movement",
                    entity_id=uuid.uuid4(),
                    new_values={"quantity_delta": "2.000"},
                    commit=False,
                )
                assert flushed.audit_log_id is not None
                assert len(audit_repo.list_entries(entity_type="stock_movement")) == 1

                # Not independently committed — invisible to a separate session before commit.
                with factory() as reader_session:
                    other_repo = SqlAlchemyAuditLogRepository(reader_session)
                    assert other_repo.list_entries(entity_type="stock_movement") == []

                # Rollback discards the flushed audit row completely.
                tx_session.rollback()
                assert audit_repo.list_entries(entity_type="stock_movement") == []

            # Explicit commit persists a flushed record durably.
            with factory() as tx_session:
                audit_repo = SqlAlchemyAuditLogRepository(tx_session)
                audit_repo.record(
                    actor_user_id=actor.user_id,
                    action_type="STOCK_ADJUSTED",
                    entity_type="stock_movement",
                    entity_id=uuid.uuid4(),
                    new_values={"quantity_delta": "3.000"},
                    commit=False,
                )
                tx_session.commit()

            with factory() as verify_session:
                verify_repo = SqlAlchemyAuditLogRepository(verify_session)
                entries = verify_repo.list_entries(entity_type="stock_movement")
                assert len(entries) == 1
                assert entries[0].new_values == {"quantity_delta": "3.000"}
        finally:
            engine.dispose()


class TestEndToEndSqlAlchemyAuthAndAuditFlow:
    def test_full_auth_and_user_admin_lifecycle_persists_sanitized_audit_logs(
        self,
        sqlite_session_factory: sessionmaker[Session],
    ) -> None:
        with sqlite_session_factory() as seed_session:
            role_repo = SqlAlchemyRoleRepository(seed_session)
            for role_def in STANDARD_ROLE_DEFINITIONS:
                role_repo.ensure_role(role_def.role_name, role_def.description)
            user_repo = SqlAlchemyStaffUserRepository(seed_session)
            manager = user_repo.create(
                full_name="System Manager",
                email="sys.manager@silverline.example.com",
                username="sys.manager",
                password_hash=hash_password(TEST_STAFF_PASSWORD),
                phone="+94771112233",
                roles=[StaffRole.MANAGER],
                is_active=True,
            )

        settings = Settings(
            _env_file=None,
            app_name="Silverline ServiceFlow API (SQL Test)",
            app_env="test",
            debug=False,
            database_url="postgresql+psycopg://test_user:test_pass@localhost:5432/test_db",
            cors_origins=["http://localhost:3000"],
            jwt_secret_key=TEST_JWT_SECRET,
            jwt_algorithm="HS256",
            jwt_access_token_expire_minutes=30,
        )
        revocation_store = InMemoryTokenRevocationStore()
        rate_limiter = InMemoryLoginRateLimiter(max_attempts=20, max_ip_attempts=50)
        failed_tracker = InMemoryFailedLoginTracker(max_attempts=10)

        def _override_get_db() -> Iterator[Session]:
            with sqlite_session_factory() as session:
                yield session

        app = create_application(settings=settings)
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_db_session] = _override_get_db
        app.dependency_overrides[get_token_revocation_store_dep] = lambda: revocation_store
        app.dependency_overrides[get_login_rate_limiter_dep] = lambda: rate_limiter
        app.dependency_overrides[get_failed_login_tracker_dep] = lambda: failed_tracker

        new_staff_password = "NewStaff#2026!Secret"
        wrong_password = "WrongPassword#999!"

        try:
            with TestClient(app) as client:
                # 1. Failed login is audited without exposing password
                bad_login = client.post(
                    "/api/v1/auth/login",
                    json={"username": "sys.manager", "password": wrong_password},
                )
                assert bad_login.status_code == 401

                # 2. Successful manager login
                login_resp = client.post(
                    "/api/v1/auth/login",
                    json={"username": "sys.manager", "password": TEST_STAFF_PASSWORD},
                )
                assert login_resp.status_code == 200
                token = login_resp.json()["access_token"]
                headers = {"Authorization": f"Bearer {token}"}

                # 3. Current user resolution via PostgreSQL repo
                me_resp = client.get("/api/v1/auth/me", headers=headers)
                assert me_resp.status_code == 200
                assert me_resp.json()["username"] == "sys.manager"
                assert me_resp.json()["roles"] == ["MANAGER"]

                # 4. Create multi-role staff account
                create_resp = client.post(
                    "/api/v1/users",
                    headers=headers,
                    json={
                        "full_name": "Dilshan Jayawardena",
                        "email": "dilshan@silverline.example.com",
                        "username": "dilshan.lead",
                        "password": new_staff_password,
                        "roles": ["TECHNICIAN", "FRONT_DESK"],
                    },
                )
                assert create_resp.status_code == 201
                created_id = create_resp.json()["user_id"]
                assert set(create_resp.json()["roles"]) == {"TECHNICIAN", "FRONT_DESK"}

                # 5. Update status and roles
                status_resp = client.patch(
                    f"/api/v1/users/{created_id}/status",
                    headers=headers,
                    json={"is_active": False},
                )
                assert status_resp.status_code == 200
                assert status_resp.json()["is_active"] is False

                roles_resp = client.put(
                    f"/api/v1/users/{created_id}/roles",
                    headers=headers,
                    json={"roles": ["TECHNICIAN"]},
                )
                assert roles_resp.status_code == 200
                assert roles_resp.json()["roles"] == ["TECHNICIAN"]

                # 6. Logout
                logout_resp = client.post("/api/v1/auth/logout", headers=headers)
                assert logout_resp.status_code == 200
        finally:
            app.dependency_overrides.clear()

        with sqlite_session_factory() as verify_session:
            audit_repo = SqlAlchemyAuditLogRepository(verify_session)
            entries = audit_repo.list_entries(limit=50)

        action_types = {entry.action_type for entry in entries}
        assert {
            "LOGIN_FAILED",
            "LOGIN_SUCCESS",
            "USER_CREATED",
            "USER_STATUS_UPDATED",
            "USER_ROLES_UPDATED",
            "LOGOUT",
        }.issubset(action_types)

        # Verify manager actor linkage and strict secret redaction across all audit rows
        serialized_audit = repr(entries)
        assert TEST_STAFF_PASSWORD not in serialized_audit
        assert new_staff_password not in serialized_audit
        assert wrong_password not in serialized_audit
        assert token not in serialized_audit
        assert "$argon2id$" not in serialized_audit
        assert any(e.actor_user_id == manager.user_id for e in entries)
