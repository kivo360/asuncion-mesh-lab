import pytest

from rf_engine.environment import (
    gaseous_attenuation_db_per_km,
    rain_attenuation_db,
    rain_coefficients,
    urban_clutter_loss_db,
    vegetation_loss_db,
)


def test_rain_monotonic_in_rate_and_distance():
    base = rain_attenuation_db(5.8, 2.0, 40.0)
    assert rain_attenuation_db(5.8, 2.0, 60.0) > base
    assert rain_attenuation_db(5.8, 5.0, 40.0) > base
    assert rain_attenuation_db(5.8, 2.0, 0.0) == 0.0


def test_rain_coefficients_monotonic_and_plausible():
    for pol in ("horizontal", "vertical"):
        ks = [rain_coefficients(f, pol)[0] for f in (1.0, 5.0, 10.0, 20.0, 40.0)]
        assert ks == sorted(ks)
        for f in (5.0, 20.0, 40.0):
            k, alpha = rain_coefficients(f, pol)
            assert k > 0.0
            assert 0.5 < alpha < 1.8


def test_rain_low_frequency_negligible_58ghz_40mmh_2km():
    loss = rain_attenuation_db(5.8, 2.0, 40.0)
    assert loss < 1.0


def test_rain_coefficients_match_p838_3_table5():
    # Spot anchors from Rec. ITU-R P.838-3 Table 5
    k_h1, a_h1 = rain_coefficients(1.0, "horizontal")
    assert k_h1 == pytest.approx(0.0000259, rel=2e-2)
    assert a_h1 == pytest.approx(0.9691, rel=2e-3)
    k_h6, _a_h6 = rain_coefficients(6.0, "horizontal")
    assert k_h6 == pytest.approx(0.0007056, rel=2e-3)
    k_h20, a_h20 = rain_coefficients(20.0, "horizontal")
    assert k_h20 == pytest.approx(0.09164, rel=1e-3)
    assert a_h20 == pytest.approx(1.0568, rel=1e-3)


def test_rain_polarization_ordering_above_10ghz():
    # P.838-3 Table 5: kV exceeds kH above ~12 GHz, yet gamma_H stays >= gamma_V
    k_h, a_h = rain_coefficients(20.0, "horizontal")
    k_v, a_v = rain_coefficients(20.0, "vertical")
    assert k_v > k_h
    for r in (20.0, 50.0):
        assert k_h * r**a_h > k_v * r**a_v


def test_rain_invalid_polarization():
    with pytest.raises(ValueError):
        rain_coefficients(10.0, "circular")


def test_gaseous_small_below_6ghz_and_rising():
    g1 = gaseous_attenuation_db_per_km(2.0)
    assert 0.0 < g1 < 0.02
    g22 = gaseous_attenuation_db_per_km(22.235)
    assert g22 > g1 * 5  # water-vapour line
    assert gaseous_attenuation_db_per_km(22.235, water_vapor_g_m3=15.0) > g22


def test_gaseous_range_validation():
    with pytest.raises(ValueError):
        gaseous_attenuation_db_per_km(0.5)


def test_vegetation_known_value():
    # Weissberger: 0.45 * f_MHz^0.13 * d_m; 1000 MHz, 10 m -> 11.05 dB
    assert vegetation_loss_db(10.0, 1.0) == pytest.approx(0.45 * 1000**0.13 * 10.0, rel=1e-6)


def test_vegetation_range_validation():
    with pytest.raises(ValueError):
        vegetation_loss_db(5.0, 0.1)  # below 230 MHz
    with pytest.raises(ValueError):
        vegetation_loss_db(-1.0, 2.0)


def test_clutter_offsets():
    assert urban_clutter_loss_db(5.8, 1.0, "sparse") < urban_clutter_loss_db(5.8, 1.0, "urban")
    assert urban_clutter_loss_db(5.8, 1.0, "dense") == 30.0
    with pytest.raises(ValueError):
        urban_clutter_loss_db(5.8, 1.0, "rural")
