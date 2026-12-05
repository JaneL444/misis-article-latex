import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "code"))
import pytest
from oltp_criterion import wilson_lower, evaluate, z_for


def test_z_values():
    assert z_for(0.95, True) == pytest.approx(1.95996, abs=1e-4)
    assert z_for(0.95, False) == pytest.approx(1.64485, abs=1e-4)


def test_wilson_known_value():
    # 920 из 1000, z=1.96: нижняя граница ~0.9013
    assert wilson_lower(920, 1000, 1.96) == pytest.approx(0.9013, abs=1e-3)


def test_wilson_bounds():
    assert 0 <= wilson_lower(0, 50, 1.645) < 0.1
    assert wilson_lower(50, 50, 1.645) < 1.0


def test_decision_needs_guarantees():
    lat = [10] * 1000
    assert evaluate(lat, T=50, p_req=0.95, A=1).compliant == 1
    assert evaluate(lat, T=50, p_req=0.95, A=0).compliant == 0


def test_decision_fails_below_threshold():
    lat = [10] * 900 + [100] * 100
    assert evaluate(lat, T=50, p_req=0.95, A=1).compliant == 0


def test_bad_input():
    with pytest.raises(ValueError):
        evaluate([], 50, 0.95, 1)
    with pytest.raises(ValueError):
        evaluate([-1.0], 50, 0.95, 1)
