"""Restore missing staff roles without changing existing IDs or user assignments."""

from app.core.rbac import load_standard_roles, seed_standard_roles
from app.db.session import get_session_factory
from app.repositories.sqlalchemy_security import SqlAlchemyRoleRepository


def main() -> None:
    with get_session_factory()() as session:
        repository = SqlAlchemyRoleRepository(session)
        seed_standard_roles(repository)
        roles = load_standard_roles(repository)
        print("Verified roles", ", ".join(sorted(roles)))


if __name__ == "__main__":
    main()
