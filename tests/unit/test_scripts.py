"""Test 2 script chạy trên GitHub runner bằng client giả (không gọi AWS/Databricks thật)."""
import importlib.util
import io
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytest.importorskip("boto3")
pytest.importorskip("databricks.sdk")


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ----------------------------------------------------------------- fakes
class FakeS3:
    def __init__(self, objects):
        self.objects = dict(objects)  # key -> bytes

    def get_paginator(self, _name):
        objs = self.objects

        class P:
            def paginate(self, Bucket, Prefix):
                yield {"Contents": [{"Key": k, "Size": len(v)} for k, v in objs.items() if k.startswith(Prefix)]}

        return P()

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.objects[Key])}

    def put_object(self, Bucket, Key, Body):
        self.objects[Key] = Body


class FakeFiles:
    def __init__(self):
        self.store, self.dirs = {}, set()

    def create_directory(self, path):
        self.dirs.add(path)

    def list_directory_contents(self, path):
        for p in self.store:
            if p.rsplit("/", 1)[0] == path:
                yield SimpleNamespace(name=p.rsplit("/", 1)[1], path=p, is_directory=False)

    def upload(self, path, contents, overwrite=None):
        assert path not in self.store or overwrite
        self.store[path] = contents.read()


# ----------------------------------------------------------------- sync
def test_sync_copies_new_and_skips_existing(monkeypatch, capsys):
    mod = load("sync_s3_to_volume")
    s3 = FakeS3({
        "orders/staging/": b"",
        "orders/staging/a.csv": b"x",
        "orders/staging/b.CSV": b"y",
        "orders/staging/notes.txt": b"z",
        "orders/staging/sub/c.csv": b"w",
        "orders/prod/p.csv": b"p",
    })
    files = FakeFiles()
    monkeypatch.setattr(mod.boto3, "client", lambda _s: s3)
    monkeypatch.setattr(mod, "WorkspaceClient", lambda: SimpleNamespace(files=files))
    monkeypatch.setattr(sys, "argv", ["x", "--bucket", "b", "--env", "staging"])

    assert mod.main() == 0
    root = "/Volumes/workspace/retail_landing/orders_raw/staging"
    assert set(files.store) == {f"{root}/a.csv", f"{root}/b.CSV"}
    assert root in files.dirs

    # chạy lần 2: idempotent
    assert mod.main() == 0
    assert "copied=0 skipped=2" in capsys.readouterr().out


# ----------------------------------------------------------------- export
def test_export_writes_csv_to_s3(monkeypatch):
    mod = load("export_gold_to_s3")
    from databricks.sdk.service.sql import StatementState

    states = iter([StatementState.RUNNING, StatementState.SUCCEEDED])

    def resp(state):
        return SimpleNamespace(
            statement_id="s1",
            status=SimpleNamespace(state=state),
            manifest=SimpleNamespace(schema=SimpleNamespace(columns=[
                SimpleNamespace(name="order_date"), SimpleNamespace(name="orders"),
                SimpleNamespace(name="revenue")])),
            result=SimpleNamespace(data_array=[["2026-12-01", "2", "195.50"]]),
        )

    executed = {}
    w = SimpleNamespace(
        warehouses=SimpleNamespace(list=lambda: [SimpleNamespace(id="wh1", name="Starter")]),
        statement_execution=SimpleNamespace(
            execute_statement=lambda **kw: executed.update(kw) or resp(StatementState.PENDING),
            get_statement=lambda _id: resp(next(states)),
        ),
    )
    s3 = FakeS3({})
    monkeypatch.setattr(mod.boto3, "client", lambda _s: s3)
    monkeypatch.setattr(mod, "WorkspaceClient", lambda: w)
    monkeypatch.setattr(mod.time, "sleep", lambda _s: None)
    monkeypatch.setattr(sys, "argv", ["x", "--bucket", "b", "--env", "staging"])

    assert mod.main() == 0
    assert "workspace.retail_stg.gold_daily_sales" in executed["statement"]
    assert executed["warehouse_id"] == "wh1"
    body = s3.objects["staging/gold_daily_sales/current/gold_daily_sales.csv"].decode()
    assert body == "order_date,orders,revenue\n2026-12-01,2,195.50\n"
    assert any(k.startswith("staging/gold_daily_sales/history/dt=") for k in s3.objects)


def test_export_fails_on_failed_statement(monkeypatch):
    mod = load("export_gold_to_s3")
    from databricks.sdk.service.sql import StatementState

    w = SimpleNamespace(
        warehouses=SimpleNamespace(list=lambda: [SimpleNamespace(id="wh1", name="Starter")]),
        statement_execution=SimpleNamespace(
            execute_statement=lambda **kw: SimpleNamespace(
                statement_id="s", status=SimpleNamespace(state=StatementState.FAILED, error="boom")),
            get_statement=None,
        ),
    )
    monkeypatch.setattr(mod.boto3, "client", lambda _s: FakeS3({}))
    monkeypatch.setattr(mod, "WorkspaceClient", lambda: w)
    monkeypatch.setattr(sys, "argv", ["x", "--bucket", "b", "--env", "prod"])
    with pytest.raises(SystemExit):
        mod.main()
