"""Shared pytest fixtures for the FastAPI backend test suite."""

import os
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.api.dependencies import (
    get_appointment_repository,
    get_assigned_work_repository,
    get_assignment_repository,
    get_audit_log_repository,
    get_availability_repository,
    get_current_active_user,
    get_failed_login_tracker_dep,
    get_job_lookup_gateway,
    get_job_workflow_gateway,
    get_login_rate_limiter_dep,
    get_payment_job_gateway,
    get_payment_repository,
    get_role_repository,
    get_skill_repository,
    get_staff_user_repository,
    get_technician_repository,
    get_token_revocation_store_dep,
    get_warranty_repository,
    get_warranty_target_gateway,
)
from app.core.config import Settings, get_settings
from app.core.rbac import StaffRole
from app.core.security import (
    InMemoryFailedLoginTracker,
    InMemoryLoginRateLimiter,
    InMemoryTokenRevocationStore,
    hash_password,
)
from app.db.base import Base
from app.db.session import get_db_session
from app.main import create_application
from app.models.domain import diagnosis, technician, technician_assignment
from app.models.security import AppUser
from app.repositories.appointments import (
    InMemoryAppointmentRepository,
    InMemoryJobLookupGateway,
)
from app.repositories.assigned_work import InMemoryAssignedWorkRepository
from app.repositories.assignments import (
    InMemoryAssignmentRepository,
    InMemoryJobWorkflowGateway,
)
from app.repositories.availability import InMemoryAvailabilityRepository
from app.repositories.payments import (
    InMemoryPaymentJobGateway,
    InMemoryPaymentRepository,
)
from app.repositories.skills import InMemorySkillRepository
from app.repositories.staff_users import (
    InMemoryAuditLogRepository,
    InMemoryRoleRepository,
    InMemoryStaffUserRepository,
    StaffUserRecord,
)
from app.repositories.technicians import InMemoryTechnicianRepository
from app.repositories.warranties import (
    InMemoryWarrantyRepository,
    InMemoryWarrantyTargetGateway,
)

TEST_JWT_SECRET = "TestOnlyJwtSigningKey_9f8e7d6c5b4a3210_Silverline!"
TEST_STAFF_PASSWORD = "StaffPass#2026!Secure"
USER_ID = UUID(int=1)
REQUESTS = "/api/v1/service-requests"
JOBS = "/api/v1/service-jobs"

# The shortest path from CREATED to each status.
JOB_STATUS_PATHS = {
    "CREATED": [],
    "AWAITING_CUSTOMER_APPROVAL": ["AWAITING_CUSTOMER_APPROVAL"],
    "APPROVED": ["APPROVED"],
    "ASSIGNED": ["APPROVED", "ASSIGNED"],
    "IN_PROGRESS": ["APPROVED", "ASSIGNED", "IN_PROGRESS"],
    "ON_HOLD": ["APPROVED", "ASSIGNED", "IN_PROGRESS", "ON_HOLD"],
    "COMPLETED": ["APPROVED", "ASSIGNED", "IN_PROGRESS", "COMPLETED"],
    "CANCELLED": ["CANCELLED"],
    "CLOSED": ["APPROVED", "ASSIGNED", "IN_PROGRESS", "COMPLETED", "CLOSED"],
}


@pytest.fixture()
def test_settings() -> Settings:
    """Provide isolated test settings without depending on a local .env file."""
    return Settings(
        _env_file=None,
        app_name="Silverline ServiceFlow API (Test)",
        app_env="test",
        debug=False,
        database_url="postgresql+psycopg://test_user:test_pass@localhost:5432/test_db",
        cors_origins=["http://localhost:3000"],
        jwt_secret_key=TEST_JWT_SECRET,
        jwt_algorithm="HS256",
        jwt_access_token_expire_minutes=30,
    )


@pytest.fixture()
def staff_user_repo() -> InMemoryStaffUserRepository:
    """Isolated in-memory staff user repository for unit and API tests."""
    return InMemoryStaffUserRepository()


@pytest.fixture()
def role_repo() -> InMemoryRoleRepository:
    """Isolated in-memory role repository pre-seeded with the three standard roles."""
    return InMemoryRoleRepository(preseed=True)


@pytest.fixture()
def audit_log_repo() -> InMemoryAuditLogRepository:
    """Isolated in-memory append-only audit log repository per test."""
    return InMemoryAuditLogRepository()


@pytest.fixture()
def technician_repo(
    staff_user_repo: InMemoryStaffUserRepository,
) -> InMemoryTechnicianRepository:
    """Isolated in-memory technician repository linked to the test staff user store."""
    return InMemoryTechnicianRepository(user_repo=staff_user_repo)


@pytest.fixture()
def skill_repo(technician_repo: InMemoryTechnicianRepository) -> InMemorySkillRepository:
    """Isolated in-memory skill repository linked to the test technician store."""
    return InMemorySkillRepository(technician_repo=technician_repo)


@pytest.fixture()
def availability_repo() -> InMemoryAvailabilityRepository:
    """Isolated in-memory technician availability repository per test."""
    return InMemoryAvailabilityRepository()


@pytest.fixture()
def appointment_repo() -> InMemoryAppointmentRepository:
    """Isolated in-memory appointment repository per test."""
    return InMemoryAppointmentRepository()


@pytest.fixture()
def job_lookup_gateway() -> InMemoryJobLookupGateway:
    """Isolated in-memory job lookup gateway per test."""
    return InMemoryJobLookupGateway()


@pytest.fixture()
def assignment_repo() -> InMemoryAssignmentRepository:
    """Isolated in-memory technician assignment repository per test."""
    return InMemoryAssignmentRepository()


@pytest.fixture()
def job_gateway() -> InMemoryJobWorkflowGateway:
    """Isolated in-memory job workflow gateway per test."""
    return InMemoryJobWorkflowGateway()


@pytest.fixture()
def assigned_work_repo() -> InMemoryAssignedWorkRepository:
    """Isolated in-memory technician assigned work repository per test."""
    return InMemoryAssignedWorkRepository()


@pytest.fixture()
def payment_repo() -> InMemoryPaymentRepository:
    """Isolated in-memory payment repository per test."""
    return InMemoryPaymentRepository()


@pytest.fixture()
def payment_job_gateway() -> InMemoryPaymentJobGateway:
    """Isolated in-memory payment job gateway per test."""
    return InMemoryPaymentJobGateway()


@pytest.fixture()
def warranty_repo() -> InMemoryWarrantyRepository:
    """Isolated in-memory warranty repository per test."""
    return InMemoryWarrantyRepository()


@pytest.fixture()
def warranty_target_gateway() -> InMemoryWarrantyTargetGateway:
    """Isolated in-memory warranty target gateway per test."""
    return InMemoryWarrantyTargetGateway()


@pytest.fixture()
def token_revocation_store() -> InMemoryTokenRevocationStore:
    """Isolated token revocation store per test."""
    return InMemoryTokenRevocationStore()


@pytest.fixture()
def login_rate_limiter() -> InMemoryLoginRateLimiter:
    """Isolated login rate limiter per test."""
    return InMemoryLoginRateLimiter(max_attempts=20, max_ip_attempts=50, window_seconds=60)


@pytest.fixture()
def failed_login_tracker() -> InMemoryFailedLoginTracker:
    """Isolated account-level failed-login tracker per test."""
    return InMemoryFailedLoginTracker(max_attempts=10, window_seconds=900, lockout_seconds=300)


@pytest.fixture()
def seeded_staff_users(
    staff_user_repo: InMemoryStaffUserRepository,
) -> dict[str, StaffUserRecord]:
    """Create synthetic staff accounts for each of the three approved roles plus an inactive one."""
    password_hash = hash_password(TEST_STAFF_PASSWORD)
    return {
        "manager": staff_user_repo.create(
            full_name="Amal Perera",
            email="manager@silverline.example.com",
            username="manager.user",
            password_hash=password_hash,
            phone="+94770000001",
            roles=[StaffRole.MANAGER],
            is_active=True,
        ),
        "technician": staff_user_repo.create(
            full_name="Kasun Silva",
            email="tech@silverline.example.com",
            username="tech.user",
            password_hash=password_hash,
            phone="+94770000002",
            roles=[StaffRole.TECHNICIAN],
            is_active=True,
        ),
        "front_desk": staff_user_repo.create(
            full_name="Nimali Fernando",
            email="desk@silverline.example.com",
            username="desk.user",
            password_hash=password_hash,
            phone="+94770000003",
            roles=[StaffRole.FRONT_DESK],
            is_active=True,
        ),
        "inactive": staff_user_repo.create(
            full_name="Inactive Staff",
            email="inactive@silverline.example.com",
            username="inactive.user",
            password_hash=password_hash,
            phone=None,
            roles=[StaffRole.TECHNICIAN],
            is_active=False,
        ),
    }


@pytest.fixture()
def client(
    test_settings: Settings,
    staff_user_repo: InMemoryStaffUserRepository,
    role_repo: InMemoryRoleRepository,
    audit_log_repo: InMemoryAuditLogRepository,
    technician_repo: InMemoryTechnicianRepository,
    skill_repo: InMemorySkillRepository,
    availability_repo: InMemoryAvailabilityRepository,
    appointment_repo: InMemoryAppointmentRepository,
    job_lookup_gateway: InMemoryJobLookupGateway,
    assignment_repo: InMemoryAssignmentRepository,
    job_gateway: InMemoryJobWorkflowGateway,
    assigned_work_repo: InMemoryAssignedWorkRepository,
    payment_repo: InMemoryPaymentRepository,
    payment_job_gateway: InMemoryPaymentJobGateway,
    warranty_repo: InMemoryWarrantyRepository,
    warranty_target_gateway: InMemoryWarrantyTargetGateway,
    token_revocation_store: InMemoryTokenRevocationStore,
    login_rate_limiter: InMemoryLoginRateLimiter,
    failed_login_tracker: InMemoryFailedLoginTracker,
) -> Iterator[TestClient]:
    """Return a TestClient bound to a freshly configured FastAPI app."""
    app = create_application(settings=test_settings)
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_staff_user_repository] = lambda: staff_user_repo
    app.dependency_overrides[get_role_repository] = lambda: role_repo
    app.dependency_overrides[get_audit_log_repository] = lambda: audit_log_repo
    app.dependency_overrides[get_technician_repository] = lambda: technician_repo
    app.dependency_overrides[get_skill_repository] = lambda: skill_repo
    app.dependency_overrides[get_availability_repository] = lambda: availability_repo
    app.dependency_overrides[get_appointment_repository] = lambda: appointment_repo
    app.dependency_overrides[get_job_lookup_gateway] = lambda: job_lookup_gateway
    app.dependency_overrides[get_assignment_repository] = lambda: assignment_repo
    app.dependency_overrides[get_job_workflow_gateway] = lambda: job_gateway
    app.dependency_overrides[get_assigned_work_repository] = lambda: assigned_work_repo
    app.dependency_overrides[get_payment_repository] = lambda: payment_repo
    app.dependency_overrides[get_payment_job_gateway] = lambda: payment_job_gateway
    app.dependency_overrides[get_warranty_repository] = lambda: warranty_repo
    app.dependency_overrides[get_warranty_target_gateway] = lambda: warranty_target_gateway
    app.dependency_overrides[get_token_revocation_store_dep] = lambda: token_revocation_store
    app.dependency_overrides[get_login_rate_limiter_dep] = lambda: login_rate_limiter
    app.dependency_overrides[get_failed_login_tracker_dep] = lambda: failed_login_tracker
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


def sign_in(client: TestClient, role: StaffRole) -> None:
    """Act as staff member USER_ID holding one role."""
    user = StaffUserRecord(
        user_id=USER_ID,
        full_name="Test Staff",
        email="staff@silverline.example.com",
        username="test.staff",
        password_hash="unused",
        phone=None,
        is_active=True,
        roles=(role,),
        created_at=datetime.now(UTC),
    )
    client.app.dependency_overrides[get_current_active_user] = lambda: user


def new_customer(client: TestClient, phone: str) -> str:
    """Record a customer and return their ID."""
    body = {"full_name": "Test Customer", "phone_primary": phone}
    response = client.post("/api/v1/customers", json=body)
    assert response.status_code == 201, response.text
    return response.json()["customer_id"]


@pytest.fixture()
def staff(client: TestClient) -> TestClient:
    """Client signed in as front desk staff."""
    sign_in(client, StaffRole.FRONT_DESK)
    return client


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    """Use a throwaway schema so tests never touch existing tables."""
    if os.getenv("RUN_DB_INTEGRATION_TESTS") != "1":
        pytest.skip("Set RUN_DB_INTEGRATION_TESTS=1 to run PostgreSQL 17 tests.")
    url = Settings().database_url
    schema = f"test_{uuid4().hex}"
    admin = create_engine(url)
    with admin.begin() as connection:
        connection.execute(text(f"CREATE SCHEMA {schema}"))
    test_engine = create_engine(url, connect_args={"options": f"-csearch_path={schema}"})
    try:
        Base.metadata.create_all(test_engine)
        with Session(test_engine) as session:
            session.add(
                AppUser(
                    user_id=USER_ID,
                    full_name="Test Staff",
                    email="staff@silverline.example.com",
                    username="test.staff",
                    password_hash="unused",
                )
            )
            session.commit()
        yield test_engine
    finally:
        test_engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        admin.dispose()


@pytest.fixture()
def db_client(staff: TestClient, engine: Engine) -> TestClient:
    """Signed-in client using an empty PostgreSQL schema."""
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE customer CASCADE"))

    def session() -> Iterator[Session]:
        with Session(engine, autoflush=False, expire_on_commit=False) as db:
            yield db

    staff.app.dependency_overrides[get_db_session] = session
    return staff


def change_status(client: TestClient, job_id: str, status: str | None, **fields: object):
    """Send a job status change."""
    return client.patch(f"{JOBS}/{job_id}/status", json={"new_status": status} | fields)


@pytest.fixture()
def manager(db_client: TestClient) -> TestClient:
    """Database client signed in as a manager."""
    sign_in(db_client, StaffRole.MANAGER)
    return db_client


def _add_technician(session: Session, user_id: UUID) -> UUID:
    if session.get(AppUser, user_id) is None:
        name = f"staff.{user_id.int}"
        session.add(
            AppUser(
                user_id=user_id,
                full_name=name,
                email=f"{name}@silverline.example.com",
                username=name,
                password_hash="unused",
            )
        )
        session.flush()
    return session.scalar(
        insert(technician)
        .values(user_id=user_id, employee_code=f"T-{user_id.int}", employment_status="ACTIVE")
        .returning(technician.c.technician_id)
    )


def _remove_technicians(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE technician CASCADE"))
        connection.execute(text("DELETE FROM app_user WHERE user_id <> :id"), {"id": USER_ID})


@pytest.fixture()
def record_work(engine: Engine) -> Iterator[Callable[[str], None]]:
    """Record finished work on a job as another technician."""
    technicians: list[UUID] = []

    def _record(job_id: str) -> None:
        with Session(engine) as session:
            if not technicians:
                technicians.append(_add_technician(session, UUID(int=9)))
            session.execute(
                insert(diagnosis).values(
                    job_id=job_id,
                    technician_id=technicians[0],
                    findings="Cracked display",
                    work_performed="Fitted new display",
                )
            )
            session.commit()

    yield _record
    _remove_technicians(engine)


def prepare_to_close(client: TestClient, job_id: str) -> None:
    """Record a free job's final cost and handover."""
    cost = client.put(f"{JOBS}/{job_id}/final-cost", json={"final_cost": 0})
    assert cost.status_code == 200, cost.text
    body = {"received_by_name": "Test Customer", "outcome": "RESOLVED"}
    handover = client.post(f"{JOBS}/{job_id}/handover", json=body)
    assert handover.status_code == 201, handover.text


@pytest.fixture()
def new_job(manager: TestClient, record_work: Callable[[str], None]) -> Callable[..., str]:
    """Create a job and move it to a status.

    Started jobs can be completed and completed jobs can be closed, unless ``ready`` is false.
    """
    customer_id = new_customer(manager, "0770000001")

    def _create(status: str = "CREATED", ready: bool = True) -> str:
        body = {
            "customer_id": customer_id,
            "service_category": "MOBILE_REPAIR",
            "request_channel": "WALK_IN",
            "reported_issue": "Cracked screen",
        }
        request_id = manager.post(REQUESTS, json=body).json()["request_id"]
        job = {"job_type": "MOBILE_REPAIR", "service_mode": "IN_STORE"}
        response = manager.post(f"{REQUESTS}/{request_id}/jobs", json=job)
        assert response.status_code == 201, response.text
        job_id = response.json()["job_id"]
        for step in JOB_STATUS_PATHS[status]:
            if step == "COMPLETED" and not ready:
                record_work(job_id)
            assert change_status(manager, job_id, step).status_code == 200
            if step == "IN_PROGRESS" and ready:
                record_work(job_id)
            if step == "COMPLETED" and ready:
                prepare_to_close(manager, job_id)
        return job_id

    return _create


@pytest.fixture()
def assign(engine: Engine) -> Iterator[Callable[..., str]]:
    """Assign a job to a user's technician profile. M5 owns the assignment API."""

    def _assign(job_id: str, status: str = "ACTIVE", user_id: UUID = USER_ID) -> str:
        with Session(engine) as session:
            technician_id = _add_technician(session, user_id)
            session.execute(
                insert(technician_assignment).values(
                    job_id=job_id,
                    technician_id=technician_id,
                    assigned_by_user_id=USER_ID,
                    assignment_role="PRIMARY",
                    assignment_status=status,
                )
            )
            session.commit()
        return str(technician_id)

    yield _assign
    _remove_technicians(engine)
