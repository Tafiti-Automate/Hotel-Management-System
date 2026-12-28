"""Regression coverage for upgrades to already-migrated AXIS databases."""
import importlib
from unittest.mock import patch

from django.db import connection
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.recorder import MigrationRecorder


def test_initial_front_office_dependencies_are_frozen():
    for app in ("front_office_billing", "front_office_booking"):
        migration = importlib.import_module(f"apps.{app}.migrations.0001_initial")
        assert migration.Migration.dependencies == [
            ("hospitality", "0037_propertyguest_nationality"),
        ]


def test_axis_migrations_never_depend_on_a_moving_leaf():
    loader = MigrationLoader(None)
    for migration in loader.disk_migrations.values():
        assert all(name != "__latest__" for _, name in migration.dependencies), (
            f"{migration.app_label}.{migration.name} must pin its dependencies"
        )


def test_existing_front_office_history_allows_fb_and_till_upgrade():
    """A database from before the F&B and till releases already has both FO apps."""
    loader = MigrationLoader(None)
    prior_targets = {
        "hospitality": ("hospitality", "0037_propertyguest_nationality"),
        "sales": ("sales", "0008_retail_cash_cent_constraint"),
    }
    applied = set()
    for leaf in loader.graph.leaf_nodes():
        if leaf[0] in prior_targets:
            leaf = prior_targets[leaf[0]]
        applied.update(loader.graph.forwards_plan(leaf))

    # Recreate the actual old history, not one synthesized by the new
    # dependency (which would incorrectly include 0038 via __latest__).
    applied.discard(("hospitality", "0038_fb_presentation"))
    applied.discard(("sales", "0009_retail_trading_hours_and_reconciliation"))
    assert ("front_office_billing", "0001_initial") in applied
    assert ("front_office_booking", "0001_initial") in applied
    assert ("hospitality", "0037_propertyguest_nationality") in applied

    # No access to a real database or alteration of migration records.
    with patch.object(MigrationRecorder, "applied_migrations", return_value=dict.fromkeys(applied)):
        loader.check_consistent_history(connection)
