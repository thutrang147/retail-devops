def test_ci_failure_demo():
    expected_revenue = 1000
    actual_revenue = 900

    assert actual_revenue == expected_revenue, "Revenue mismatch"
