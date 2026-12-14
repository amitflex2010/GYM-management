from alembic import command
from sqlalchemy import inspect


def test_models_match_migrations(database, alembic_config):
    # Fails if a model changed without a migration. (Does not compare CHECK constraints;
    # those are covered by test_tenant_constraints.)
    command.check(alembic_config)


def test_migrations_downgrade_and_upgrade_again(database, alembic_config):
    try:
        command.downgrade(alembic_config, "base")
        assert set(inspect(database).get_table_names()) == {"alembic_version"}
    finally:
        command.upgrade(alembic_config, "head")
    assert {"tenants", "branches"} <= set(inspect(database).get_table_names())
