import math
import pytest

from app.services.hydro_engine import HydroEngine
from app.services.risk_engine import RiskEngine


def test_risk_engine_levels_and_bounds():
    low = RiskEngine.calculate_segment_risk(20.0, 0.0)
    assert low == {"score": 12.0, "level": "NORMAL", "status": "NORMAL", "multiplier": 1.0}

    med = RiskEngine.calculate_segment_risk(50.0, 50.0)
    assert med["level"] == "ATENCAO"
    assert med["multiplier"] == 5.0

    high = RiskEngine.calculate_segment_risk(80.0, 100.0)
    assert high == {"score": 96.0, "level": "CRITICO", "status": "BLOQUEADO", "multiplier": 1000.0}

    negative_rain = RiskEngine.calculate_segment_risk(80.0, -50.0)
    assert negative_rain == RiskEngine.calculate_segment_risk(80.0, 0.0)


def test_risk_engine_rejects_non_finite_inputs():
    with pytest.raises(ValueError):
        RiskEngine.calculate_segment_risk(80.0, math.nan)

    with pytest.raises(ValueError):
        RiskEngine.calculate_segment_risk(math.inf, 10.0)


def test_hydro_engine_conversion_and_validation():
    engine = HydroEngine()
    assert engine.convert_dbz_to_mmh(10.0) == 0.0
    assert engine.convert_dbz_to_mmh(40.0) > 0.0

    with pytest.raises(ValueError):
        engine.convert_dbz_to_mmh(math.nan)

    with pytest.raises(ValueError):
        engine.convert_dbz_to_mmh(math.inf)
