"""Seeded hardware catalog with approximate published specs.

Every entry carries a source_url pointing at a real published product page or
datasheet and `verified: False` — specs and costs are typical published street
approximations, NOT verified manufacturer data. Validate before procurement.
"""

from __future__ import annotations

from typing import Any

from asuncion_mesh.models import HardwareProfile, utc_now_iso

# spec keys: power_watts (W), cost_usd (approximate USD street), antenna_gain_dbi,
# beamwidth_deg, frequency_mhz. All approximate.
_UBIQUITI = "https://store.ui.com/collections/operator-airmax-and-lap"


def _profile(
    hardware_id: str, name: str, category: str, vendor: str, source_url: str,
    cost_usd: float, power_watts: float, *, antenna_gain_dbi: float | None = None,
    beamwidth_deg: float | None = None, frequency_mhz: int | None = None,
    extra: dict[str, Any] | None = None,
) -> HardwareProfile:
    specs: dict[str, Any] = {"power_watts": power_watts, "approximate": True}
    if antenna_gain_dbi is not None:
        specs["antenna_gain_dbi"] = antenna_gain_dbi
    if beamwidth_deg is not None:
        specs["beamwidth_deg"] = beamwidth_deg
    if frequency_mhz is not None:
        specs["frequency_mhz"] = frequency_mhz
    if extra:
        specs.update(extra)
    specs["note"] = "approximate published specs, validate before procurement"
    return HardwareProfile(
        id=hardware_id, name=name, category=category, vendor=vendor, source_url=source_url,
        verified=False, specs=specs, cost_usd=cost_usd, created_at=utc_now_iso(),
    )


def default_catalog() -> list[HardwareProfile]:
    """~14 entry seeded catalog. Costs are rough USD street approximations."""
    return [
        # 5 GHz point-to-point dishes
        _profile(
            "litebeam5ac23", "LiteBeam 5AC 23dBi", "ptp_dish_5ghz", "Ubiquiti",
            f"{_UBIQUITI}/litebeam-5ac-gen2", 99.0, 7.0,
            antenna_gain_dbi=23, beamwidth_deg=10, frequency_mhz=5500,
            extra={"form": "integrated dish CPE"},
        ),
        _profile(
            "powerbeam5ac27", "PowerBeam 5AC 27dBi", "ptp_dish_5ghz", "Ubiquiti",
            f"{_UBIQUITI}/powerbeam-5ac-gen2", 129.0, 8.0,
            antenna_gain_dbi=27, beamwidth_deg=8, frequency_mhz=5500,
        ),
        _profile(
            "cpe710", "TP-Link CPE710 23dBi", "ptp_dish_5ghz", "TP-Link",
            "https://www.tp-link.com/us/home-networking/outdoor-cpe/cpe710/", 79.0, 8.0,
            antenna_gain_dbi=23, beamwidth_deg=10, frequency_mhz=5500,
        ),
        # 5 GHz sectors
        _profile(
            "rocket5ac-am5ac", "Rocket 5AC + AM-5AC 19dBi 120°", "sector_5ghz", "Ubiquiti",
            f"{_UBIQUITI}/rocket-5ac-lite", 249.0, 10.0,
            antenna_gain_dbi=19, beamwidth_deg=120, frequency_mhz=5500,
            extra={"sectors": 1, "radio_plus_antenna": True},
        ),
        _profile(
            "liteap-sector", "LiteAP AC 16dBi 120° sector", "sector_5ghz", "Ubiquiti",
            f"{_UBIQUITI}/liteap-ac", 119.0, 9.0,
            antenna_gain_dbi=16, beamwidth_deg=120, frequency_mhz=5500,
        ),
        # Omni + indoor AP
        _profile(
            "omni5ac9", "5 GHz omni antenna ~9 dBi", "omni_5ghz", "various",
            "https://www.tp-link.com/us/business-networking/access-point/outdoor-cpe/",
            45.0, 0.0,
            antenna_gain_dbi=9, beamwidth_deg=360, frequency_mhz=5500,
            extra={"form": "passive antenna; feed radio power not included"},
        ),
        _profile(
            "ap24-3dbi", "2.4 GHz indoor AP omni 3dBi", "ap_24ghz", "various",
            "https://www.tp-link.com/us/home-networking/deco-gateway/deco-m4/",
            35.0, 5.0,
            antenna_gain_dbi=3, beamwidth_deg=360, frequency_mhz=2437,
        ),
        # LoRa
        _profile(
            "rak7269-class", "LoRaWAN 8-ch indoor gateway (RAK7269-class)", "lora_gateway",
            "RAKwireless", "https://store.rakwireless.com/products/rak7269-indoor-lorawan-gateway",
            200.0, 10.0, antenna_gain_dbi=4, beamwidth_deg=360, frequency_mhz=915,
            extra={"channels": 8, "band_note": "915 MHz Americas band (Paraguay: "
                  "915-928 MHz ISM — confirm local regulation before deployment)"},
        ),
        # Power
        _profile(
            "solar-50w", "50 W monocrystalline solar panel", "solar_panel", "various",
            "https://www.renogy.com/50-watt-12-volt-monocrystalline-solar-panel/",
            60.0, 0.0, extra={"rated_watts": 50, "nominal_voltage_v": 12},
        ),
        _profile(
            "solar-100w", "100 W monocrystalline solar panel", "solar_panel", "various",
            "https://www.renogy.com/100-watt-12-volt-monocrystalline-solar-panel-compact/",
            95.0, 0.0, extra={"rated_watts": 100, "nominal_voltage_v": 12},
        ),
        _profile(
            "lifepo4-50ah", "LiFePO4 50Ah 12V battery (~640 Wh)", "battery", "various",
            "https://www.power-sonic.com/product/ps1250-fr/",
            220.0, 0.0, extra={"capacity_wh": 640, "chemistry": "LiFePO4", "nominal_v": 12.8},
        ),
        _profile(
            "lifepo4-100ah", "LiFePO4 100Ah 12V battery (~1280 Wh)", "battery", "various",
            "https://www.power-sonic.com/product/ps12100-fr/",
            400.0, 0.0, extra={"capacity_wh": 1280, "chemistry": "LiFePO4", "nominal_v": 12.8},
        ),
        _profile(
            "mppt-20a", "MPPT solar charge controller 20 A", "charge_controller", "various",
            "https://www.victronenergy.com/solar-charge-controllers/bluesolar-mppt-150-20",
            110.0, 1.0, extra={"max_current_a": 20},
        ),
        # Network + install
        _profile(
            "hap-ac2-class", "MikroTik hAP ac2-class router", "router", "MikroTik",
            "https://mikrotik.com/product/hap_ac2", 65.0, 6.0,
        ),
        _profile(
            "poe-injector", "PoE injector 24V passive", "poe_injector", "various",
            f"{_UBIQUITI}/instant-8023af-adapter", 15.0, 0.5,
            extra={"passive_24v": True},
        ),
        _profile(
            "enclosure-mount", "Outdoor enclosure + N-type antenna mount", "enclosure", "various",
            "https://www.tp-link.com/us/business-networking/access-point/outdoor-cpe/",
            40.0, 0.0, extra={"ip_rating": "IP65-class (approximate)"},
        ),
        _profile(
            "grounding-kit", "Grounding + surge protection kit", "grounding", "various",
            f"{_UBIQUITI}/ethernet-surge-suppressor", 25.0, 0.0,
            extra={"includes": "gas-discharge surge suppressor, ground rod, cable"},
        ),
    ]
