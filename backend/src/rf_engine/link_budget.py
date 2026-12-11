"""Link budget (Friis FSPL, noise floor, MCS selection) and LoRa tables.

Model: Friis free-space path loss FSPL = 32.44 + 20log10(f_MHz) +
20log10(d_km) (equivalently (4*pi*d/lambda)^2). Noise floor N =
-174 dBm/Hz + 10log10(BW) + NF. Received power P_r = EIRP + G_rx
- FSPL - losses. Link passes when P_r >= rx_sensitivity, SNR >=
selected MCS requirement, and margin >= target_margin_db.

MCS tables: WIFI5_MCS rows are *task-contract approximations* of
802.11ac 20 MHz client behaviour (published receiver-sensitivity
style), NOT an ITU or Wi-Fi Alliance table: SNR requirements span
18 dB (MCS0) to 34 dB (MCS9) with throughputs up to 78 Mbps
(VHT 20 MHz 256QAM-class rates). LORA_SF_TABLE uses standard LoRa
demodulation floor SNR limits per spreading factor (SF7 -7.5 dB ...
SF12 -20 dB) and nominal 125 kHz / CR 4-5 data rates.

Limitations: FSPL assumes unobstructed free space — real terrestrial
links need LOS + Fresnel clearance and add clutter/rain/gas losses
(environment module). Sensitivity/SNR-MCS mappings vary by chipset;
these are planning approximations, never measurements.
"""

from dataclasses import dataclass

NOISE_DENSITY_DBM_HZ = -174.0


def fspl_db(f_hz: float, d_m: float) -> float:
    if f_hz <= 0 or d_m <= 0:
        raise ValueError("frequency and distance must be positive")
    f_mhz = f_hz / 1e6
    d_km = d_m / 1000.0
    return 32.44 + 20.0 * _log10(f_mhz) + 20.0 * _log10(d_km)


def _log10(x: float) -> float:
    import math

    return math.log10(x)


def noise_floor_dbm(bandwidth_hz: float, nf_db: float = 6.0) -> float:
    return NOISE_DENSITY_DBM_HZ + 10.0 * _log10(bandwidth_hz) + nf_db


def eirp_dbm(tx_power_dbm: float, tx_gain_dbi: float, other_losses_db: float = 0.0) -> float:
    return tx_power_dbm + tx_gain_dbi - other_losses_db


@dataclass(frozen=True)
class McsRow:
    name: str
    snr_req_db: float
    throughput_mbps: float


WIFI5_MCS: tuple[McsRow, ...] = (
    McsRow("MCS0", 18.0, 21.7),
    McsRow("MCS1", 20.0, 43.3),
    McsRow("MCS2", 22.0, 65.0),
    McsRow("MCS3", 24.0, 70.0),
    McsRow("MCS4", 26.0, 72.2),
    McsRow("MCS5", 28.0, 74.0),
    McsRow("MCS6", 30.0, 75.5),
    McsRow("MCS7", 31.5, 76.5),
    McsRow("MCS8", 33.0, 77.3),
    McsRow("MCS9", 34.0, 78.0),
)

LORA_SF_TABLE: tuple[McsRow, ...] = (
    McsRow("SF7", -7.5, 5.47),
    McsRow("SF8", -10.0, 3.13),
    McsRow("SF9", -12.5, 1.76),
    McsRow("SF10", -15.0, 0.98),
    McsRow("SF11", -17.5, 0.54),
    McsRow("SF12", -20.0, 0.31),
)


def pick_mcs(snr_db: float, table: tuple[McsRow, ...] = WIFI5_MCS) -> McsRow | None:
    """Best (highest-SNR-requirement) row whose requirement is met."""
    best: McsRow | None = None
    for row in table:
        if snr_db >= row.snr_req_db:
            best = row
    return best


def pick_lora_sf(snr_db: float) -> McsRow | None:
    """Best spreading factor demodulable at the given SNR (highest data
    rate, i.e. lowest SF, whose SNR requirement is met)."""
    for row in LORA_SF_TABLE:
        if snr_db >= row.snr_req_db:
            return row
    return None


@dataclass(frozen=True)
class LinkBudgetParams:
    tx_power_dbm: float
    tx_gain_dbi: float
    rx_gain_dbi: float
    frequency_hz: float
    bandwidth_hz: float
    rx_sensitivity_dbm: float
    noise_figure_db: float = 6.0
    other_losses_db: float = 0.0
    target_margin_db: float = 10.0


@dataclass(frozen=True)
class LinkResult:
    distance_m: float
    fspl_db: float
    eirp_dbm: float
    extra_losses_db: float
    received_dbm: float
    noise_dbm: float
    snr_db: float
    margin_db: float
    passes: bool
    mcs: str
    throughput_mbps: float
    reasons: tuple[str, ...]


def link_budget(params: LinkBudgetParams, distance_m: float) -> LinkResult:
    path_loss = fspl_db(params.frequency_hz, distance_m)
    eirp = eirp_dbm(params.tx_power_dbm, params.tx_gain_dbi, params.other_losses_db)
    received = eirp + params.rx_gain_dbi - path_loss
    noise = noise_floor_dbm(params.bandwidth_hz, params.noise_figure_db)
    snr = received - noise
    margin = received - params.rx_sensitivity_dbm
    row = pick_mcs(snr)
    reasons: list[str] = []
    if received < params.rx_sensitivity_dbm:
        reasons.append("below sensitivity")
    if margin < params.target_margin_db:
        reasons.append(f"fade margin < {params.target_margin_db:g} dB")
    if row is None:
        reasons.append("SNR below MCS0")
    throughput = row.throughput_mbps if row is not None else 0.0
    return LinkResult(
        distance_m=distance_m,
        fspl_db=path_loss,
        eirp_dbm=eirp,
        extra_losses_db=params.other_losses_db,
        received_dbm=received,
        noise_dbm=noise,
        snr_db=snr,
        margin_db=margin,
        passes=not reasons,
        mcs=row.name if row is not None else "none",
        throughput_mbps=throughput,
        reasons=tuple(reasons),
    )
