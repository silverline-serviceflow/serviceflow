"""Tests for the SQLAlchemy parts catalogue repository."""

import uuid
from collections.abc import Iterator
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.exceptions import ConflictError
from app.db.base import Base
from app.models import domain  # noqa: F401
from app.repositories.parts import SqlAlchemyPartRepository


@pytest.fixture()
def db_session() -> Iterator[Session]:
    """Create an isolated SQLite database for parts repository tests."""
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def register_sqlite_functions(dbapi_connection, _connection_record):
        dbapi_connection.create_function(
            "gen_random_uuid",
            0,
            lambda: uuid.uuid4().hex,
        )

    Base.metadata.create_all(engine)

    factory = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )

    try:
        with factory() as session:
            yield session
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture()
def part_repo(db_session: Session) -> SqlAlchemyPartRepository:
    """Provide a parts repository for each test."""
    return SqlAlchemyPartRepository(db_session)


class TestPartsRepository:
    def test_create_part(self, part_repo: SqlAlchemyPartRepository) -> None:
        created = part_repo.create(
            sku="BRK-001",
            part_name="Brake Pad",
            description="Front brake pad",
            unit_of_measure="PCS",
            reorder_level=Decimal("5.000"),
        )

        assert created.sku == "BRK-001"
        assert created.part_name == "Brake Pad"
        assert created.description == "Front brake pad"
        assert created.unit_of_measure == "PCS"
        assert created.reorder_level == Decimal("5.000")
        assert created.is_active is True
        assert created.part_id is not None

    def test_get_part_by_id(self, part_repo: SqlAlchemyPartRepository) -> None:
        created = part_repo.create(
            sku="BRK-002",
            part_name="Brake Disc",
            unit_of_measure="PCS",
            reorder_level=Decimal("2.000"),
        )

        found = part_repo.get_by_id(created.part_id)

        assert found is not None
        assert found.part_id == created.part_id
        assert found.sku == "BRK-002"

    def test_get_part_by_sku(self, part_repo: SqlAlchemyPartRepository) -> None:
        part_repo.create(
            sku="BRK-003",
            part_name="Brake Cable",
            unit_of_measure="PCS",
            reorder_level=Decimal("3.000"),
        )

        found = part_repo.get_by_sku("brk-003")

        assert found is not None
        assert found.sku == "BRK-003"
        assert found.part_name == "Brake Cable"

    def test_update_part(self, part_repo: SqlAlchemyPartRepository) -> None:
        created = part_repo.create(
            sku="BRK-004",
            part_name="Brake Shoe",
            unit_of_measure="PCS",
            reorder_level=Decimal("4.000"),
        )

        updated = part_repo.update(
            created.part_id,
            {
                "part_name": "Front Brake Shoe",
                "reorder_level": Decimal("6.000"),
            },
        )

        assert updated.part_id == created.part_id
        assert updated.part_name == "Front Brake Shoe"
        assert updated.reorder_level == Decimal("6.000")

    def test_list_parts_with_search_and_active_filter(
        self,
        part_repo: SqlAlchemyPartRepository,
    ) -> None:
        active_part = part_repo.create(
            sku="BRK-005",
            part_name="Brake Pad",
            unit_of_measure="PCS",
            reorder_level=Decimal("5.000"),
        )

        inactive_part = part_repo.create(
            sku="BRK-006",
            part_name="Brake Disc",
            unit_of_measure="PCS",
            reorder_level=Decimal("2.000"),
        )

        part_repo.update(inactive_part.part_id, {"is_active": False})

        active_results = part_repo.list_parts(search="Brake", is_active=True)
        inactive_results = part_repo.list_parts(search="Brake", is_active=False)

        assert len(active_results) == 1
        assert active_results[0].part_id == active_part.part_id

        assert len(inactive_results) == 1
        assert inactive_results[0].part_id == inactive_part.part_id

    def test_duplicate_sku_is_rejected(
        self,
        part_repo: SqlAlchemyPartRepository,
    ) -> None:
        part_repo.create(
            sku="BRK-007",
            part_name="Brake Pad",
            unit_of_measure="PCS",
            reorder_level=Decimal("5.000"),
        )

        with pytest.raises(ConflictError) as exc_info:
            part_repo.create(
                sku="BRK-007",
                part_name="Another Brake Pad",
                unit_of_measure="PCS",
                reorder_level=Decimal("3.000"),
            )

        assert exc_info.value.code == "DUPLICATE_PART_SKU"

    def test_duplicate_sku_is_rejected_on_update(
        self,
        part_repo: SqlAlchemyPartRepository,
    ) -> None:
        first_part = part_repo.create(
            sku="BRK-008",
            part_name="Brake Pad",
            unit_of_measure="PCS",
            reorder_level=Decimal("5.000"),
        )

        second_part = part_repo.create(
            sku="BRK-009",
            part_name="Brake Disc",
            unit_of_measure="PCS",
            reorder_level=Decimal("3.000"),
        )

        with pytest.raises(ConflictError) as exc_info:
            part_repo.update(
                second_part.part_id,
                {"sku": first_part.sku},
            )

        assert exc_info.value.code == "DUPLICATE_PART_SKU"
