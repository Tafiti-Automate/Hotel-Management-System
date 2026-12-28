"""An already-installed front office must accept later hospitality migrations."""
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.recorder import MigrationRecorder


def test_front_office_initial_migrations_have_stable_hospitality_dependencies():
    loader = MigrationLoader(None)
    previous_leaf = ("hospitality", "0037_propertyguest_nationality")
    fb_presentation = ("hospitality", "0038_fb_presentation")
    for app in ("front_office_booking", "front_office_billing"):
        key = (app, "0001_initial")
        assert previous_leaf in loader.disk_migrations[key].dependencies
        assert fb_presentation not in loader.graph.forwards_plan(key)


def test_upgrade_with_front_office_already_applied_and_fb_pending(monkeypatch):
    loader = MigrationLoader(None)
    applied = set()
    for app in ("front_office_booking", "front_office_billing"):
        applied.update(loader.graph.forwards_plan((app, "0001_initial")))
    # Reproduce an installation upgraded from the front-office release to
    # the F&B presentation release, with the F&B schema still pending.
    applied.discard(("hospitality", "0038_fb_presentation"))
    monkeypatch.setattr(
        MigrationRecorder, "applied_migrations",
        lambda self: {key: None for key in applied},
    )
    loader.check_consistent_history(None)


def test_application_migrations_do_not_depend_on_moving_latest_leaf():
    loader = MigrationLoader(None)
    for key, migration in loader.disk_migrations.items():
        if migration.__module__.startswith("apps."):
            assert all(name != "__latest__" for _, name in migration.dependencies), key
