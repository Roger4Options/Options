"""Canonical US NYSE/CBOE market calendar, DST-aware Eastern Time helpers, and OCC Friday expiry snapping."""

from __future__ import annotations

import datetime as dt


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> dt.date:
    """Return the nth occurrence (1-based) of `weekday` (0=Mon..6=Sun) in (year, month)."""
    first = dt.date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + dt.timedelta(days=offset + (n - 1) * 7)


def _last_weekday(year: int, month: int, weekday: int) -> dt.date:
    """Return the last occurrence of `weekday` in (year, month)."""
    nxt = dt.date(year + 1, 1, 1) if month == 12 else dt.date(year, month + 1, 1)
    last = nxt - dt.timedelta(days=1)
    offset = (last.weekday() - weekday) % 7
    return last - dt.timedelta(days=offset)


def _easter_sunday(year: int) -> dt.date:
    """Anonymous Gregorian algorithm for Easter Sunday (used for NYSE Good Friday)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    rem = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * rem) // 451
    month = (h + rem - 7 * m + 114) // 31
    day = ((h + rem - 7 * m + 114) % 31) + 1
    return dt.date(year, month, day)


def _observed_fixed_holiday(d: dt.date) -> dt.date:
    if d.weekday() == 5:  # Saturday -> observed Friday
        return d - dt.timedelta(days=1)
    if d.weekday() == 6:  # Sunday -> observed Monday
        return d + dt.timedelta(days=1)
    return d


def is_us_market_holiday(d: dt.date) -> bool:
    """True on standard NYSE market holidays (pure stdlib, year-independent; NYSE Rule 7.2 never closes Dec 31)."""
    y = d.year
    nyd = dt.date(y, 1, 1)
    # Per NYSE Rule 7.2, if Jan 1 falls on Saturday, the Exchange does NOT close on Friday Dec 31
    nyd_obs = (nyd + dt.timedelta(days=1)) if nyd.weekday() == 6 else (nyd if nyd.weekday() < 5 else None)
    holidays = {
        _nth_weekday(y, 1, 0, 3),                           # MLK Jr. Day
        _nth_weekday(y, 2, 0, 3),                           # Presidents' Day
        _easter_sunday(y) - dt.timedelta(days=2),           # Good Friday
        _last_weekday(y, 5, 0),                             # Memorial Day
        _observed_fixed_holiday(dt.date(y, 6, 19)),         # Juneteenth
        _observed_fixed_holiday(dt.date(y, 7, 4)),          # Independence Day
        _nth_weekday(y, 9, 0, 1),                           # Labor Day
        _nth_weekday(y, 11, 3, 4),                          # Thanksgiving
        _observed_fixed_holiday(dt.date(y, 12, 25)),        # Christmas
    }
    if nyd_obs is not None:
        holidays.add(nyd_obs)
    return d in holidays


def is_us_early_close_day(d: dt.date) -> bool:
    """True on scheduled NYSE 13:00 ET early-close (half-day) sessions (pure stdlib)."""
    if d.weekday() >= 5 or is_us_market_holiday(d):
        return False
    y = d.year
    thanksgiving = _nth_weekday(y, 11, 3, 4)
    if d == thanksgiving + dt.timedelta(days=1):  # Black Friday
        return True
    if d == dt.date(y, 12, 24) and d.weekday() < 4:  # Christmas Eve
        return True
    if d == dt.date(y, 7, 3) and d.weekday() < 4:  # Day before Independence Day
        return True
    return False


def us_market_close_minutes(d: dt.date) -> int:
    """Regular NYSE close in minutes since midnight ET (780 = 13:00 on half-days, 960 = 16:00 normally)."""
    return 13 * 60 if is_us_early_close_day(d) else 16 * 60


def count_us_trading_days(start_date: dt.date, end_date: dt.date) -> int:
    """Count NYSE trading sessions strictly after `start_date` up to and including `end_date`."""
    if end_date <= start_date:
        return 0
    days = 0
    cur = start_date + dt.timedelta(days=1)
    while cur <= end_date:
        if cur.weekday() < 5 and not is_us_market_holiday(cur):
            days += 1
        cur += dt.timedelta(days=1)
    return days


def previous_us_trading_day(d: dt.date) -> dt.date:
    """Walk backward until `d` is a real US market trading day (not weekend, not NYSE holiday)."""
    cur = d
    while cur.weekday() >= 5 or is_us_market_holiday(cur):
        cur -= dt.timedelta(days=1)
    return cur


def snap_occ_friday_expiry(as_of: dt.date, target_dte: int) -> dt.date:
    """Snap target_dte from `as_of` to the nearest Friday, rolling back if that Friday is a NYSE holiday."""
    raw = as_of + dt.timedelta(days=target_dte)
    delta_fri = (4 - raw.weekday()) % 7
    cand = raw + dt.timedelta(days=delta_fri)
    if delta_fri > 3:
        cand -= dt.timedelta(days=7)
    return previous_us_trading_day(cand)


def next_weekly_fridays(as_of: dt.date) -> tuple[dt.date, dt.date, dt.date]:
    """
    Compute upcoming real OCC weekly option expiration dates for TimeFlies:
      - front_exp: next week's Friday (~8 DTE from Thursday; rolls back to Thu on NYSE holidays)
      - back_exp:  following week's Friday (~15 DTE; rolls back to Thu on NYSE holidays)
      - hard_exit: 2 calendar days before front_exp (snapped to a trading day)
    """
    days_to_fri = (4 - as_of.weekday()) % 7
    if days_to_fri == 0:
        days_to_fri = 7
    front_nominal = as_of + dt.timedelta(days=days_to_fri)
    if (front_nominal - as_of).days < 5:
        front_nominal += dt.timedelta(days=7)
    back_nominal = front_nominal + dt.timedelta(days=7)
    front_exp = previous_us_trading_day(front_nominal)
    back_exp = previous_us_trading_day(back_nominal)
    hard_exit = previous_us_trading_day(front_exp - dt.timedelta(days=2))
    return front_exp, back_exp, hard_exit


def to_ny_time(now_utc: dt.datetime | None = None) -> dt.datetime:
    """Convert UTC datetime to exact US Eastern time (handles EDT/EST DST cleanly on Windows without tzdata)."""
    t = now_utc or dt.datetime.now(dt.UTC)
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.UTC)
    else:
        t = t.astimezone(dt.UTC)
    y = t.year
    dst_start_utc = dt.datetime.combine(_nth_weekday(y, 3, 6, 2), dt.time(7, 0), tzinfo=dt.UTC)
    dst_end_utc = dt.datetime.combine(_nth_weekday(y, 11, 6, 1), dt.time(6, 0), tzinfo=dt.UTC)
    offset = dt.timedelta(hours=-4) if (dst_start_utc <= t < dst_end_utc) else dt.timedelta(hours=-5)
    return t.astimezone(dt.timezone(offset))


def is_us_market_hours(now_utc: dt.datetime | None = None) -> bool:
    """True during regular NYSE/CBOE session (09:25-16:05 ET normally; 09:25-13:05 ET on early-close half-days)."""
    ny = to_ny_time(now_utc)
    if ny.weekday() >= 5 or is_us_market_holiday(ny.date()):
        return False
    mins = ny.hour * 60 + ny.minute
    close_mins = us_market_close_minutes(ny.date())
    return (9 * 60 + 25) <= mins <= (close_mins + 5)


def is_timeflies_entry_window(now_utc: dt.datetime | None = None) -> bool:
    """True on Thursday late U.S. session (13:30-16:00 ET; 11:00-13:00 ET on early-close Thursdays like Dec 24)."""
    ny = to_ny_time(now_utc)
    if ny.weekday() != 3 or is_us_market_holiday(ny.date()):
        return False
    mins = ny.hour * 60 + ny.minute
    if is_us_early_close_day(ny.date()):
        return (11 * 60) <= mins <= (13 * 60)
    return (13 * 60 + 30) <= mins <= (16 * 60)
