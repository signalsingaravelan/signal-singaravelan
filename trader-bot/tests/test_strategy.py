"""Tests for QQQ split detection/rescaling and Massive.com failure handling in TradingStrategy."""

from datetime import date
from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pandas_market_calendars as mcal
import pytest

from algo_trader.core import strategy as strategy_module
from algo_trader.core.strategy import (
    SplitCheckError,
    TradingStrategy,
    bar_dates,
    detect_split_ratio,
    rescale_history,
)
from algo_trader.models import Severity, Signal

MONDAY = date(2026, 12, 7)        # run date
FRIDAY = date(2026, 12, 4)        # latest completed session on that Monday
THURSDAY = date(2026, 12, 3)      # last row in the stored CSV


def make_history(end: date, n: int = 300, seed: int = 0) -> pd.DataFrame:
    """n NYSE sessions of synthetic QQQ bars ending on `end`."""
    sessions = mcal.get_calendar("NYSE").schedule(start_date=date(2025, 1, 1), end_date=end).index
    sessions = sessions[-n:]
    rng = np.random.default_rng(seed)
    close = 500 * np.cumprod(1 + rng.normal(0.0005, 0.01, n))
    return pd.DataFrame({
        "Date": pd.to_datetime(sessions.date),
        "Open": close * 0.998,
        "High": close * 1.006,
        "Low": close * 0.994,
        "Close": close,
        "Volume": rng.integers(30_000_000, 60_000_000, n),
    })


def fetched_bars(stored: pd.DataFrame, ratio: float = 1.0, extra_dates=(FRIDAY,)) -> pd.DataFrame:
    """Massive.com response: the last 5 stored days (split-adjusted by `ratio`) plus new sessions."""
    overlap = rescale_history(stored.tail(5), ratio)
    last_close = overlap["Close"].iloc[-1]
    extra = pd.DataFrame({
        "Date": pd.to_datetime(list(extra_dates)),
        "Open": last_close, "High": last_close * 1.01, "Low": last_close * 0.99,
        "Close": last_close * 1.002, "Volume": 40_000_000,
    })
    return pd.concat([overlap, extra], ignore_index=True)


# --- detect_split_ratio / rescale_history ------------------------------------------------

def test_no_split_returns_none():
    stored = make_history(THURSDAY, n=10)
    assert detect_split_ratio(stored.tail(5), stored.tail(5)) is None


def test_small_rounding_differences_are_not_a_split():
    stored = make_history(THURSDAY, n=10)
    fetched = stored.tail(5).copy()
    fetched["Close"] = fetched["Close"] * 1.004
    assert detect_split_ratio(stored.tail(5), fetched) is None


@pytest.mark.parametrize("ratio", [2.0, 1.25, 1 / 3])
def test_clean_split_returns_ratio(ratio):
    stored = make_history(THURSDAY, n=10)
    fetched = rescale_history(stored.tail(5), ratio)
    assert detect_split_ratio(stored.tail(5), fetched) == pytest.approx(ratio)


def test_inconsistent_ratios_raise():
    stored = make_history(THURSDAY, n=10).tail(5)
    fetched = stored.copy()
    fetched.loc[fetched.index[-2:], "Close"] /= 2  # only some days look split
    with pytest.raises(SplitCheckError, match="inconsistent"):
        detect_split_ratio(stored, fetched)


def test_consistent_but_small_mismatch_raises():
    stored = make_history(THURSDAY, n=10).tail(5)
    fetched = stored.copy()
    fetched["Close"] /= 1.05
    with pytest.raises(SplitCheckError, match="too small"):
        detect_split_ratio(stored, fetched)


def test_no_overlap_raises():
    stored = make_history(THURSDAY, n=10)
    with pytest.raises(SplitCheckError, match="no overlapping"):
        detect_split_ratio(stored.head(5), stored.tail(5))


def test_rescale_history_adjusts_prices_and_volume():
    df = pd.DataFrame({"Date": pd.to_datetime(["2026-01-02"]), "Open": [100.0], "High": [110.0],
                       "Low": [90.0], "Close": [105.0], "Volume": [1_000_001]})
    out = rescale_history(df, 2.0)
    assert out[["Open", "High", "Low", "Close"]].iloc[0].tolist() == [50.0, 55.0, 45.0, 52.5]
    assert out["Volume"].iloc[0] == 2_000_002
    assert out["Volume"].dtype.kind == "i"
    assert df["Close"].iloc[0] == 105.0  # input untouched


# --- bar_dates / _fetch_qqq_bars ---------------------------------------------------------

# Raw `t` values as Massive.com sent them on 2026-12-08.
T_DEC_04 = 1796360400000  # 2026-12-04 05:00 UTC = midnight ET (the usual stamp)
T_DEC_07 = 1796608800000  # 2026-12-07 02:00 UTC = 21:00 ET Sunday 12-06 (the early stamp)


@pytest.mark.parametrize("t_ms, expected", [
    (T_DEC_04, "2026-12-04"),
    (T_DEC_07, "2026-12-07"),
    (1781668800000, "2026-06-17"),  # summer: 04:00 UTC = midnight EDT
])
def test_bar_dates_snaps_to_session(t_ms, expected):
    assert bar_dates(pd.Series([t_ms])).iloc[0] == pd.Timestamp(expected)


def test_fetch_qqq_bars_dates_early_stamped_bar_correctly(monkeypatch):
    response = MagicMock()
    response.json.return_value = {"results": [
        {"t": T_DEC_04, "o": 660.0, "h": 661.0, "l": 650.0, "c": 654.41, "v": 53360591.9},
        {"t": T_DEC_07, "o": 650.0, "h": 652.0, "l": 640.0, "c": 644.16, "v": 39523934.5},
    ]}
    monkeypatch.setattr(strategy_module, "get_secret_value", lambda name: "key")
    monkeypatch.setattr(strategy_module.requests, "get", MagicMock(return_value=response))

    df = TradingStrategy.__new__(TradingStrategy)._fetch_qqq_bars("2026-12-04", "2026-12-07")

    assert df["Date"].dt.strftime("%Y-%m-%d").tolist() == ["2026-12-04", "2026-12-07"]


# --- get_signal flow ---------------------------------------------------------------------

@pytest.fixture
def strategy(tmp_path, monkeypatch):
    """TradingStrategy with S3, Massive.com and notifications mocked; runs in a temp dir."""
    monkeypatch.chdir(tmp_path)
    s = TradingStrategy.__new__(TradingStrategy)
    s.logger = MagicMock()
    s.notifications = MagicMock()
    s.s3 = MagicMock()
    s.bucket_name = "test-bucket"
    s._bucket_initialized = True
    s._upload_dataframe_to_s3 = MagicMock(return_value=True)

    s.uploaded = {}

    def capture_upload(local_path, key):
        s.uploaded[key] = pd.read_csv(local_path) if key.endswith(".csv") else True
        return True

    s._upload_file_to_s3 = MagicMock(side_effect=capture_upload)
    return s


def run(strategy, stored, fetched=None, fetch_error=None):
    csv = stored.copy()
    csv["Date"] = csv["Date"].dt.strftime("%Y-%m-%d")  # as read back from S3
    strategy._load_csv_from_s3 = MagicMock(return_value=csv)
    strategy._fetch_qqq_bars = MagicMock(return_value=fetched, side_effect=fetch_error)
    return strategy.get_signal(today=MONDAY)


def severities(strategy):
    return [c.args[1] for c in strategy.notifications.send_notification.call_args_list]


def test_no_split_appends_latest_session(strategy):
    stored = make_history(THURSDAY)
    signal = run(strategy, stored, fetched_bars(stored))

    assert signal in (Signal.BULLISH, Signal.BEARISH)
    strategy._fetch_qqq_bars.assert_called_once_with(stored["Date"].iloc[-5].strftime("%Y-%m-%d"), "2026-12-04")
    saved = strategy.uploaded["qqq-price-history.csv"]
    assert len(saved) == len(stored) + 1
    assert saved["Date"].iloc[-1] == "2026-12-04"
    strategy._upload_dataframe_to_s3.assert_not_called()
    assert severities(strategy) == [Severity.INFO]


def test_split_rescales_history_backs_up_and_continues(strategy):
    stored = make_history(THURSDAY)
    signal = run(strategy, stored, fetched_bars(stored, ratio=2.0))

    assert signal in (Signal.BULLISH, Signal.BEARISH)

    backup_df, backup_key = strategy._upload_dataframe_to_s3.call_args.args
    assert backup_key == "qqq-price-history.pre-split-20261207.csv"
    assert backup_df["Close"].tolist() == pytest.approx(stored["Close"].tolist())

    saved = strategy.uploaded["qqq-price-history.csv"]
    assert len(saved) == len(stored) + 1
    assert saved["Close"].iloc[0] == pytest.approx(stored["Close"].iloc[0] / 2)
    assert saved["Volume"].iloc[0] == stored["Volume"].iloc[0] * 2

    assert severities(strategy) == [Severity.WARNING, Severity.INFO]
    warning = strategy.notifications.send_notification.call_args_list[0].args[2]
    assert "split detected" in warning and "2.00" in warning


def test_history_matches_next_day_after_rescale(strategy):
    """After a rescale is uploaded, the following run sees no split (no repeat warning)."""
    stored = make_history(THURSDAY)
    run(strategy, stored, fetched_bars(stored, ratio=2.0))
    rescaled = strategy.uploaded["qqq-price-history.csv"].copy()
    rescaled["Date"] = pd.to_datetime(rescaled["Date"])

    strategy.notifications.reset_mock()
    strategy._upload_dataframe_to_s3.reset_mock()
    tuesday = date(2026, 12, 8)
    csv = rescaled.copy()
    csv["Date"] = csv["Date"].dt.strftime("%Y-%m-%d")
    strategy._load_csv_from_s3 = MagicMock(return_value=csv)
    strategy._fetch_qqq_bars = MagicMock(return_value=fetched_bars(rescaled, extra_dates=(MONDAY,)))
    signal = strategy.get_signal(today=tuesday)

    assert signal in (Signal.BULLISH, Signal.BEARISH)
    strategy._upload_dataframe_to_s3.assert_not_called()
    assert severities(strategy) == [Severity.INFO]


def assert_halted(strategy, signal, text):
    assert signal == Signal.HALT
    assert severities(strategy) == [Severity.ERROR]
    assert text in strategy.notifications.send_notification.call_args.args[2]
    assert strategy.uploaded == {}  # neither CSV nor Excel written to S3


def test_fetch_failure_halts(strategy):
    signal = run(strategy, make_history(THURSDAY), fetch_error=Exception("timeout"))
    assert_halted(strategy, signal, "Failed to fetch QQQ data")


def test_empty_response_halts(strategy):
    empty = pd.DataFrame(columns=["Date", "Open", "High", "Low", "Close", "Volume"])
    signal = run(strategy, make_history(THURSDAY), empty)
    assert_halted(strategy, signal, "returned no QQQ data")


def test_missing_latest_session_halts(strategy):
    stored = make_history(THURSDAY)
    signal = run(strategy, stored, fetched_bars(stored, extra_dates=()))
    assert_halted(strategy, signal, "latest completed session 2026-12-04 is missing")


def test_non_trading_day_bar_halts(strategy):
    stored = make_history(THURSDAY)
    sunday = date(2026, 12, 6)
    signal = run(strategy, stored, fetched_bars(stored, extra_dates=(FRIDAY, sunday)))
    assert_halted(strategy, signal, "non-trading days: 2026-12-06")


def test_inconsistent_mismatch_halts(strategy):
    stored = make_history(THURSDAY)
    fetched = fetched_bars(stored)
    fetched.loc[0, "Close"] /= 2
    signal = run(strategy, stored, fetched)
    assert_halted(strategy, signal, "price history check failed")


def test_backup_failure_halts_without_rescaling(strategy):
    strategy._upload_dataframe_to_s3 = MagicMock(return_value=False)
    stored = make_history(THURSDAY)
    signal = run(strategy, stored, fetched_bars(stored, ratio=2.0))
    assert_halted(strategy, signal, "backing up price history")


def test_up_to_date_history_skips_fetch(strategy):
    stored = make_history(FRIDAY)
    signal = run(strategy, stored)
    assert signal in (Signal.BULLISH, Signal.BEARISH)
    strategy._fetch_qqq_bars.assert_not_called()
