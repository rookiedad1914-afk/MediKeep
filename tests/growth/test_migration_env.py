from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

ROOT = Path(__file__).resolve().parents[2]
GROWTH_REVISION = "9b1c0d7e2f41"


def _dir(ini: str, location: str) -> ScriptDirectory:
    config = Config(str(ROOT / ini))
    config.set_main_option("script_location", str(ROOT / location))
    return ScriptDirectory.from_config(config)


def test_upstream_chain_has_no_growth_revision():
    scripts = _dir("alembic/alembic.ini", "alembic/migrations")
    assert scripts.get_heads() == ["e3a7c5b21d84"]
    assert GROWTH_REVISION not in {s.revision for s in scripts.walk_revisions()}
    assert len(scripts.get_heads()) == 1


def test_growth_environment_single_head_own_version_table():
    scripts = _dir("alembic_growth/alembic.ini", "alembic_growth")
    assert scripts.get_heads() == [GROWTH_REVISION]
    rev = scripts.get_revision(GROWTH_REVISION)
    assert rev.down_revision is None
    assert rev.branch_labels in (None, set(), frozenset())
    env = (ROOT / "alembic_growth" / "env.py").read_text()
    assert env.count('version_table=VERSION_TABLE') == 2
    assert 'VERSION_TABLE = "alembic_version_growth"' in env
