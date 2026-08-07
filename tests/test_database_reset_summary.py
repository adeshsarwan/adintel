from __future__ import annotations

import json
import sys
from contextlib import contextmanager

import pytest

from app.commands import cli
from app.db import reset as reset_module
from app.db import summary as summary_module
from app.db import validation as validation_module
from app.publishing import full_clean as full_clean_module


class FakeResult:
    def __init__(self, row):
        self.row = row

    def fetchone(self):
        return self.row


class FakeCursor:
    def __init__(self, table_names):
        self.table_names = table_names
        self.rows = []
        self.statements = []

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def execute(self, sql):
        self.statements.append(sql)
        if "FROM pg_tables" in sql:
            self.rows = [{"tablename": name} for name in self.table_names]
        else:
            self.rows = []
        return self

    def fetchall(self):
        return self.rows


class FakeResetConnection:
    def __init__(self, table_names):
        self.cursor_obj = FakeCursor(table_names)
        self.commits = 0

    def cursor(self):
        return self.cursor_obj

    def commit(self):
        self.commits += 1


class EmptyValidationConnection:
    def execute(self, sql):
        if sql == validation_module.COUNTS_SQL:
            return FakeResult(
                {
                    "advertisers": 0,
                    "scans": 0,
                    "creatives": 0,
                    "landings": 0,
                    "landing_content": 0,
                    "stories": 0,
                    "topics": 0,
                    "campaigns": 0,
                    "assets": 0,
                    "publications": 0,
                }
            )
        return FakeResult({"n": 0})


def test_reset_command_calls_reset_with_confirmation(monkeypatch, capsys):
    called = []

    def fake_reset():
        called.append(True)
        return {"reset": True, "tables_truncated": [], "migration_history_preserved": True}

    monkeypatch.setattr(cli, "reset_data", fake_reset)
    monkeypatch.setattr(sys, "argv", ["main.py", "reset-data", "--yes"])

    cli.main()

    output = json.loads(capsys.readouterr().out)
    assert called == [True]
    assert output["reset"] is True


def test_reset_command_with_purge_uses_explicit_full_clean(monkeypatch, capsys):
    called = []

    def fake_reset_with_purge():
        called.append(True)
        return {"reset": True, "vexulor_purged": True}

    monkeypatch.setattr(cli, "reset_data_with_vexulor_purge", fake_reset_with_purge)
    monkeypatch.setattr(sys, "argv", ["main.py", "reset-data", "--yes", "--purge-vexulor"])

    cli.main()

    output = json.loads(capsys.readouterr().out)
    assert called == [True]
    assert output["vexulor_purged"] is True


def test_reset_command_requires_confirmation(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["main.py", "reset-data"])

    with pytest.raises(SystemExit, match="--yes"):
        cli.main()


def test_runtime_table_discovery_preserves_migrations_and_configuration():
    tables = reset_module.ordered_runtime_tables(
        [
            "pi_v2_schema_migrations",
            "pi_v2_settings",
            "pi_v2_landing_content",
            "pi_v2_cache_entries",
            "pi_v2_download_jobs",
            "pi_v2_advertisers",
            "unrelated_table",
        ]
    )

    assert "pi_v2_schema_migrations" not in tables
    assert "pi_v2_settings" not in tables
    assert "unrelated_table" not in tables
    assert "pi_v2_landing_content" in tables
    assert tables[-2:] == ["pi_v2_cache_entries", "pi_v2_download_jobs"]


def test_reset_data_truncates_runtime_tables_and_is_idempotent(monkeypatch):
    conn = FakeResetConnection(
        [
            "pi_v2_schema_migrations",
            "pi_v2_config",
            "pi_v2_landing_content",
            "pi_v2_story_publications",
            "pi_v2_scan_runs",
            "pi_v2_advertisers",
            "pi_v2_download_jobs",
        ]
    )

    @contextmanager
    def fake_connect():
        yield conn

    monkeypatch.setattr(reset_module, "connect", fake_connect)

    first = reset_module.reset_data()
    second = reset_module.reset_data()

    truncate_statements = [
        statement for statement in conn.cursor_obj.statements if statement.startswith("TRUNCATE TABLE")
    ]
    assert first["tables_truncated"] == second["tables_truncated"]
    assert conn.commits == 2
    assert len(truncate_statements) == 2
    assert "RESTART IDENTITY CASCADE" in truncate_statements[0]
    assert '"pi_v2_landing_content"' in truncate_statements[0]
    assert '"pi_v2_story_publications"' in truncate_statements[0]
    assert '"pi_v2_download_jobs"' in truncate_statements[0]
    assert '"pi_v2_schema_migrations"' not in truncate_statements[0]
    assert '"pi_v2_config"' not in truncate_statements[0]


def test_empty_validation_succeeds(monkeypatch):
    @contextmanager
    def fake_connect():
        yield EmptyValidationConnection()

    monkeypatch.setattr(validation_module, "connect", fake_connect)

    result = validation_module.validate()

    assert result["ok"] is True
    assert all(value == 0 for value in result["checks"].values())
    assert all(value == 0 for value in result["counts"].values())


def test_validation_checks_use_explicit_join_predicates():
    assert all("USING(" not in sql for sql in validation_module.CHECKS.values())


def test_database_summary_reports_no_orphan_rows_for_empty_database():
    checks = {name: 0 for name in validation_module.CHECKS}
    summary = {
        "ok": True,
        "counts": {label: 0 for label, _table in summary_module.SUMMARY_TABLES},
        "checks": checks,
        "orphan_rows": {name: checks[name] for name in summary_module.ORPHAN_CHECK_NAMES},
    }

    output = summary_module.format_database_summary(summary)

    assert "Advertisers ............ 0" in output
    assert "Campaigns .............. 0" in output
    assert "Topics ................. 0" in output
    assert "Landing Pages .......... 0" in output
    assert "Stories ................ 0" in output
    assert "Publications ........... 0" in output
    assert "Gallery Assets ......... 0" in output
    assert "No orphan rows." in output
    assert "Orphan rows detected:" not in output


def test_full_clean_collects_known_publication_urls_before_reset(monkeypatch):
    calls = []
    publisher = DummyPurgePublisher()
    verifier = DummyPurgeVerifier()

    monkeypatch.setattr(full_clean_module, "known_published_story_urls", lambda: ["https://vexulor.site/stories/old/"])
    monkeypatch.setattr(full_clean_module, "reset_data", lambda: calls.append("reset") or {"reset": True})
    monkeypatch.setattr(
        full_clean_module,
        "purge_vexulor_public_output",
        lambda **kwargs: calls.append(("purge", kwargs["known_story_urls"])) or {"verification": {"ok": True}},
    )

    result = full_clean_module.reset_data_with_vexulor_purge(
        site_repo="/tmp/fake-vexulor",
        base_url="https://vexulor.site",
        publisher=publisher,
        verifier=verifier,
    )

    assert publisher.prepared is True
    assert calls == ["reset", ("purge", ["https://vexulor.site/stories/old/"])]
    assert result["known_story_urls"] == ["https://vexulor.site/stories/old/"]


def test_full_clean_aborts_before_reset_when_site_repo_is_dirty(monkeypatch):
    publisher = DummyPurgePublisher(fail_prepare=True)
    reset_called = []

    monkeypatch.setattr(full_clean_module, "known_published_story_urls", lambda: ["https://vexulor.site/stories/old/"])
    monkeypatch.setattr(full_clean_module, "reset_data", lambda: reset_called.append(True) or {"reset": True})

    with pytest.raises(RuntimeError, match="dirty"):
        full_clean_module.reset_data_with_vexulor_purge(
            site_repo="/tmp/fake-vexulor",
            base_url="https://vexulor.site",
            publisher=publisher,
            verifier=DummyPurgeVerifier(),
        )

    assert reset_called == []


class DummyPurgePublisher:
    def __init__(self, *, fail_prepare=False):
        self.fail_prepare = fail_prepare
        self.prepared = False

    def prepare(self):
        if self.fail_prepare:
            raise RuntimeError("dirty")
        self.prepared = True


class DummyPurgeVerifier:
    def verify_empty_site(self, base_url, story_urls):
        return {"ok": True, "homepage": {"ok": True}, "story_urls_checked": len(story_urls)}


def test_database_summary_surfaces_orphan_records():
    checks = {name: 0 for name in validation_module.CHECKS}
    checks["orphan_landing_content"] = 3
    summary = {
        "ok": False,
        "counts": {label: 0 for label, _table in summary_module.SUMMARY_TABLES},
        "checks": checks,
        "orphan_rows": {name: checks[name] for name in summary_module.ORPHAN_CHECK_NAMES},
    }

    output = summary_module.format_database_summary(summary)

    assert "Orphan rows detected:" in output
    assert "orphan_landing_content: 3" in output
