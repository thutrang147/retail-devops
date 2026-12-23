import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load():
    spec = importlib.util.spec_from_file_location("preflight", ROOT / "scripts" / "preflight.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_preflight_detects_placeholder_or_accepts_valid(tmp_path, monkeypatch):
    m = load()
    for f in ("src/pipelines/orders_pipeline.py", "src/jobs/validate_gold.py", ".github/workflows/cd.yml",
              ".github/actions/setup-env/action.yml", "scripts/setup_landing.sql"):
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_text("x")
    monkeypatch.setattr(m, "ROOT", tmp_path)
    (tmp_path / "databricks.yml").write_text("workspace:\n  host: https://REPLACE-ME.cloud.databricks.com\n")
    assert m.main() == 1
    (tmp_path / "databricks.yml").write_text("workspace:\n  host: https://dbc-a1b2.cloud.databricks.com/\n")
    assert m.main() == 1
    (tmp_path / "databricks.yml").write_text("workspace:\n  host: https://dbc-a1b2-c3.cloud.databricks.com\n")
    assert m.main() == 0
