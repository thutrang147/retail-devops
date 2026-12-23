import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

spec = importlib.util.spec_from_file_location(
    "reset_staging", Path(__file__).resolve().parents[2] / "scripts/reset_staging.py"
)
reset = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reset)


def clients(*names):
    s3, files = Mock(), Mock()
    keys = [reset.PREFIX + name for name in names] + ["orders/prod/run_99_bad.csv"]
    s3.get_paginator.return_value.paginate.return_value = [
        {}, {"Contents": [{"Key": key} for key in keys]}
    ]
    files.list_directory_contents.return_value = [
        SimpleNamespace(name=name, is_directory=False) for name in names
    ]
    return s3, files


def test_preview_never_deletes():
    s3, files = clients("run_1_good.csv", "run_2_bad.csv")
    reset.clean(s3, files)
    s3.delete_object.assert_not_called()
    files.delete.assert_not_called()


def test_apply_only_removes_cd_bad_samples():
    s3, files = clients("run_1_good.csv", "run_2_bad.csv", "nested/run_3_bad.csv", "other_bad.csv")
    reset.clean(s3, files, apply=True)
    s3.delete_object.assert_called_once_with(Bucket=reset.BUCKET, Key="orders/staging/run_2_bad.csv")
    files.delete.assert_called_once_with("/Volumes/workspace/retail_landing/orders_raw/staging/run_2_bad.csv")


def test_missing_good_sample_blocks_deletion():
    s3, files = clients("run_2_bad.csv")
    with pytest.raises(SystemExit, match="No good"):
        reset.clean(s3, files, apply=True)
    s3.delete_object.assert_not_called()
    files.delete.assert_not_called()
