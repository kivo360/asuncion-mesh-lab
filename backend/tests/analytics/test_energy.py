"""Energy/blackout tests with hand-computable synthetic cases."""

from __future__ import annotations

import pytest

from asuncion_mesh.energy import EnergyNode, SolarProfile, simulate_blackout


def test_hand_computed_shutdown_hour():
    # 10 W load, 200 Wh battery, DoD 0.9 → usable 180 Wh; hourly draw =
    # 10/0.95 ≈ 10.53 Wh → shutdown when cumulative draw exceeds usable
    # (≈17.1 h → shuts during hour 17; spec hand-figure ≈18 h).
    node = EnergyNode(node_id="n1", power_watts=10.0, battery_wh=200.0,
                      solar_watts=0.0)
    result = simulate_blackout([node], hours=72, grid_available_from_hour=9999,
                               cloud=None, seed=0)
    tl = result.node_timelines["n1"]
    shutdown = tl[-1].shutdown_at_hour
    assert shutdown is not None
    assert 16 <= shutdown <= 18


def test_grid_restore_recovers_node():
    node = EnergyNode(node_id="n1", power_watts=10.0, battery_wh=200.0)
    result = simulate_blackout([node], hours=48, grid_available_from_hour=24,
                               cloud="overcast", seed=0)
    tl = result.node_timelines["n1"]
    # shut down before grid restore, back up at/after hour 24
    assert any(st.shutdown_at_hour is not None for st in tl[:24])
    for st in tl[24:]:
        assert st.grid_powered
        assert st.soc_fraction == pytest.approx(1.0)  # recharged to full
    # availability: zero around shutdown window, 1.0 after restore
    assert result.network_availability_by_hour[24] == pytest.approx(1.0)
    # inside the outage window (post-shutdown, pre-restore) everything is lost
    assert result.coverage_lost_pct_by_hour[22] == pytest.approx(1.0)
    # pre-shutdown the node is still up
    assert result.coverage_lost_pct_by_hour[10] == pytest.approx(0.0)


def test_solar_recovery_on_clear_profile_next_day():
    # dead battery by hour ~17; sun rises next morning → battery refills
    # small battery (usable 54 Wh) vs 5 W load (~5.26 Wh/h): one night
    # depletes it; 20 W panel recharges during day 2 → night-end ≈ 0,
    # day-2 peak ≈ full
    node = EnergyNode(node_id="s1", power_watts=5.0, battery_wh=60.0,
                      solar_watts=20.0)
    result = simulate_blackout([node], hours=48, grid_available_from_hour=9999,
                               cloud="clear", seed=0)
    tl = result.node_timelines["s1"]
    soc_night1 = [s.soc_fraction for s in tl[16:30]]    # day-1 dusk → dawn-2
    soc_day2_peak = [s.soc_fraction for s in tl[33:39]]  # day-2 daylight hours
    soc_night2 = [s.soc_fraction for s in tl[40:48]]     # after dusk-2
    assert min(soc_night1) < 0.05                # depleted during night 1
    assert max(soc_day2_peak) > 0.5              # solar recovered during day 2
    assert min(soc_night2) < max(soc_day2_peak) - 0.2  # drains again after dusk 2


def test_overcast_cloud_reduces_solar_generation():
    clear = SolarProfile(cloud_override="clear")
    storm = SolarProfile(cloud_override="storm")
    g_clear = clear.generation_wh(100.0, 12)
    g_storm = storm.generation_wh(100.0, 12)
    assert g_clear > 0
    assert g_storm < g_clear * 0.2


def test_panel_degradation_reduces_output_multiday():
    fresh = EnergyNode(node_id="d", power_watts=1.0, battery_wh=10_000_000.0,
                       solar_watts=100.0, panel_degradation_per_year=0.05)
    result = simulate_blackout([fresh], hours=24 * 365, grid_available_from_hour=9999,
                               cloud="clear", seed=0)
    tl = result.node_timelines["d"]
    day1_noon = tl[12].solar_wh_generated
    day350_noon = tl[350 * 24 + 12].solar_wh_generated
    assert day350_noon < day1_noon
    assert day350_noon == pytest.approx(day1_noon * (1 - 0.05 * 350 / 365), rel=0.05)


def test_recommendations_reference_computed_shortfall():
    node = EnergyNode(node_id="n1", power_watts=10.0, battery_wh=100.0)
    result = simulate_blackout([node], hours=72, grid_available_from_hour=48,
                               cloud=None, seed=0)
    recs = result.recommendations
    assert len(recs) == 1
    assert "n1" in recs[0]
    # 10 W load, shutdown ≈ hour 9, restore at 48 → gap ≈ 39 h → ≥ 300 Wh load
    assert "Wh" in recs[0]
    # the recommended usable battery covers the modeled deficit
    import re
    m = re.search(r"add (\d+) Wh usable", recs[0])
    assert m and float(m.group(1)) >= 39 * 10 * 0.9


def test_determinism_fixed_seed():
    node = EnergyNode(node_id="x", power_watts=8.0, battery_wh=150.0, solar_watts=20.0)
    r1 = simulate_blackout([node], hours=48, grid_available_from_hour=24,
                           cloud="overcast", seed=7)
    r2 = simulate_blackout([node], hours=48, grid_available_from_hour=24,
                           cloud="overcast", seed=7)
    assert [s.soc_fraction for s in r1.node_timelines["x"]] == \
           [s.soc_fraction for s in r2.node_timelines["x"]]
