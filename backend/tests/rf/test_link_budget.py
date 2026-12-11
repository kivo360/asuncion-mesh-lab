import pytest

from rf_engine.link_budget import (
    LORA_SF_TABLE,
    WIFI5_MCS,
    LinkBudgetParams,
    eirp_dbm,
    fspl_db,
    link_budget,
    noise_floor_dbm,
    pick_lora_sf,
    pick_mcs,
)


def test_fspl_anchors():
    assert fspl_db(5.8e9, 1000.0) == pytest.approx(107.7, abs=0.5)
    assert fspl_db(2.4e9, 100.0) == pytest.approx(80.0, abs=0.5)
    assert fspl_db(915e6, 10_000.0) == pytest.approx(111.6, abs=0.5)


def test_fspl_20logd_scaling():
    a = fspl_db(5.8e9, 100.0)
    b = fspl_db(5.8e9, 10_000.0)
    assert b - a == pytest.approx(40.0, abs=1e-9)  # 100x distance = +40 dB


def test_noise_floor_20mhz_nf6():
    # -174 + 10log10(20e6) + 6 = -95.0 dBm; NF=0 term gives -101.0
    assert noise_floor_dbm(20e6, 6.0) == pytest.approx(-95.0, abs=0.1)
    assert noise_floor_dbm(20e6, 0.0) == pytest.approx(-101.0, abs=0.1)
    assert noise_floor_dbm(125e3, 6.0) == pytest.approx(-117.03, abs=0.1)


def test_eirp():
    assert eirp_dbm(20.0, 18.0, 2.0) == 36.0


def _params(**overrides):
    base = {
        "tx_power_dbm": 20.0,
        "tx_gain_dbi": 20.0,
        "rx_gain_dbi": 20.0,
        "frequency_hz": 5.8e9,
        "bandwidth_hz": 20e6,
        "rx_sensitivity_dbm": -75.0,
        "noise_figure_db": 6.0,
        "other_losses_db": 0.0,
        "target_margin_db": 10.0,
    }
    base.update(overrides)
    return LinkBudgetParams(**base)


def test_link_budget_pass():
    result = link_budget(_params(), 1000.0)
    # received = 40 + 20 - 107.7 = -47.7 dBm
    assert result.received_dbm == pytest.approx(-47.7, abs=0.2)
    assert result.snr_db == pytest.approx(47.3, abs=0.2)  # noise floor at NF=6 dB
    assert result.margin_db == pytest.approx(27.3, abs=0.2)
    assert result.passes is True
    assert result.reasons == ()
    assert result.mcs == "MCS9"


def test_link_budget_fail_reasons():
    result = link_budget(_params(rx_sensitivity_dbm=-30.0, tx_power_dbm=0.0), 10_000.0)
    assert result.passes is False
    text = " | ".join(result.reasons)
    assert "below sensitivity" in text
    assert "fade margin < 10 dB" in text
    result_extreme = link_budget(
        _params(rx_sensitivity_dbm=-30.0, tx_power_dbm=-10.0, bandwidth_hz=20e6), 100_000.0
    )
    assert any("below sensitivity" in r for r in result_extreme.reasons)


def test_pick_mcs_monotonic():
    picked = [pick_mcs(s) for s in (10, 19, 21, 26, 34, 40)]
    assert picked[0] is None
    names = [row.name if row else None for row in picked[1:]]
    assert names == ["MCS0", "MCS1", "MCS4", "MCS9", "MCS9"]
    throughputs = [
        row.throughput_mbps for row in picked[1:] if row is not None
    ]
    assert throughputs == sorted(throughputs)


def test_wifi5_table_anchors():
    assert WIFI5_MCS[0].snr_req_db == 18.0
    assert WIFI5_MCS[0].throughput_mbps == 21.7
    assert WIFI5_MCS[-1].name == "MCS9"
    assert WIFI5_MCS[-1].throughput_mbps == 78.0
    snrs = [row.snr_req_db for row in WIFI5_MCS]
    assert snrs == sorted(snrs)


def test_lora_table():
    assert LORA_SF_TABLE[0].name == "SF7"
    assert LORA_SF_TABLE[0].snr_req_db == -7.5
    assert LORA_SF_TABLE[-1].name == "SF12"
    assert LORA_SF_TABLE[-1].snr_req_db == -20.0
    assert pick_lora_sf(-6.0).name == "SF7"
    assert pick_lora_sf(-9.0).name == "SF8"  # -9 dB < SF7 limit of -7.5
    assert pick_lora_sf(-19.0).name == "SF12"
    assert pick_lora_sf(-21.0) is None
