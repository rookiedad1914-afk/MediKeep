from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

ROOT = Path(__file__).resolve().parents[2]
GROWTH_BASE = "9b1c0d7e2f41"
GROWTH_HEAD = "c4d2e8a1f357"  # growth_height (Ruling R9)


def _dir(ini: str, location: str) -> ScriptDirectory:
    config = Config(str(ROOT / ini))
    config.set_main_option("script_location", str(ROOT / location))
    return ScriptDirectory.from_config(config)


def _growth_revisions() -> set[str]:
    scripts = _dir("alembic_growth/alembic.ini", "alembic_growth")
    return {s.revision for s in scripts.walk_revisions()}


def test_upstream_chain_has_no_growth_revision():
    # No hash pinned: upstream adds migrations; we only require a single head
    # and that none of ours leaked into its chain.
    scripts = _dir("alembic/alembic.ini", "alembic/migrations")
    assert len(scripts.get_heads()) == 1
    upstream = {s.revision for s in scripts.walk_revisions()}
    growth = _growth_revisions()
    assert growth >= {GROWTH_BASE, GROWTH_HEAD}
    assert not (growth & upstream)


def test_growth_environment_single_head_own_version_table():
    scripts = _dir("alembic_growth/alembic.ini", "alembic_growth")
    assert scripts.get_heads() == [GROWTH_HEAD]
    base = scripts.get_revision(GROWTH_BASE)
    assert base.down_revision is None
    assert base.branch_labels in (None, set(), frozenset())
    assert scripts.get_revision(GROWTH_HEAD).down_revision == GROWTH_BASE
    env = (ROOT / "alembic_growth" / "env.py").read_text()
    assert env.count('version_table=VERSION_TABLE') == 2
    assert 'VERSION_TABLE = "alembic_version_growth"' in env


def test_growth_height_migration_creates_table(tmp_path, monkeypatch):
    """Run the growth env against a scratch SQLite DB with upstream-like parents."""
    import sqlalchemy as sa
    from alembic import command

    from app.core.config import settings

    url = f"sqlite:///{(tmp_path / 'g.db').as_posix()}"
    eng = sa.create_engine(url)
    with eng.begin() as c:
        c.execute(sa.text("CREATE TABLE patients (id INTEGER PRIMARY KEY)"))
        c.execute(sa.text("CREATE TABLE vitals (id INTEGER PRIMARY KEY)"))
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    # No ini file: env.py would otherwise run fileConfig() and reset app logging.
    cfg = Config()
    cfg.set_main_option("script_location", str(ROOT / "alembic_growth"))
    command.upgrade(cfg, "head")
    insp = sa.inspect(eng)
    assert {"growth_profile", "growth_measurement", "growth_height"} <= set(
        insp.get_table_names()
    )
    cols = {c["name"] for c in insp.get_columns("growth_height")}
    assert cols == {"id", "patient_id", "measured_on", "height_cm", "vitals_id", "created_at"}
    fks = {fk["referred_table"]: fk for fk in insp.get_foreign_keys("growth_height")}
    assert fks["patients"]["options"].get("ondelete") == "CASCADE"
    assert fks["vitals"]["options"].get("ondelete") == "SET NULL"
    with eng.connect() as c:
        assert c.execute(sa.text("SELECT version_num FROM alembic_version_growth")).scalar() == GROWTH_HEAD
    command.downgrade(cfg, GROWTH_BASE)
    assert "growth_height" not in sa.inspect(eng).get_table_names()
    eng.dispose()
