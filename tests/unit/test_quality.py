import pytest

from retail_devops.quality import PipelineMetrics, drop_rate, evaluate


def m(bronze=100, silver=98, gold=5, neg=0):
    return PipelineMetrics(bronze, silver, gold, neg)


def test_pass_when_healthy():
    assert evaluate(m()) == []


def test_drop_rate():
    assert drop_rate(m(bronze=100, silver=90)) == pytest.approx(0.10)
    assert drop_rate(m(bronze=0, silver=0)) == 0.0


def test_fail_on_high_drop_rate():
    failures = evaluate(m(silver=80), max_drop_rate=0.05)
    assert any("Drop rate" in f for f in failures)


def test_fail_on_empty_layers():
    assert len(evaluate(m(bronze=0, silver=0, gold=0))) == 2


def test_fail_on_negative_revenue():
    assert evaluate(m(neg=1))


def test_invalid_threshold():
    with pytest.raises(ValueError):
        evaluate(m(), max_drop_rate=1.5)


def test_good_then_bad_file_fails_gate():
    # Staging nhận orders_sample.csv (10 tốt) rồi orders_bad.csv (6 tốt + 4 lỗi)
    # -> bronze 20, silver 16 -> drop 20% > 5%
    failures = evaluate(m(bronze=20, silver=16, gold=6))
    assert any("20.00%" in f for f in failures)
