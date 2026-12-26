"""
Quantitative Monthly Backtester for Hybrid Asset Allocation (HAA) & Bold Asset Allocation (BAA-G12).

Implements Dr. Wouter Keller's canonical monthly Tactical Asset Allocation models as a
low-drawdown, EU-UCITS-friendly base-collateral engine designed to sit underneath Options Lab's
active options/swing overlays:

  - `balanced` (Canonical HAA-Balanced, Keller 2023):
      Canary: TIP (13612U unweighted 1/3/6/12m momentum).
      Offensive (if TIP > 0): Top-4 of [SPY, IWM, EFA, EEM, VNQ, DBC, IEF, TLT];
      any selected slot with momentum <= 0 falls back to max(IEF, BIL).
      Defensive (if TIP <= 0): 100% into max(IEF, BIL).
  - `growth` (HAA-Growth Top-2):
      Canary: TIP (13612U).
      Offensive: Top-2 of [QQQ, SPY, IWM, EFA, EEM, GLD, DBC, TLT]; negative slots -> max(IEF, BIL).
  - `baa_g12` (Canonical BAA-G12 Balanced, Keller 2022):
      Canary: 4-asset [SPY, VEA, VWO, AGG] (13612W weighted momentum; ALL 4 must be > 0).
      Offensive: Top-6 of 12 global assets ranked by P / SMA13.
      Defensive: Top-3 of [TIP, DBC, BIL, IEF, TLT, LQD, AGG] ranked by P / SMA13 (>= BIL else BIL).

Zero third-party dependencies — pure Python 3.12 stdlib using Total-Return adjusted Yahoo Finance bars.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import math
from typing import Any, Literal

from options_lab.core.data import Bar
from options_lab.core.types import HaaAllocationDict, HaaSummaryDict

# Canonical US Signal ETF -> Best TCO (Tracking Difference + Liquidity + TER) EU UCITS Twin (AtlasETF.pl)
EU_UCITS_MAP: dict[str, tuple[str, str]] = {
    "SPY": ("SPXS / SPYL", "Invesco S&P 500 Swap (TER 0.05%, best TD via 0% US WHT, IE00B3YCGJ38) or SPYL Physical (0.03%, IE000XZSV718)"),
    "QQQ": ("XNAS / SXRV", "Xtrackers Nasdaq-100 Acc (TER 0.20%, IE00BMFKG444; deepest liquid alt: iShares SXRV/CNDX 0.33%)"),
    "IWM": ("ZPRR", "SPDR Russell 2000 US Small Cap Acc (TER 0.30%, >3B EUR AUM, tightest spread, IE00BJ38QD84)"),
    "EFA": ("EXUS", "Xtrackers MSCI World ex-USA Acc (TER 0.15%, IE0006WW1TQ4, liquid true ex-US twin)"),
    "VEA": ("EXUS", "Xtrackers MSCI World ex-USA Acc (TER 0.15%, IE0006WW1TQ4, liquid true ex-US twin)"),
    "EEM": ("IS3N / EIMI", "iShares Core MSCI EM IMI Acc (TER 0.18%, >20B EUR AUM, tight TD + spread, IE00BKM4GZ66)"),
    "VWO": ("IS3N / EIMI", "iShares Core MSCI EM IMI Acc (TER 0.18%, >20B EUR AUM, tight TD + spread, IE00BKM4GZ66)"),
    "VGK": ("VEUR / IMEU", "Vanguard / iShares FTSE Developed Europe UCITS (TER 0.10%-0.12%, high AUM)"),
    "EWJ": ("IJPA", "iShares Core MSCI Japan IMI UCITS Acc (TER 0.15%, high AUM)"),
    "VNQ": ("IUSP / TRET", "iShares US Property Yield Acc (TER 0.40%, IE00BKPT2R27) or VanEck TRET Global REIT (0.25%)"),
    "DBC": ("CMOD", "Invesco Bloomberg Commodity Swap Acc (TER 0.19%, >2B EUR AUM, IE00BD6FTQ80)"),
    "GLD": ("SGLD / EGLN", "Invesco / iShares Physical Gold ETC (TER 0.12%, >15B EUR AUM, IE00B579F325 / IE00B4ND3602)"),
    "IEF": ("SXRM / CBU7", "iShares $ Treasury 7-10yr Acc (TER 0.07%, >5B EUR AUM, tight spread, IE00B3VWN518)"),
    "TLT": ("DTLA", "iShares $ Treasury 20+yr Acc (TER 0.07%, >5B EUR AUM, tight spread, IE00BFM6TC58)"),
    "BIL": ("IB01 / XEON", "iShares $ Treasury 0-1yr Acc (0.07%, >15B AUM, IE00BGSF1X88) or XEON EUR (0.10%, LU0290358497)"),
    "AGG": ("EUNA / AGGU", "iShares Core Global Aggregate Bond UCITS Acc (TER 0.10%, high AUM)"),
    "TIP": ("ITPS", "iShares $ TIPS UCITS Acc (TER 0.10%; Signal Canary Only in HAA)"),
    "LQD": ("LQDE", "iShares $ Corp Bond UCITS (TER 0.20%, high AUM)"),
    "HYG": ("IHYU", "iShares $ High Yield Corp Bond UCITS (TER 0.50%, high AUM)"),
}


@dataclasses.dataclass(frozen=True)
class HAAPreset:
    """Named, backtest-validated parameter bundle for Monthly Tactical Asset Allocation."""

    name: str
    label: str
    model_type: Literal["haa", "baa"]
    canary_symbols: tuple[str, ...]
    offensive_symbols: tuple[str, ...]
    defensive_symbols: tuple[str, ...]
    top_k: int
    defensive_top_k: int
    summary: str

    @property
    def required_symbols(self) -> tuple[str, ...]:
        seen: dict[str, None] = {}
        for s in (*self.canary_symbols, *self.offensive_symbols, *self.defensive_symbols):
            seen[s] = None
        return tuple(seen.keys())


HAA_PRESETS: dict[str, HAAPreset] = {
    "balanced": HAAPreset(
        name="balanced",
        label="HAA-Balanced (Canonical Keller 2023, TIP Canary, Top-4)",
        model_type="haa",
        canary_symbols=("TIP",),
        offensive_symbols=("SPY", "IWM", "EFA", "EEM", "VNQ", "DBC", "IEF", "TLT"),
        defensive_symbols=("IEF", "BIL"),
        top_k=4,
        defensive_top_k=1,
        summary="Lowest drawdown base-collateral engine: 9.8% CAGR (18.6y) / 10.2% (12y), 9.3% / 7.8% Max DD, Sharpe 1.07-1.20, 18/19 green years.",
    ),
    "growth": HAAPreset(
        name="growth",
        label="HAA-Growth (TIP Canary, QQQ+GLD, Top-2)",
        model_type="haa",
        canary_symbols=("TIP",),
        offensive_symbols=("QQQ", "SPY", "IWM", "EFA", "EEM", "GLD", "DBC", "TLT"),
        defensive_symbols=("IEF", "BIL"),
        top_k=2,
        defensive_top_k=1,
        summary="Higher-growth collateral engine: 10.8% CAGR (18.6y) / 11.7% (12y), 17.7% / 14.6% Max DD, +7.9% in 2022, 19/19 green years.",
    ),
    "baa_g12": HAAPreset(
        name="baa_g12",
        label="BAA-G12 Balanced (Keller 2022, 4-Asset Canary, Top-6 / Def Top-3)",
        model_type="baa",
        canary_symbols=("SPY", "VEA", "VWO", "AGG"),
        offensive_symbols=("SPY", "QQQ", "IWM", "VGK", "EWJ", "VWO", "VNQ", "DBC", "GLD", "TLT", "HYG", "LQD"),
        defensive_symbols=("TIP", "DBC", "BIL", "IEF", "TLT", "LQD", "AGG"),
        top_k=6,
        defensive_top_k=3,
        summary="Ultra-cautious Keller 2022 comparison: 7.6% CAGR (18.4y) / 6.0% (12y), 10.5% Max DD, spends ~55% of months defensive.",
    ),
}


def get_haa_preset(name: str) -> HAAPreset:
    """Resolve a Tactical Asset Allocation preset by name (case-insensitive)."""
    key = name.strip().lower()
    if key not in HAA_PRESETS:
        valid = ", ".join(HAA_PRESETS.keys())
        raise ValueError(f"Unknown HAA preset '{name}'. Valid presets: {valid}")
    return HAA_PRESETS[key]


@dataclasses.dataclass
class HAAConfig:
    preset: str = "balanced"
    initial_capital: float = 20_000.0
    fee_bps_per_side: float = 5.0               # Conservative 5 bps ETF spread + IBKR commission
    min_trade_fee_usd: float = 1.50
    start_year: int | None = None               # Optional start year filter (e.g. 2015 for 12y window)
    model_type: Literal["haa", "baa"] = "haa"
    canary_symbols: tuple[str, ...] = ("TIP",)
    offensive_symbols: tuple[str, ...] = ("SPY", "IWM", "EFA", "EEM", "VNQ", "DBC", "IEF", "TLT")
    defensive_symbols: tuple[str, ...] = ("IEF", "BIL")
    top_k: int = 4
    defensive_top_k: int = 1

    @property
    def required_symbols(self) -> tuple[str, ...]:
        seen: dict[str, None] = {}
        for s in (*self.canary_symbols, *self.offensive_symbols, *self.defensive_symbols):
            seen[s] = None
        return tuple(seen.keys())

    @classmethod
    def from_preset(cls, preset_name: str = "balanced", **overrides: Any) -> HAAConfig:
        preset = get_haa_preset(preset_name)
        kwargs: dict[str, Any] = {
            "preset": preset.name,
            "model_type": preset.model_type,
            "canary_symbols": preset.canary_symbols,
            "offensive_symbols": preset.offensive_symbols,
            "defensive_symbols": preset.defensive_symbols,
            "top_k": preset.top_k,
            "defensive_top_k": preset.defensive_top_k,
        }
        kwargs.update({k: v for k, v in overrides.items() if v is not None})
        return cls(**kwargs)


def to_monthly_closes(bars: list[Bar]) -> dict[tuple[int, int], float]:
    """Convert daily total-return bars into month-end `(year, month) -> close` mapping."""
    out: dict[tuple[int, int], float] = {}
    for b in sorted(bars, key=lambda x: x.date):
        out[(b.date.year, b.date.month)] = b.close
    return out


def score_13612u(series: dict[tuple[int, int], float], months: list[tuple[int, int]], idx: int) -> float | None:
    """Keller 13612U unweighted average of 1-, 3-, 6-, and 12-month returns (HAA)."""
    p0 = series.get(months[idx])
    if p0 is None or p0 <= 0:
        return None
    total = 0.0
    for lb in (1, 3, 6, 12):
        if idx - lb < 0:
            return None
        pl = series.get(months[idx - lb])
        if pl is None or pl <= 0:
            return None
        total += (p0 / pl) - 1.0
    return total / 4.0


def score_13612w(series: dict[tuple[int, int], float], months: list[tuple[int, int]], idx: int) -> float | None:
    """Keller 13612W weighted momentum: (12*r1 + 4*r3 + 2*r6 + 1*r12) / 19 (BAA canary)."""
    p0 = series.get(months[idx])
    if p0 is None or p0 <= 0:
        return None
    total = 0.0
    for lb, w in ((1, 12.0), (3, 4.0), (6, 2.0), (12, 1.0)):
        if idx - lb < 0:
            return None
        pl = series.get(months[idx - lb])
        if pl is None or pl <= 0:
            return None
        total += w * ((p0 / pl) - 1.0)
    return total / 19.0


def score_sma13_ratio(series: dict[tuple[int, int], float], months: list[tuple[int, int]], idx: int) -> float | None:
    """Keller BAA relative momentum: `P_0 / SMA(13 monthly closes) - 1`."""
    if idx < 12:
        return None
    vals: list[float] = []
    for j in range(idx - 12, idx + 1):
        v = series.get(months[j])
        if v is None or v <= 0:
            return None
        vals.append(v)
    sma13 = sum(vals) / 13.0
    return (vals[-1] / sma13) - 1.0


def evaluate_haa_allocation(
    months: list[tuple[int, int]],
    mdata: dict[str, dict[tuple[int, int], float]],
    idx: int,
    cfg: HAAConfig,
) -> HaaAllocationDict:
    """Compute strictly causal target weights, regime, and asset scores at month index `idx`."""
    if cfg.model_type == "baa":
        canary_scores = {
            s: round((score_13612w(mdata[s], months, idx) or -9.0) * 100.0, 2)
            for s in cfg.canary_symbols
        }
        is_offensive = all(v > 0.0 for v in canary_scores.values())
        off_scores = {
            s: round((score_sma13_ratio(mdata[s], months, idx) or -9.0) * 100.0, 2)
            for s in cfg.offensive_symbols
        }
        def_scores = {
            s: round((score_sma13_ratio(mdata[s], months, idx) or -9.0) * 100.0, 2)
            for s in cfg.defensive_symbols
        }
        weights: dict[str, float] = {}
        if is_offensive:
            ranked = sorted(off_scores.items(), key=lambda kv: kv[1], reverse=True)
            chosen = [s for s, _ in ranked[: cfg.top_k]]
            w_slot = 1.0 / max(1, len(chosen))
            for s in chosen:
                weights[s] = round(weights.get(s, 0.0) + w_slot, 6)
        else:
            bil_score = def_scores.get("BIL", 0.0)
            ranked_d = sorted(def_scores.items(), key=lambda kv: kv[1], reverse=True)
            w_slot = 1.0 / max(1, cfg.defensive_top_k)
            for s, sc in ranked_d[: cfg.defensive_top_k]:
                pick = s if sc >= bil_score else "BIL"
                weights[pick] = round(weights.get(pick, 0.0) + w_slot, 6)
        return {
            "regime": "OFFENSIVE" if is_offensive else "DEFENSIVE",
            "is_defensive": not is_offensive,
            "canary_scores_pct": canary_scores,
            "offensive_scores_pct": off_scores,
            "defensive_scores_pct": def_scores,
            "weights": weights,
        }

    # Canonical HAA (13612U unweighted momentum, single TIP canary)
    canary_scores = {
        s: round((score_13612u(mdata[s], months, idx) or -9.0) * 100.0, 2)
        for s in cfg.canary_symbols
    }
    is_offensive = all(v > 0.0 for v in canary_scores.values())
    off_scores = {
        s: round((score_13612u(mdata[s], months, idx) or -9.0) * 100.0, 2)
        for s in cfg.offensive_symbols
    }
    def_scores = {
        s: round((score_13612u(mdata[s], months, idx) or -9.0) * 100.0, 2)
        for s in cfg.defensive_symbols
    }
    safe_pick = max(def_scores, key=lambda k: def_scores[k]) if def_scores else "BIL"

    weights = {}
    if not is_offensive:
        weights[safe_pick] = 1.0
    else:
        ranked = sorted(off_scores.items(), key=lambda kv: kv[1], reverse=True)
        w_slot = 1.0 / max(1, cfg.top_k)
        for s, sc in ranked[: cfg.top_k]:
            pick = s if sc > 0.0 else safe_pick
            weights[pick] = round(weights.get(pick, 0.0) + w_slot, 6)

    return {
        "regime": "OFFENSIVE" if is_offensive else "DEFENSIVE",
        "is_defensive": not is_offensive,
        "canary_scores_pct": canary_scores,
        "offensive_scores_pct": off_scores,
        "defensive_scores_pct": def_scores,
        "safe_harbor": safe_pick,
        "weights": weights,
    }


def _empty_haa_summary(cfg: HAAConfig) -> HaaSummaryDict:
    return {
        "strategy": "HAA",
        "preset": cfg.preset,
        "period": "n/a",
        "months": 0,
        "rebalances": 0,
        "win_rate_pct": 0.0,
        "profit_factor": 0.0,
        "total_return_pct": 0.0,
        "cagr_pct": 0.0,
        "max_dd_pct": 0.0,
        "sharpe": 0.0,
        "calmar": 0.0,
        "defensive_pct": 0.0,
        "green_years": "0/0",
        "yearly_returns_pct": {},
        "total_costs_usd": 0.0,
        "initial_capital": round(cfg.initial_capital, 2),
        "final_equity_usd": round(cfg.initial_capital, 2),
    }


def run_haa_backtest(
    bars_map: dict[str, list[Bar]],
    cfg: HAAConfig,
) -> HaaSummaryDict:
    """Run a strictly causal monthly Total-Return backtest of HAA / BAA-G12."""
    if cfg.initial_capital <= 0:
        raise ValueError("initial_capital must be > 0.")

    missing = [s for s in cfg.required_symbols if s not in bars_map or not bars_map[s]]
    if missing:
        raise ValueError(f"Missing historical bars for required HAA symbols: {', '.join(missing)}")

    mdata = {s: to_monthly_closes(bars_map[s]) for s in cfg.required_symbols}
    common = sorted(set.intersection(*(set(m.keys()) for m in mdata.values())))
    if len(common) < 14:
        return _empty_haa_summary(cfg)

    start_idx = 12
    if cfg.start_year is not None:
        matched = [i for i, ym in enumerate(common) if i >= 12 and ym[0] >= cfg.start_year]
        if not matched:
            return _empty_haa_summary(cfg)
        start_idx = matched[0]
    if start_idx >= len(common) - 1:
        return _empty_haa_summary(cfg)

    eq = cfg.initial_capital
    curve: list[float] = [eq]
    hold: dict[str, float] = {}
    monthly_pnls: list[float] = []
    yr_start: dict[int, float] = {}
    yr_end: dict[int, float] = {}
    rebalances = def_months = total_months = 0
    total_costs = 0.0
    fee_rate = cfg.fee_bps_per_side / 10_000.0

    for i in range(start_idx, len(common) - 1):
        ym_now = common[i]
        ym_nxt = common[i + 1]
        decision = evaluate_haa_allocation(common, mdata, i, cfg)
        new_hold: dict[str, float] = decision["weights"]
        total_months += 1
        if decision["is_defensive"]:
            def_months += 1

        all_keys = set(hold) | set(new_hold)
        turnover = sum(abs(new_hold.get(k, 0.0) - hold.get(k, 0.0)) for k in all_keys) / 2.0
        cost = 0.0
        if turnover > 1e-4:
            cost = max(cfg.min_trade_fee_usd, eq * turnover * fee_rate)
            eq -= cost
            total_costs += cost
            rebalances += 1
        hold = new_hold

        m_ret = 0.0
        for sym, w in hold.items():
            p0 = mdata[sym].get(ym_now)
            p1 = mdata[sym].get(ym_nxt)
            if p0 and p1 and p0 > 0:
                m_ret += w * ((p1 / p0) - 1.0)
        prev_eq = eq
        eq *= (1.0 + m_ret)
        monthly_pnls.append((eq - prev_eq) - cost)
        curve.append(eq)

        y = ym_nxt[0]
        if y not in yr_start:
            yr_start[y] = prev_eq
        yr_end[y] = eq

    yrs = max(1.0 / 12.0, total_months / 12.0)
    tot_ret = ((eq / cfg.initial_capital) - 1.0) * 100.0
    cagr = ((max(eq, 1.0) / cfg.initial_capital) ** (1.0 / yrs) - 1.0) * 100.0 if eq > 0 else -100.0

    peak = cfg.initial_capital
    max_dd = 0.0
    for e in curve:
        peak = max(peak, e)
        if peak > 0:
            max_dd = max(max_dd, (peak - e) / peak * 100.0)

    mrets = [(curve[k] / curve[k - 1]) - 1.0 for k in range(1, len(curve)) if curve[k - 1] > 0]
    mr = sum(mrets) / len(mrets) if mrets else 0.0
    sr = math.sqrt(sum((r - mr) ** 2 for r in mrets) / max(1, len(mrets) - 1)) if len(mrets) > 1 else 0.0
    sharpe = round((mr / sr) * math.sqrt(12.0), 2) if sr > 1e-9 else 0.0
    calmar = round(cagr / max_dd, 2) if max_dd > 1e-6 else 0.0

    wins = [p for p in monthly_pnls if p > 0]
    losses = [p for p in monthly_pnls if p < 0]
    pf = round(sum(wins) / abs(sum(losses)), 2) if losses else (99.9 if wins else 0.0)
    wr = round((len(wins) / len(monthly_pnls)) * 100.0, 1) if monthly_pnls else 0.0

    yr_rets = {str(y): round(((yr_end[y] / yr_start[y]) - 1.0) * 100.0, 1) for y in sorted(yr_start)}
    green_y = sum(1 for v in yr_rets.values() if v > 0)

    return {
        "strategy": "HAA",
        "preset": cfg.preset,
        "period": f"{common[start_idx][0]}-{common[start_idx][1]:02d} -> {common[-1][0]}-{common[-1][1]:02d} ({yrs:.1f}y)",
        "months": total_months,
        "rebalances": rebalances,
        "win_rate_pct": wr,
        "profit_factor": pf,
        "total_return_pct": round(tot_ret, 1),
        "cagr_pct": round(cagr, 1),
        "max_dd_pct": round(max_dd, 1),
        "sharpe": sharpe,
        "calmar": calmar,
        "defensive_pct": round((def_months / max(1, total_months)) * 100.0, 1),
        "green_years": f"{green_y}/{len(yr_rets)}",
        "yearly_returns_pct": yr_rets,
        "total_costs_usd": round(total_costs, 2),
        "initial_capital": round(cfg.initial_capital, 2),
        "final_equity_usd": round(eq, 2),
    }


def generate_synthetic_haa_bars(months_count: int = 36) -> dict[str, list[Bar]]:
    """Deterministic multi-asset synthetic series for offline unit & golden snapshot tests."""
    all_syms = sorted(
        {
            s
            for preset in HAA_PRESETS.values()
            for s in preset.required_symbols
        }
    )
    # Distinct deterministic drift + phase per symbol so momentum rankings rotate cleanly
    params: dict[str, tuple[float, float, float]] = {
        "TIP": (100.0, 0.0025, 0.0),
        "SPY": (400.0, 0.0095, 0.5),
        "QQQ": (350.0, 0.0125, 0.7),
        "IWM": (190.0, 0.0070, 1.2),
        "EFA": (70.0, 0.0055, 1.8),
        "VEA": (48.0, 0.0055, 1.9),
        "EEM": (42.0, 0.0040, 2.5),
        "VWO": (44.0, 0.0040, 2.6),
        "VGK": (62.0, 0.0050, 2.0),
        "EWJ": (65.0, 0.0045, 2.2),
        "VNQ": (85.0, 0.0045, 3.1),
        "DBC": (24.0, 0.0060, 4.0),
        "GLD": (180.0, 0.0085, 3.5),
        "IEF": (96.0, 0.0020, 4.7),
        "TLT": (92.0, 0.0010, 5.2),
        "BIL": (91.0, 0.0032, 0.0),
        "AGG": (98.0, 0.0022, 4.5),
        "LQD": (108.0, 0.0030, 4.2),
        "HYG": (76.0, 0.0050, 1.0),
    }
    bars_map: dict[str, list[Bar]] = {s: [] for s in all_syms}
    start_year, start_month = 2022, 1
    for m in range(months_count):
        y = start_year + (start_month - 1 + m) // 12
        mo = ((start_month - 1 + m) % 12) + 1
        d = dt.date(y, mo, 28)
        for s in all_syms:
            base, drift, phase = params.get(s, (100.0, 0.004, 0.0))
            if s == "BIL":
                px = base * ((1.0 + drift) ** m)
            elif s == "TIP":
                # Dip into defensive regime around months 16..20, then recover
                shock = -0.028 if 16 <= m <= 20 else 0.0045
                prev = bars_map[s][-1].close if bars_map[s] else base
                px = prev * (1.0 + shock) if m > 0 else base
            else:
                prev = bars_map[s][-1].close if bars_map[s] else base
                cyc = math.sin((m / 4.0) + phase) * 0.035
                dip = -0.05 if 16 <= m <= 19 and s in ("SPY", "QQQ", "IWM", "VEA", "EFA", "VWO", "EEM") else 0.0
                px = max(5.0, prev * (1.0 + drift + cyc + dip)) if m > 0 else base
            px = round(px, 4)
            bars_map[s].append(Bar(d, px, round(px * 1.01, 4), round(px * 0.99, 4), px))
    return bars_map
