"""Strict TypedDict schemas for Portfolio Stress Scenarios and Model-vs-Live Calibration."""

from typing import Literal, NotRequired, TypedDict


class SignalMaxReturnDict(TypedDict):
    max_return_usd: float
    max_r: float
    trade_rr: NotRequired[float]
    account_1r_usd: NotRequired[float]
    risk_in_1r: NotRequired[float | None]
    exceeds_1r: NotRequired[bool]
    live_fut_risk_1x_usd: NotRequired[float | None]
    live_fut_risk_in_1r: NotRequired[float | None]
    live_fut_exceeds_1r: NotRequired[bool]
    live_fut_micro: NotRequired[str | None]
    live_fut_notional_usd: NotRequired[float | None]
    return_on_bp_pct: float
    return_on_risk_pct: float
    return_on_acct_pct: float | None
    risk_usd: float
    bp_usd: float
    instrument: str
    basis: str
    label: str


class StressScenarioDict(TypedDict):
    id: str
    label: str
    spy_shock_pct: float
    vix_shock_pts: float
    pnl_usd: float
    pnl_pct_acct: float
    dominant_driver: str


class QuoteCalibrationRecordDict(TypedDict):
    ts: str
    symbol: str
    strategy: str
    price_kind: str
    pricing_source: str
    spot: float
    bs_mid: float
    ibkr_mid: float
    ibkr_worst: float
    mid_diff_usd: float
    worst_slippage_usd: float
    half_spread_pct: float
    min_oi: int | None
    avg_iv_pct: float
    liquidity_ok: bool


class QuoteCalibrationStrategyDict(TypedDict):
    strategy: str
    samples: int
    avg_mid_diff_usd: float
    avg_worst_slippage_usd: float
    avg_half_spread_pct: float
    liquidity_ok_pct: float


class QuoteCalibrationSummaryDict(TypedDict):
    total_samples: int
    by_strategy: list[QuoteCalibrationStrategyDict]


class SleeveCalibrationDict(TypedDict):
    sleeve: str
    label: str
    closed_trades: int
    status: Literal["COLLECTING", "EARLY_SIGNAL", "CALIBRATED"]
    live_win_rate_pct: float | None
    model_win_rate_pct: float
    wilson_low_pct: float | None
    wilson_high_pct: float | None
    live_pf: float | None
    model_pf: float
    live_avg_r: float | None
    avg_slippage_usd: float | None
    avg_fee_usd: float | None
    model_fee_usd: float | None
    drift_flag: Literal["COLLECTING", "ON_TRACK", "DRIFT_WATCH"]


class DisciplineSplitDict(TypedDict):
    in_policy_trades: int
    in_policy_wr_pct: float | None
    in_policy_avg_r: float | None
    in_policy_pnl_usd: float
    override_trades: int
    override_wr_pct: float | None
    override_avg_r: float | None
    override_pnl_usd: float


class ModelCalibrationDict(TypedDict):
    total_closed_trades: int
    sleeves: list[SleeveCalibrationDict]
    discipline: DisciplineSplitDict
    quote_calibration: QuoteCalibrationSummaryDict
    advisories: list[str]
