"""
app.py — Portfolio Tracker (Flask Backend)
Run:  python app.py
Open: http://localhost:5000
"""

import os
import json
import time
import calendar
import tempfile
import hashlib
import re
import secrets
import requests
from datetime import datetime, timezone, date, timedelta
from dotenv import load_dotenv

from flask import Flask, jsonify, send_from_directory, request, send_file, render_template, redirect, url_for
from flask_cors import CORS
import yfinance as yf

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Persistent data directory
DATA_DIR = os.path.join(BASE_DIR, "data")
os.makedirs(DATA_DIR, exist_ok=True)

HOLDINGS_FILE = os.path.join(DATA_DIR, "holdings.json")
WATCHLIST_FILE = os.path.join(DATA_DIR, "watchlist.json")
BENCHMARKS_FILE = os.path.join(DATA_DIR, "benchmarks.json")
if not os.path.exists(BENCHMARKS_FILE):
    with open(BENCHMARKS_FILE, "w", encoding="utf-8") as _benchmarks_file:
        json.dump([], _benchmarks_file)
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
SUPPORTED_CURRENCIES = {"EUR", "USD", "GBP", "CHF"}
TRANSLATIONS_DIR = os.path.join(BASE_DIR, "static", "translations")
DEFAULT_LANGUAGE = "de"
_LANGUAGE_CODE_RE = re.compile(r"^[a-z]{2,3}(?:-[a-z0-9]{2,8})*$")
_SETTINGS_DEFAULTS = {"currencyPreference": "auto", "currency": "EUR", "languagePreference": "auto", "language": DEFAULT_LANGUAGE}

AV_BASE    = "https://www.alphavantage.co/query"
# .env laden, falls vorhanden
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
AV_API_KEY = os.getenv("AV_API_KEY")

print(f"Alpha Vantage API-Key geladen: {'JA' if AV_API_KEY else 'NEIN'}")
print(f"API-Key Länge: {len(AV_API_KEY) if AV_API_KEY else 0}")

CACHE_DIR = os.path.join(DATA_DIR, "financials_cache")
os.makedirs(CACHE_DIR, exist_ok=True)

app = Flask(__name__)
CORS(app)

# ── Hardcoded fallback (used only if holdings.json is completely missing) ────────
# Keep generic — must never contain real personal holdings.
_FALLBACK_HOLDINGS = [
    {"ticker": "SCHD", "shares": 10, "avgCost": 26.00},
    {"ticker": "JNJ",  "shares":  5, "avgCost": 150.00},
    {"ticker": "PG",   "shares":  3, "avgCost": 140.00},
]

TAX_RATE  = 0.25     # Israeli capital gains tax
CACHE_TTL = 900      # 15 minutes

GOAL_FILE = os.path.join(DATA_DIR, "goal.json")
BANKS_FILE = os.path.join(DATA_DIR, "banks.json")
TAX_SETTINGS_FILE = os.path.join(DATA_DIR, "tax_settings.json")
_TAX_SETTINGS_DEFAULTS = {"country": "DE", "assetType": "private"}
CALENDAR_TOKEN_FILE = os.path.join(DATA_DIR, "calendar_token.json")
_GOAL_DEFAULTS = {"goal": 24_000, "milestones": [6000, 12000, 18000, 24000]}

_fx_cache = {}
_fx_cache_time = None
_logo_negative_cache = {}


def _fx_usd_per_unit(ticker: str):
    """Return USD for one unit of the currency represented by a Yahoo FX ticker."""
    instrument = yf.Ticker(ticker)
    value = None
    try:
        value = instrument.fast_info.get("last_price")
    except Exception:
        pass
    if not value:
        history = instrument.history(period="5d")
        if history is not None and not history.empty:
            closes = history["Close"].dropna()
            if not closes.empty:
                value = closes.iloc[-1]
    value = float(value) if value is not None else None
    if value is None or value <= 0:
        raise ValueError(f"Kein gültiger FX-Kurs für {ticker}")
    return value


def get_fx_rates():
    """Return units of each currency per 1 EUR (15-minute cache).

    Yahoo pair symbols are quoted as USD per one unit of the first currency:
    EURUSD=X, GBPUSD=X and CHFUSD=X. We derive all rates from those USD quotes.
    """
    global _fx_cache, _fx_cache_time

    now = time.time()
    if _fx_cache and _fx_cache_time and now - _fx_cache_time < 900:
        return _fx_cache

    try:
        usd_per_eur = _fx_usd_per_unit("EURUSD=X")
        if not usd_per_eur:
            raise ValueError("EURUSD=X lieferte keinen gültigen Kurs")

        rates = {
            "EUR": 1.0,
            "USD": usd_per_eur,
        }

        # Convert USD-per-unit quotes into units of currency per 1 EUR.
        for currency, ticker in (("GBP", "GBPUSD=X"), ("CHF", "CHFUSD=X")):
            try:
                usd_per_unit = _fx_usd_per_unit(ticker)
                if usd_per_unit:
                    rates[currency] = usd_per_eur / usd_per_unit
            except Exception as exc:
                print(f"[FX DEBUG] {currency}-Kurs nicht verfügbar: {repr(exc)}", flush=True)

        _fx_cache = rates
        _fx_cache_time = now

    except Exception as exc:
        print(f"[FX DEBUG] Wechselkursabruf fehlgeschlagen: {repr(exc)}", flush=True)
        # Keep last known rates if the provider is temporarily unavailable.
        if not _fx_cache:
            _fx_cache = {"EUR": 1.0}

    return _fx_cache


def convert_currency(amount, from_currency, to_currency="EUR"):
    """Convert an amount using EUR-based rates; supports Yahoo's GBp quote unit."""
    if amount is None:
        return None

    source = str(from_currency or "USD").strip().upper()
    target = str(to_currency or "").strip().upper()
    value = float(amount)

    # Yahoo sometimes reports UK securities in pence rather than pounds.
    if str(from_currency or "").strip() == "GBp":
        source = "GBP"
        value /= 100.0

    if not source or not target:
        print(f"[FX DEBUG] Ungültige Währungsangabe: {from_currency} -> {to_currency}", flush=True)
        return None

    if source == target:
        return value

    rates = get_fx_rates()
    source_rate = rates.get(source)
    target_rate = rates.get(target)

    if not source_rate or not target_rate:
        print(
            f"[FX DEBUG] Kein Wechselkurs | Von={source} | Nach={target} | Kurse={rates}",
            flush=True,
        )
        return None

    # Rates are units of each currency per 1 EUR.
    return value * target_rate / source_rate


def to_eur(amount, currency):
    """Backward-compatible wrapper; new code should use convert_currency()."""
    return convert_currency(amount, currency, "EUR")

def load_goal() -> dict:
    """Read goal settings from goal.json; return defaults if missing/corrupt."""
    if not os.path.exists(GOAL_FILE):
        return dict(_GOAL_DEFAULTS)
    try:
        with open(GOAL_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        g  = float(data.get("goal", 24_000))
        ms = [float(x) for x in data.get("milestones", _GOAL_DEFAULTS["milestones"])]
        return {"goal": g, "milestones": ms}
    except Exception:
        return dict(_GOAL_DEFAULTS)

def load_banks() -> list:
    try:
        with open(BANKS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError) as e:
        app.logger.error("Fehler beim Laden von banks.json: %r", e)
        return []

def save_banks(banks: list) -> None:
    tmp_fd, tmp_path = tempfile.mkstemp(dir=DATA_DIR, suffix=".tmp")
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
            json.dump(banks, f, indent=2, ensure_ascii=False)
        os.replace(tmp_path, BANKS_FILE)
    except Exception:
        try: os.unlink(tmp_path)
        except OSError: pass
        raise

def load_tax_settings() -> dict:
    try:
        with open(TAX_SETTINGS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return dict(_TAX_SETTINGS_DEFAULTS)
        country = str(data.get("country", "DE")).upper()
        asset_type = str(data.get("assetType", "private")).lower()
        return {"country": country if country in ("DE", "OTHER") else "DE",
                "assetType": asset_type if asset_type in ("private", "business") else "private"}
    except (OSError, json.JSONDecodeError):
        return dict(_TAX_SETTINGS_DEFAULTS)

def save_tax_settings(data: dict) -> None:
    tmp_fd, tmp_path = tempfile.mkstemp(dir=DATA_DIR, suffix=".tmp")
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(tmp_path, TAX_SETTINGS_FILE)
    except Exception:
        try: os.unlink(tmp_path)
        except OSError: pass
        raise

_TAX_EXEMPTION_RATES = {
    "none": 0.0,
    "equity": 0.30,
    "mixed": 0.15,
    "real_estate": 0.60,
    "foreign_real_estate": 0.80,
}

def _tax_exemption_rate(category: str, settings: dict) -> float:
    if settings.get("country") != "DE" or settings.get("assetType") != "private":
        return 0.0
    return _TAX_EXEMPTION_RATES.get(str(category or "none"), 0.0)

def bank_exists(name: str) -> bool:
    key = str(name or "").strip().casefold()
    return bool(key) and any(isinstance(x, dict) and str(x.get("name", "")).strip().casefold() == key for x in load_banks())


def save_goal(data: dict) -> None:
    """Atomically write goal settings to goal.json."""
    tmp_fd, tmp_path = tempfile.mkstemp(dir=DATA_DIR, suffix=".tmp")
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp_path, GOAL_FILE)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise

_cache: dict = {}

# ── Holdings persistence ───────────────────────────────────────────────────────

def load_holdings() -> list:
    """Read holdings from JSON file; seed from fallback if file is absent."""
    if not os.path.exists(HOLDINGS_FILE):
        save_holdings(_FALLBACK_HOLDINGS)
        return list(_FALLBACK_HOLDINGS)
    try:
        with open(HOLDINGS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return list(_FALLBACK_HOLDINGS)


def save_holdings(holdings: list) -> None:
    """Atomically write holdings to disk (temp file + os.replace)."""
    tmp_fd, tmp_path = tempfile.mkstemp(dir=DATA_DIR, suffix=".tmp")
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
            json.dump(holdings, f, indent=2)
        os.replace(tmp_path, HOLDINGS_FILE)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def load_benchmarks() -> list:
    """Load configured market benchmarks; a missing file means no benchmarks."""
    try:
        with open(BENCHMARKS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            return []
        return [
            item for item in data
            if isinstance(item, dict)
            and re.fullmatch(r"[A-Z0-9.^=_-]{1,30}", str(item.get("ticker", "")).upper())
        ]
    except (OSError, ValueError, TypeError):
        return []


def save_benchmarks(benchmarks: list) -> None:
    """Atomically persist benchmark configuration in the Docker data volume."""
    tmp_fd, tmp_path = tempfile.mkstemp(dir=DATA_DIR, suffix=".tmp")
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
            json.dump(benchmarks, f, indent=2, ensure_ascii=False)
        os.replace(tmp_path, BENCHMARKS_FILE)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def get_available_languages() -> list:
    """Discover available translations from <language-code>.json files."""
    try:
        os.makedirs(TRANSLATIONS_DIR, exist_ok=True)
        languages = []
        for filename in os.listdir(TRANSLATIONS_DIR):
            if not filename.lower().endswith(".json"):
                continue
            code = filename[:-5].lower()
            if not _LANGUAGE_CODE_RE.fullmatch(code):
                continue
            path = os.path.join(TRANSLATIONS_DIR, filename)
            try:
                with open(path, "r", encoding="utf-8") as translation_file:
                    payload = json.load(translation_file)
                if isinstance(payload, dict):
                    languages.append(code)
            except (OSError, ValueError):
                app.logger.warning("Übersetzungsdatei übersprungen: %s", filename)
        return sorted(set(languages))
    except OSError:
        app.logger.exception("Übersetzungsordner konnte nicht gelesen werden")
        return [DEFAULT_LANGUAGE]


def load_app_settings() -> dict:
    """Load persisted app preferences; legacy installs default to auto/EUR/German."""
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError, TypeError):
        data = {}

    currency_preference = str(data.get("currencyPreference", "auto")).upper()
    currency = str(data.get("currency", "EUR")).upper()
    if currency_preference != "AUTO" and currency_preference not in SUPPORTED_CURRENCIES:
        currency_preference = "AUTO"
    if currency not in SUPPORTED_CURRENCIES:
        currency = "EUR"

    available_languages = get_available_languages()
    if DEFAULT_LANGUAGE not in available_languages:
        available_languages.insert(0, DEFAULT_LANGUAGE)

    language_preference = str(data.get("languagePreference", "auto")).lower()
    language = str(data.get("language", DEFAULT_LANGUAGE)).lower()
    if language_preference != "auto" and language_preference not in available_languages:
        language_preference = "auto"
    if language not in available_languages:
        language = DEFAULT_LANGUAGE

    return {
        "currencyPreference": "auto" if currency_preference == "AUTO" else currency_preference,
        "currency": currency,
        "languagePreference": language_preference,
        "language": language,
    }


def save_app_settings(data: dict) -> None:
    tmp_fd, tmp_path = tempfile.mkstemp(dir=DATA_DIR, suffix=".tmp")
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(tmp_path, SETTINGS_FILE)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def get_portfolio_currency() -> str:
    return load_app_settings()["currency"]


def _clear_portfolio_cache():
    """Invalidate all portfolio-derived cache entries."""
    for key in list(_cache):
        if key.startswith(("portfolio_", "income_", "perf_")):
            _cache.pop(key, None)


# ── Cache helpers ──────────────────────────────────────────────────────────────

def _cget(key):
    e = _cache.get(key)
    return e["d"] if (e and time.monotonic() - e["t"] < CACHE_TTL) else None

def _cset(key, data):
    _cache[key] = {"t": time.monotonic(), "d": data}

# ── yfinance helpers ───────────────────────────────────────────────────────────

def _price(info: dict):
    """ETF-safe current price: tries multiple yfinance keys."""
    for k in ("currentPrice", "regularMarketPrice", "navPrice", "previousClose"):
        v = info.get(k)
        if v is not None and v != 0:
            return float(v)
    return None

def _s(info: dict, key: str):
    v = info.get(key)
    return v if v is not None else None

def _ann_div_last4q(divs) -> float:
    """Sum of the last 4 raw dividend payments (handles ETFs better than trailingAnnualDividendRate)."""
    if divs is None or divs.empty:
        return 0.0
    return float(divs.tail(4).sum())

def _quarterly_history(divs, n: int = 12) -> list:
    """Last n quarter-resampled dividend sums as [{date, amount}]."""
    if divs is None or divs.empty:
        return []
    try:
        q = divs.resample("QE").sum().tail(n)
        return [
            {"date": ts.strftime("%Y-%m-%d"), "amount": round(float(v), 6)}
            for ts, v in q.items() if v > 0
        ]
    except Exception:
        return []

def _streak(divs) -> int:
    """Consecutive full calendar years of rising annual dividends."""
    if divs is None or divs.empty:
        return 0
    try:
        annual = divs.resample("YE").sum()
        annual = annual[annual.index.year < datetime.now().year]
        vals = list(annual.values)
        if len(vals) < 2:
            return 0
        count = 0
        for i in range(len(vals) - 1, 0, -1):
            if vals[i] > vals[i - 1] * 1.001:
                count += 1
            else:
                break
        return count
    except Exception:
        return 0

def _add_months(d: date, n: int) -> date:
    """Add n months to date d, clamping to valid days."""
    total = d.month - 1 + n
    yr = d.year + total // 12
    mo = total % 12 + 1
    max_day = calendar.monthrange(yr, mo)[1]
    return date(yr, mo, min(d.day, max_day))


def _load_calendar_token() -> str:
    """Load the private calendar subscription token, creating it once if needed."""
    try:
        with open(CALENDAR_TOKEN_FILE, "r", encoding="utf-8") as f:
            token = str(json.load(f).get("token", "")).strip()
            if len(token) >= 40:
                return token
    except (OSError, ValueError, AttributeError):
        pass

    token = secrets.token_urlsafe(48)
    tmp_fd, tmp_path = tempfile.mkstemp(dir=DATA_DIR, suffix=".tmp")
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
            json.dump({"token": token}, f)
        os.replace(tmp_path, CALENDAR_TOKEN_FILE)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
    return token



def _calendar_projection(port: dict, today: date, month_count: int = 12) -> dict:
    """Build monthly dividend totals with the latest historical payment
    included in the rolling 12-month window, plus future projections.
    """
    months = {}

    # Rollierendes Zeitfenster: aktueller Monat + 11 Folgemonate
    for i in range(month_count):
        total = today.month - 1 + i
        yr = today.year + total // 12
        mo = total % 12 + 1

        months[f"{yr:04d}-{mo:02d}"] = {
            "total": 0.0,
            "realizedTotal": 0.0,
            "projectedTotal": 0.0,
            "holdings": []
        }

    for h in port.get("holdings", []):
        last_date_str = h.get("lastPaymentDate")
        last_amt = h.get("lastPaymentAmount") or 0.0
        freq = h.get("divFrequency") or 4
        shares = h.get("shares") or 0

        if not last_date_str or not last_amt or not shares:
            continue

        try:
            last_pay = date.fromisoformat(last_date_str)
            freq = int(freq)

            if freq not in (1, 2, 4, 12):
                freq = 4

        except (TypeError, ValueError):
            continue

        # Betrag der letzten historischen Ausschüttung berechnen
        # lastPaymentAmount is already expressed in the portfolio currency.
        # _portfolio() is currency-specific, so do not convert it a second time.
        amount_converted = round(float(last_amt) * float(shares), 2)

        # 1. Letzte historische Ausschüttung aufnehmen,
        #    sofern sie innerhalb des angezeigten Zeitraums liegt.
        realized_key = last_pay.strftime("%Y-%m")

        if last_pay <= today and realized_key in months:
            event = {
                "date": last_pay.isoformat(),
                "ticker": h.get("ticker", ""),
                "bank": h.get("bank", ""),
                "amount": amount_converted,
                "projected": False
            }

            months[realized_key]["total"] = round(
                months[realized_key]["total"] + amount_converted, 2
            )
            months[realized_key]["realizedTotal"] = round(
                months[realized_key]["realizedTotal"] + amount_converted, 2
            )
            months[realized_key]["holdings"].append(event)

        # 2. Zukünftige Ausschüttungen prognostizieren
        months_step = 12 // freq
        projected = last_pay

        for _ in range(freq + 2):
            projected = _add_months(projected, months_step)
            key = projected.strftime("%Y-%m")

            if key not in months:
                continue

            event = {
                "date": projected.isoformat(),
                "ticker": h.get("ticker", ""),
                "bank": h.get("bank", ""),
                "amount": amount_converted,
                "projected": True
            }

            months[key]["total"] = round(
                months[key]["total"] + amount_converted, 2
            )
            months[key]["projectedTotal"] = round(
                months[key]["projectedTotal"] + amount_converted, 2
            )
            months[key]["holdings"].append(event)

    return months


def _ics_escape(value) -> str:
    value = str(value or "")
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "")


def _ics_fold(line: str) -> str:
    """Fold long iCalendar lines at 75 UTF-8 octets."""
    chunks = []
    current = ""
    size = 0
    for char in line:
        char_size = len(char.encode("utf-8"))
        if size + char_size > 75 and current:
            chunks.append(current)
            current = " " + char
            size = 1 + char_size
        else:
            current += char
            size += char_size
    chunks.append(current)
    return "\r\n".join(chunks)

def _detect_div_frequency(divs) -> tuple:
    """Detect actual dividend payment frequency from history.
    Returns (frequency: int, is_estimated: bool).
    frequency is one of 1 (annual), 2 (semi-annual), 4 (quarterly), 12 (monthly).

    Strategy:
    1. Try a 2-year window first. If it has >= 8 payments, use it.
    2. Otherwise fall back to ALL available history (handles new tickers like QQQI).
    3. Compute avg_per_year from total payments / months spanned, then snap to standard freq.
    4. is_estimated = True if total_payments < 4.
    """
    if divs is None or divs.empty:
        return 4, True
    try:
        import pandas as pd

        # ── Try 2-year window first ────────────────────────────────────────────
        cutoff = pd.Timestamp.now(tz="UTC") - pd.DateOffset(years=2)
        idx = divs.index
        if idx.tz is None:
            idx = idx.tz_localize("UTC")
        recent = divs[idx >= cutoff]

        if len(recent) >= 8:
            working = recent
        else:
            # Fall back to full history for new/short-history tickers
            working = divs

        if len(working) < 2:
            return 4, True

        # ── Compute avg payments per year from span ────────────────────────────
        first_date = working.index[0]
        last_date  = working.index[-1]
        months_spanned = (last_date - first_date).days / 30.44

        if months_spanned < 1:
            return 4, True

        total_payments = len(working)
        avg_per_year   = (total_payments / months_spanned) * 12

        # ── Snap to nearest standard frequency ────────────────────────────────
        if avg_per_year >= 10:
            freq = 12
        elif avg_per_year >= 3:
            freq = 4
        elif avg_per_year >= 1.5:
            freq = 2
        else:
            freq = 1

        is_estimated = total_payments < 4
        return freq, is_estimated

    except Exception:
        return 4, True


def _div_cagr(divs, n: int):
    """n-year dividend CAGR from annual dividend sums. Returns None if history is insufficient."""
    if divs is None or divs.empty:
        return None
    try:
        ann_q    = divs.resample("YE").sum()
        now_yr   = datetime.now().year
        ann_full = ann_q[ann_q.index.year < now_yr]
        ann_dict = {int(ts.year): float(v) for ts, v in ann_full.items() if v > 0}
        yrs      = sorted(ann_dict)
        if len(yrs) < n + 1:
            return None
        start = ann_dict[yrs[-(n + 1)]]
        end   = ann_dict[yrs[-1]]
        return round((end / start) ** (1 / n) - 1, 6) if start > 0 else None
    except Exception:
        return None


def _etf_distribution_score(divs) -> dict:
    """
    ETF rating based on distribution continuity and stability.
    This is a distribution-profile rating, not a fund safety rating.
    """
    if divs is None or divs.empty:
        return {"score": None, "grade": "N/A", "factors": {}, "factorCount": 0}

    try:
        annual = divs.resample("YE").sum()
        current_year = datetime.now().year

        # Only completed calendar years, maximum 5 years
        annual = annual[annual.index.year < current_year]
        annual = annual.tail(5)

        if len(annual) < 3:
            return {"score": None, "grade": "N/A", "factors": {}, "factorCount": 0}

        values = {
            int(ts.year): float(value)
            for ts, value in annual.items()
        }

        positive_years = [year for year, value in values.items() if value > 0]

        # At least 3 years with distributions are required
        if len(positive_years) < 3:
            return {"score": None, "grade": "N/A", "factors": {}, "factorCount": 0}

        # Factor 1: Distribution continuity
        continuity = 100.0 * len(positive_years) / len(values)

        # Factor 2: Latest full year compared with the average
        # of up to the previous 3 positive years
        latest_year = max(values)
        latest_value = values[latest_year]

        previous_values = [
            value for year, value in values.items()
            if year < latest_year and value > 0
        ][-3:]

        if not previous_values:
            return {"score": None, "grade": "N/A", "factors": {}, "factorCount": 0}

        previous_avg = sum(previous_values) / len(previous_values)
        ratio = latest_value / previous_avg if previous_avg > 0 else 0

        if ratio >= 0.95:
            stability = 100.0
        elif ratio >= 0.85:
            stability = 85.0
        elif ratio >= 0.70:
            stability = 70.0
        elif ratio >= 0.55:
            stability = 55.0
        elif ratio >= 0.40:
            stability = 40.0
        else:
            stability = 20.0

        score = continuity * 0.60 + stability * 0.40

        grade = (
            "A" if score >= 90 else
            "B" if score >= 80 else
            "C" if score >= 65 else
            "D" if score >= 50 else
            "F"
        )

        return {
            "score": round(score, 1),
            "grade": grade,
            "factors": {
                "distributionContinuity": round(continuity, 1),
                "distributionStability": round(stability, 1),
            },
            "factorCount": 2,
        }

    except Exception:
        return {"score": None, "grade": "N/A", "factors": {}, "factorCount": 0}

def _safety_score(info: dict, ann_div: float, streak: int, divs=None, is_etf=False) -> dict:
    """
    Heuristic dividend safety score 0-100 from up to 5 factors.
    Weights (missing factors get weight redistributed proportionally):
      payoutRatio:      30  — earnings payout ratio (lower = safer)
      fcfPayout:        25  — total dividends / free cash flow (lower = safer)
      debtEquity:       20  — debt/equity ratio (lower = safer)
      earningsCoverage: 15  — EPS / ann_div coverage (higher = safer)
      streak:           10  — consecutive years of dividend increases
    Grade: 90+ A, 80-89 B, 65-79 C, 50-64 D, <50 F
    NOTE: Heuristic estimate from payout/FCF/debt/coverage/streak.
          NOT Seeking Alpha sector-relative grade — use for relative
          comparison within your portfolio only.
    """
    # ETFs use a separate distribution-profile rating
    if is_etf:
        return _etf_distribution_score(divs)
    ALL_W = {"payoutRatio": 30, "fcfPayout": 25, "debtEquity": 20,
             "earningsCoverage": 15, "streak": 10}
    factors = {k: None for k in ALL_W}

    # Factor 1 — Payout ratio (weight 30)
    pr = info.get("payoutRatio")
    if pr is not None and isinstance(pr, (int, float)):
        if pr < 0.5:
            factors["payoutRatio"] = 100.0
        elif pr < 0.75:
            factors["payoutRatio"] = round(100.0 * (0.75 - pr) / 0.25, 1)
        else:
            factors["payoutRatio"] = max(0.0, round(100.0 * max(0.0, 1.0 - pr) / 0.25, 1))

    # Factor 2 — FCF payout (weight 25): (ann_div * shares_out) / freeCashflow
    fcf       = info.get("freeCashflow")
    shares_out = info.get("sharesOutstanding") or info.get("impliedSharesOutstanding")
    if (fcf and shares_out and ann_div and ann_div > 0
            and isinstance(fcf, (int, float)) and isinstance(shares_out, (int, float))
            and fcf > 0):
        try:
            ratio = (ann_div * float(shares_out)) / float(fcf)
            if ratio < 0.4:
                factors["fcfPayout"] = 100.0
            elif ratio < 0.8:
                factors["fcfPayout"] = round(100.0 * (0.8 - ratio) / 0.4, 1)
            else:
                factors["fcfPayout"] = max(0.0, round(100.0 * (1.2 - ratio) / 0.4, 1))
        except Exception:
            pass

    # Factor 3 — Debt/Equity (weight 20)
    # yfinance returns D/E as a ratio; some tickers return it ×100 (e.g. 150 = 1.50x)
    de = info.get("debtToEquity")
    if de is not None and isinstance(de, (int, float)):
        de_norm = de / 100.0 if de > 20 else de
        if de_norm < 0.5:
            factors["debtEquity"] = 100.0
        elif de_norm < 1.5:
            factors["debtEquity"] = round(100.0 - 50.0 * (de_norm - 0.5), 1)
        elif de_norm < 3.0:
            factors["debtEquity"] = round(50.0 * (3.0 - de_norm) / 1.5, 1)
        else:
            factors["debtEquity"] = 0.0

    # Factor 4 — Earnings coverage: EPS / ann_div (weight 15)
    eps = info.get("trailingEps")
    if eps is not None and ann_div and ann_div > 0 and isinstance(eps, (int, float)) and eps > 0:
        cov = eps / ann_div
        if cov >= 2.5:
            factors["earningsCoverage"] = 100.0
        elif cov >= 1.0:
            factors["earningsCoverage"] = round(100.0 * (cov - 1.0) / 1.5, 1)
        else:
            factors["earningsCoverage"] = 0.0

    # Factor 5 — Dividend streak (weight 10)
    if streak is not None and isinstance(streak, int):
        if streak >= 25:
            factors["streak"] = 100.0
        elif streak >= 10:
            factors["streak"] = round(50.0 + 50.0 * (streak - 10) / 15.0, 1)
        elif streak >= 5:
            factors["streak"] = round(25.0 + 25.0 * (streak - 5) / 5.0, 1)
        elif streak > 0:
            factors["streak"] = round(25.0 * streak / 5.0, 1)
        else:
            factors["streak"] = 0.0

    available  = {k: v for k, v in factors.items() if v is not None}
    factor_cnt = len(available)
    if not available:
        return {"score": None, "grade": "N/A", "factors": factors, "factorCount": 0}

    total_w = sum(ALL_W[k] for k in available)
    if total_w == 0:
        return {"score": None, "grade": "N/A", "factors": factors, "factorCount": 0}

    score = sum(available[k] * ALL_W[k] for k in available) / total_w
    grade = "A" if score >= 90 else ("B" if score >= 80 else ("C" if score >= 65 else ("D" if score >= 50 else "F")))
    return {"score": round(score, 1), "grade": grade, "factors": factors, "factorCount": factor_cnt}

# ── Financials file-cache helpers ─────────────────────────────────────────────

def _merge_periods(old_list, new_list):
    """Merge two [{period, value}] lists; new_list wins on conflict. Returns sorted asc."""
    combined = {item["period"]: item for item in (old_list or [])}
    for item in (new_list or []):
        combined[item["period"]] = item
    return sorted(combined.values(), key=lambda x: x["period"])


def _cache_path(ticker):
    return os.path.join(CACHE_DIR, f"{ticker}.json")


def _load_cache(ticker):
    path = _cache_path(ticker)
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _save_cache(ticker, data):
    path    = _cache_path(ticker)
    payload = dict(data)

    # Merge time-series lists with any existing cache so history accumulates
    existing = _load_cache(ticker)
    if existing:
        for period_key in ("annual", "quarterly"):
            src  = existing.get(period_key) or {}
            dest = payload.get(period_key)  or {}
            if not isinstance(src, dict) or not isinstance(dest, dict):
                continue
            for metric in ("revenue", "netIncome", "eps", "expenses", "margin", "growth",
                           "divGrowth", "divPerShare", "payoutHistory", "fcf"):
                old_v = src.get(metric)
                new_v = dest.get(metric)
                if old_v and new_v:
                    dest[metric] = _merge_periods(old_v, new_v)
                elif old_v and not new_v:
                    dest[metric] = old_v
            payload[period_key] = dest

    payload["last_updated"] = date.today().strftime("%Y-%m-%d")
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
    except Exception:
        pass


def _fetch_av_financials(ticker):
    """Fetch income statements from Alpha Vantage. Returns None on any failure."""

    url = (f"{AV_BASE}?function=INCOME_STATEMENT"
           f"&symbol={ticker}&apikey={AV_API_KEY}")
    print(f"[AlphaVantage] GET {url.replace(AV_API_KEY, '****')}")

    try:
        r = requests.get(url, timeout=20)
    except Exception as e:
        print(f"[AlphaVantage] Request exception: {e}")
        return None

    print(f"[AlphaVantage] Status: {r.status_code}")
    if r.status_code != 200:
        print(f"[AlphaVantage] Error body: {r.text[:300]}")
        return None

    try:
        data = r.json()
    except Exception:
        print(f"[AlphaVantage] JSON decode error")
        return None

    if "Information" in data:
        print(f"[AlphaVantage] Rate limit / info message: {data['Information'][:200]}")
        return None
    if "Error Message" in data:
        print(f"[AlphaVantage] Error: {data['Error Message'][:200]}")
        return None

    annual_reports  = data.get("annualReports")  or []
    qtr_reports     = data.get("quarterlyReports") or []

    if not annual_reports and not qtr_reports:
        print(f"[AlphaVantage] No reports found for {ticker}")
        return None

    def _safe_float(v):
        """Convert AV string value to float; return None for 'None' or non-numeric."""
        if v is None or str(v).strip().lower() == "none":
            return None
        try:
            return float(v)
        except (ValueError, TypeError):
            return None

    def _parse_reports(reports):
        revenue, net_income, eps_list, expenses, dividends_paid = [], [], [], [], []
        for rec in reports:
            period = str(rec.get("fiscalDateEnding", ""))[:10]
            if not period:
                continue

            rev = _safe_float(rec.get("totalRevenue"))
            ni  = _safe_float(rec.get("netIncome"))

            # EPS: prefer basicEPS, fall back to dilutedEPS
            ep = _safe_float(rec.get("basicEPS"))
            if ep is None:
                ep = _safe_float(rec.get("dilutedEPS"))
            # Calculated fallback: netIncome / commonStockSharesOutstanding
            if ep is None and ni is not None:
                shs = _safe_float(rec.get("commonStockSharesOutstanding"))
                if shs is not None and shs > 0:
                    ep = round(ni / shs, 4)

            # Expenses: first non-None of operatingExpenses, totalOperatingExpenses, costOfRevenue
            exp = None
            for k in ("operatingExpenses", "totalOperatingExpenses", "costOfRevenue"):
                exp = _safe_float(rec.get(k))
                if exp is not None:
                    break

            dp = _safe_float(rec.get("dividendsPaid"))

            if rev is not None:
                revenue.append({"period": period, "value": round(rev, 2)})
            if ni is not None:
                net_income.append({"period": period, "value": round(ni, 2)})
            if ep is not None:
                eps_list.append({"period": period, "value": round(ep, 4)})
            if exp is not None:
                expenses.append({"period": period, "value": round(exp, 2)})
            if dp is not None:
                dividends_paid.append({"period": period, "value": round(abs(dp), 2)})

        return {
            "revenue":       revenue        or None,
            "netIncome":     net_income     or None,
            "eps":           eps_list       or None,
            "expenses":      expenses       or None,
            "dividendsPaid": dividends_paid or None,
        }

    print(f"[AlphaVantage] Success for {ticker}: "
          f"{len(annual_reports)} annual, {len(qtr_reports)} quarterly reports")

    annual_parsed    = _parse_reports(annual_reports)
    quarterly_parsed = _parse_reports(qtr_reports)

    # ── Second EPS fallback: AV EARNINGS endpoint ──────────────────────────────
    # Fills years where INCOME_STATEMENT returns null basicEPS/dilutedEPS/shares.
    # Only called when annual EPS is still sparse after the first parse.
    ann_eps_have = len(annual_parsed.get("eps") or [])
    if ann_eps_have < len(annual_reports) // 2:
        try:
            time.sleep(13)  # stay within 5 req/min free tier limit
            earn_url = (f"{AV_BASE}?function=EARNINGS"
                        f"&symbol={ticker}&apikey={AV_API_KEY}")
            print(f"[AlphaVantage] GET {earn_url.replace(AV_API_KEY, '****')} (earnings EPS fallback)")
            re = requests.get(earn_url, timeout=20)
            print(f"[AlphaVantage] EARNINGS Status: {re.status_code}")
            if re.status_code == 200:
                earn_data = re.json()
                if "Information" in earn_data:
                    print(f"[AlphaVantage] EARNINGS rate limit: {earn_data['Information'][:120]}")
                elif "Error Message" in earn_data:
                    print(f"[AlphaVantage] EARNINGS error: {earn_data['Error Message'][:120]}")
                if "Information" not in earn_data and "Error Message" not in earn_data:
                    # Annual EPS fill
                    ann_eps_map = {}
                    for rec in (earn_data.get("annualEarnings") or []):
                        p  = str(rec.get("fiscalDateEnding", ""))[:10]
                        ep = _safe_float(rec.get("reportedEPS"))
                        if p and ep is not None:
                            ann_eps_map[p] = ep

                    if ann_eps_map:
                        have     = {e["period"] for e in (annual_parsed.get("eps") or [])}
                        ni_have  = {e["period"] for e in (annual_parsed.get("netIncome") or [])}
                        fill = [{"period": p, "value": round(v, 4)}
                                for p, v in ann_eps_map.items()
                                if p not in have and p in ni_have]
                        if fill:
                            annual_parsed["eps"] = _merge_periods(
                                annual_parsed.get("eps") or [], fill)
                            print(f"[AlphaVantage] EPS annual fill: +{len(fill)} periods from EARNINGS")

                    # Quarterly EPS fill
                    qtr_eps_map = {}
                    for rec in (earn_data.get("quarterlyEarnings") or []):
                        p  = str(rec.get("fiscalDateEnding", ""))[:10]
                        ep = _safe_float(rec.get("reportedEPS"))
                        if p and ep is not None:
                            qtr_eps_map[p] = ep

                    if qtr_eps_map:
                        have    = {e["period"] for e in (quarterly_parsed.get("eps") or [])}
                        ni_have = {e["period"] for e in (quarterly_parsed.get("netIncome") or [])}
                        fill = [{"period": p, "value": round(v, 4)}
                                for p, v in qtr_eps_map.items()
                                if p not in have and p in ni_have]
                        if fill:
                            quarterly_parsed["eps"] = _merge_periods(
                                quarterly_parsed.get("eps") or [], fill)
                            print(f"[AlphaVantage] EPS quarterly fill: +{len(fill)} periods from EARNINGS")
        except Exception as e:
            print(f"[AlphaVantage] EARNINGS fetch failed: {e}")

    return {
        "annual":    annual_parsed,
        "quarterly": quarterly_parsed,
    }


def _fetch_av_cashflow(ticker):
    """Fetch cash flow statements from Alpha Vantage. Returns None on any failure."""

    url = (f"{AV_BASE}?function=CASH_FLOW"
           f"&symbol={ticker}&apikey={AV_API_KEY}")
    print(f"[AlphaVantage] GET {url.replace(AV_API_KEY, '****')}")

    try:
        r = requests.get(url, timeout=20)
    except Exception as e:
        print(f"[AlphaVantage] Request exception: {e}")
        return None

    print(f"[AlphaVantage] Status: {r.status_code}")
    if r.status_code != 200:
        print(f"[AlphaVantage] Error body: {r.text[:300]}")
        return None

    try:
        data = r.json()
    except Exception:
        print(f"[AlphaVantage] JSON decode error")
        return None

    if "Information" in data:
        print(f"[AlphaVantage] Rate limit / info message: {data['Information'][:200]}")
        return None
    if "Error Message" in data:
        print(f"[AlphaVantage] Error: {data['Error Message'][:200]}")
        return None

    annual_reports = data.get("annualReports")  or []
    qtr_reports    = data.get("quarterlyReports") or []

    if not annual_reports and not qtr_reports:
        print(f"[AlphaVantage] No cash flow reports found for {ticker}")
        return None

    def _safe_float(v):
        if v is None or str(v).strip().lower() == "none":
            return None
        try:
            return float(v)
        except (ValueError, TypeError):
            return None

    def _parse_cf_reports(reports):
        fcf_list            = []
        dividends_paid_list = []
        for rec in reports:
            period = str(rec.get("fiscalDateEnding", ""))[:10]
            if not period:
                continue
            op_cf    = _safe_float(rec.get("operatingCashflow"))
            capex    = _safe_float(rec.get("capitalExpenditures"))
            div_paid = _safe_float(rec.get("dividendPayout"))
            if div_paid is None:
                div_paid = _safe_float(rec.get("dividendPayoutCommonStock"))

            if op_cf is not None and capex is not None:
                fcf = op_cf - abs(capex)
            elif op_cf is not None:
                fcf = op_cf
            else:
                fcf = None

            if fcf is not None:
                fcf_list.append({"period": period, "value": round(fcf, 2)})
            if div_paid is not None:
                dividends_paid_list.append({"period": period, "value": round(abs(div_paid), 2)})

        return {
            "fcf":           fcf_list            or None,
            "dividendsPaid": dividends_paid_list  or None,
        }

    print(f"[AlphaVantage] CASH_FLOW success for {ticker}: "
          f"{len(annual_reports)} annual, {len(qtr_reports)} quarterly reports")

    return {
        "annual":    _parse_cf_reports(annual_reports),
        "quarterly": _parse_cf_reports(qtr_reports),
    }


def _compute_margin(revenue_list, net_income_list):
    """Return [{period, value}] where value = (netIncome/revenue)*100 (percent)."""
    if not revenue_list or not net_income_list:
        return None
    rev_map = {r["period"]: r["value"] for r in revenue_list}
    result = []
    for ni in net_income_list:
        rev = rev_map.get(ni["period"])
        if rev and rev != 0:
            result.append({"period": ni["period"], "value": round(ni["value"] / rev * 100, 2)})
    return result or None


def _compute_growth(revenue_list):
    """Return [{period, value}] where value = YoY revenue growth % (percent)."""
    if not revenue_list or len(revenue_list) < 2:
        return None
    sorted_rev = sorted(revenue_list, key=lambda x: x["period"])
    result = []
    for i in range(1, len(sorted_rev)):
        prev = sorted_rev[i - 1]["value"]
        if prev == 0:
            continue
        growth = (sorted_rev[i]["value"] - prev) / abs(prev) * 100
        result.append({"period": sorted_rev[i]["period"], "value": round(growth, 2)})
    return result or None


def _compute_div_growth(divs):
    """Return [{period, value}] YoY dividend growth % from annual dividend sums."""
    try:
        if divs is None or divs.empty:
            return None
        ann = divs.resample("YE").sum()
        ann = ann[ann.index.year < datetime.now().year]
        ann = ann[ann > 0]
        if len(ann) < 2:
            return None
        vals = list(ann.values)
        tss  = list(ann.index)
        result = []
        for i in range(1, len(vals)):
            prev = vals[i - 1]
            if prev == 0:
                continue
            growth = (vals[i] - prev) / prev * 100
            result.append({"period": tss[i].strftime("%Y-%m-%d"), "value": round(growth, 2)})
        return sorted(result, key=lambda x: x["period"]) or None
    except Exception:
        return None


def _compute_div_pershare(divs):
    """Return [{period, value}] annual dividend per share from annual dividend sums."""
    try:
        if divs is None or divs.empty:
            return None
        ann = divs.resample("YE").sum()
        ann = ann[ann.index.year < datetime.now().year]
        ann = ann[ann > 0]
        if len(ann) == 0:
            return None
        result = [{"period": ts.strftime("%Y-%m-%d"), "value": round(float(v), 4)}
                  for ts, v in ann.items()]
        return sorted(result, key=lambda x: x["period"]) or None
    except Exception:
        return None


def _compute_payout_history(cf_annual, annual_ni):
    """Return [{period, value}] payout ratio % = dividendsPaid / netIncome * 100."""
    try:
        ni_map = {item["period"]: item["value"] for item in (annual_ni or [])}
        result = []
        for item in (cf_annual or {}).get("dividendsPaid") or []:
            ni = ni_map.get(item["period"])
            if ni and ni > 0:
                payout = item["value"] / ni * 100
                result.append({"period": item["period"], "value": round(payout, 2)})
        return sorted(result, key=lambda x: x["period"]) or None
    except Exception:
        return None


# ── Single holding fetch ───────────────────────────────────────────────────────

def _fetch_one(h: dict) -> dict:
    sym, shs, ac = h["ticker"], h["shares"], h["avgCost"]


    try:
        t    = yf.Ticker(sym)
        info = t.info or {}
        divs = t.dividends
    except Exception:
        info = {}
        divs = None

    quote_type = (info.get("quoteType") or "").upper()
    is_etf     = quote_type in ("ETF", "MUTUALFUND")
    price = _price(info)

    target_currency = get_portfolio_currency()
    native_currency = _s(info, "currency") or "USD"

    # Dynamic frequency detection. Keep dividend analytics in the security's
    # native currency, then convert portfolio figures to the selected currency.
    freq, freq_est = _detect_div_frequency(divs)
    if divs is not None and not divs.empty:
        last_pay_amt  = round(float(divs.iloc[-1]), 6)
        last_pay_date = divs.index[-1].date().isoformat()
        ann_div_source = round(last_pay_amt * freq, 6)
        ann_div_native = ann_div_source / 100.0 if native_currency == "GBp" else ann_div_source
        ann_div = convert_currency(ann_div_source, native_currency, target_currency)
        if ann_div is None:
            print(
                f"[DIV DEBUG] Ticker={sym} | "
                f"Währung={native_currency} | "
                f"Name={_s(info, 'shortName')} | "
                f"Dividende={last_pay_amt} | "
                f"Frequenz={freq}"
            )
    else:
        last_pay_amt  = None
        last_pay_date = None
        ann_div_native = 0.0
        ann_div = 0.0

    history_native = _quarterly_history(divs, 12)
    history = []
    for item in history_native:
        converted_amount = convert_currency(item.get("amount"), native_currency, target_currency)
        if converted_amount is not None:
            history.append({**item, "amount": round(converted_amount, 6)})
    last_pay_amt_target = (
        convert_currency(last_pay_amt, native_currency, target_currency)
        if last_pay_amt is not None else None
    )
    streak  = _streak(divs)
    safety  = _safety_score(info, ann_div_native, streak, divs, is_etf)

    # Market value and persisted average cost are converted on demand.
    mv = round(shs * price, 4) if price is not None else None
    mv_target = convert_currency(mv, native_currency, target_currency)
    avg_cost_target = convert_currency(ac, "EUR", target_currency)
    cb = round(shs * avg_cost_target, 4) if avg_cost_target is not None else None
    gl = round(mv_target - cb, 4) if mv_target is not None and cb is not None else None
    glp = round(gl / cb, 6) if (gl is not None and cb) else None

    # Beta: try beta first, fall back to beta3Year (often available for ETFs)
    beta = info.get("beta")
    if beta is None:
        beta = info.get("beta3Year")

    # 5Y avg yield: stocks have fiveYearAvgDividendYield; ETFs do not —
    # fall back to dividendYield which yfinance returns in percent form for ETFs
    # (same format as fiveYearAvgDividendYield for stocks, e.g. 1.82 or 3.29)
    five_yr_yield = info.get("fiveYearAvgDividendYield")
    if five_yr_yield is None and is_etf:
        five_yr_yield = info.get("dividendYield")   # already in percent form for ETFs

    # ETF-specific: null out fields that don't apply to funds
    payout_ratio = None if is_etf else _s(info, "payoutRatio")
    debt_equity  = None if is_etf else _s(info, "debtToEquity")

    # ETF-Sektoraufteilung abrufen – darf Portfolio nicht blockieren
    if is_etf:
        try:
            sector = t.funds_data.sector_weightings
        except Exception as e:
            print(f"[YF DEBUG] {sym}: Keine ETF-Sektoraufteilung verfügbar: {repr(e)}", flush=True)
            sector = _s(info, "sector")
    else:
        sector = _s(info, "sector")

    return {
        "ticker":                 sym,
        "isin":                   h.get("isin", ""),
        "bank":                  h.get("bank", ""),
        "taxCategory":            h.get("taxCategory", "none"),
        "name":                   _s(info, "shortName"),
        "sector":                 sector,
        "industry":               _s(info, "industry"),
        "shares":                 shs,
        "avgCost":                avg_cost_target,
        "avgCostCurrency":        target_currency,
        "currentPrice":           convert_currency(price, native_currency, target_currency),
        "currency":               native_currency,
        "portfolioCurrency":      target_currency,
        "marketValue":            mv_target,
        "costBasis":              cb,
        "gainLoss":               gl,
        "gainLossPct":            glp,
        "dividendYield":          _s(info, "dividendYield"),
        "annualDividendPerShare": ann_div,
        "annualIncome":           round(shs * ann_div, 4) if ann_div is not None else None,
        "annualIncomeEUR":        round(shs * convert_currency(ann_div_source, native_currency, "EUR"), 4) if divs is not None and not divs.empty and convert_currency(ann_div_source, native_currency, "EUR") is not None else 0.0,
        # Both values are in the selected portfolio currency.
        "yieldOnCost":            round(ann_div / avg_cost_target, 6) if (ann_div and avg_cost_target) else None,
        "payoutRatio":            payout_ratio,
        "trailingEps":            _s(info, "trailingEps"),
        "dividendRate":           _s(info, "dividendRate"),
        "consecutiveIncreases":   streak,
        "dividendHistory":        history,
        # Feature A — new risk/quality fields
        "beta":                   beta,
        "debtToEquity":           debt_equity,
        "fiveYearAvgYield":       five_yr_yield,
        "freeCashflow":           _s(info, "freeCashflow"),
        "operatingCashflow":      _s(info, "operatingCashflow"),
        "totalDebt":              _s(info, "totalDebt"),
        "ebitda":                 _s(info, "ebitda"),
        "divCagr5y":              _div_cagr(divs, 5),
        # Feature C — heuristic safety score
        "safetyScore":            safety["score"],
        "safetyGrade":            safety["grade"],
        "safetyFactors":          safety["factorCount"],
        # BUG 2/3: frequency detection for dynamic annualization and calendar projection
        "divFrequency":           freq,
        "divFrequencyEstimated":  freq_est,
        "lastPaymentDate":        last_pay_date,
        "lastPaymentAmount":      last_pay_amt_target,
        "dividendCurrency":       target_currency,
    }

# ── Shared portfolio build (with 15-min cache) ─────────────────────────────────

def _portfolio() -> dict:
    target_currency = get_portfolio_currency()
    cache_key = f"portfolio_{target_currency}"
    cached = _cget(cache_key)
    if cached:
        return cached

    holdings = [_fetch_one(h) for h in load_holdings()]

    tmv = sum(h["marketValue"]  for h in holdings if h["marketValue"]  is not None)
    tcb = sum(h["costBasis"]    for h in holdings if h["costBasis"]    is not None)
    tgl = sum(h["gainLoss"]     for h in holdings if h["gainLoss"]     is not None)
    tai = sum(h["annualIncome"] for h in holdings if h["annualIncome"] is not None)

    # Feature B — weighted portfolio beta
    beta_mv  = [(h["beta"], h["marketValue"]) for h in holdings if h["beta"] is not None and h["marketValue"] is not None]
    port_beta = round(sum(b * mv for b, mv in beta_mv) / sum(mv for _, mv in beta_mv), 4) if beta_mv else None
    beta_cov  = f"{len(beta_mv)}/{len(holdings)}"

    # Goal values are entered and stored directly in the currently selected
    # portfolio currency. Changing the currency does not convert the target.
    goal_data = load_goal()
    _goal = goal_data["goal"]
    data = {
        "metadata": {
            "lastUpdated":      datetime.now(timezone.utc).isoformat(),
            "currency":        target_currency,
            "totalMarketValue": round(tmv, 2),
            "totalCostBasis":   round(tcb, 2),
            "totalGainLoss":    round(tgl, 2),
            "totalGainLossPct": round(tgl / tcb, 6) if tcb else None,
            "totalAnnualIncome":round(tai, 2),
            "portfolioYield":   round(tai / tmv, 6) if tmv else None,
            "portfolioYoC":     round(tai / tcb, 6) if tcb else None,
            "goalAnnualIncome": _goal,
            "goalProgress":     round(tai / _goal, 6) if _goal else 0,
            "portfolioBeta":    port_beta,
            "betaCoverage":     beta_cov,
        },
        "holdings": holdings,
    }
    _cset(cache_key, data)
    return data

# ── Routes ─────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("index.html")

@app.route('/favicon.ico')
def favicon():
    return send_from_directory(os.path.join(app.root_path, 'static'),
                               'favicon.ico', mimetype='image/vnd.microsoft.icon')

@app.route('/manifest.json')
def serve_manifest():
    return send_file('manifest.json', mimetype='application/manifest+json')

@app.route('/sw.js')
def serve_sw():
    return send_file('sw.js', mimetype='application/javascript')

@app.route("/api/logo/<identifier>")
def api_stock_logo(identifier):
    """Serve cached stock logos; fetch by symbol and retry with ISIN on 404."""
    value = str(identifier or "").strip().upper()
    isin = str(request.args.get("isin", "") or "").strip().upper()

    if not value:
        return send_file(os.path.join(app.root_path, "static", "images", "logo-fallback.png"), mimetype="image/png")

    # Cache by the requested symbol so all views of the same holding reuse one file.
    cache_key = hashlib.sha256(f"{value}|{isin}".encode("utf-8")).hexdigest()
    # Include the ISIN in the disk-cache key. Adding/changing an ISIN must
    # trigger a fresh lookup instead of reusing an older symbol-only result.
    logo_path = os.path.join(DATA_DIR, "logos", f"{cache_key}.img")
    os.makedirs(os.path.dirname(logo_path), exist_ok=True)

    if os.path.isfile(logo_path):
        return send_file(logo_path, mimetype=_logo_mime_type(logo_path), conditional=True)

    # Avoid repeatedly calling the provider for identifiers that recently failed.
    now = time.time()
    failed_at = _logo_negative_cache.get(cache_key)
    if failed_at and now - failed_at < 900:
        return send_file(os.path.join(app.root_path, "static", "images", "logo-fallback.png"), mimetype="image/png")

    identifiers = [("symbol", value)]
    if isin and re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", isin):
        identifiers.append(("isin", isin))

    only_not_found = True
    for id_type, id_value in identifiers:
        url = f"https://api.elbstream.com/logos/{id_type}/{requests.utils.quote(id_value, safe='')}?size=256"
        try:
            response = requests.get(
                url,
                timeout=12,
                headers={
                    "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130 Safari/537.36",
                },
            )
        except requests.RequestException as exc:
            # Some logo providers reject server-side requests although the old
            # browser-side URL still works. Redirect the image request to that
            # original URL rather than replacing a previously working logo.
            only_not_found = False
            print(f"[LOGO] Abruf fehlgeschlagen für {id_type} {id_value}: {exc}", flush=True)
            return redirect(url, code=302)

        # Only a 404 means this identifier is not available; try the ISIN next.
        if response.status_code == 404:
            continue
        if response.status_code != 200:
            only_not_found = False
            print(f"[LOGO] HTTP {response.status_code} für {id_type} {id_value}; nutze Browser-Fallback", flush=True)
            return redirect(url, code=302)

        content_type = (response.headers.get("Content-Type") or "").split(";")[0].lower()
        if not content_type.startswith("image/") or not response.content:
            only_not_found = False
            print(f"[LOGO] Ungültige Bildantwort für {id_type} {id_value}", flush=True)
            break

        tmp_fd, tmp_path = tempfile.mkstemp(dir=os.path.dirname(logo_path), suffix=".tmp")
        try:
            with os.fdopen(tmp_fd, "wb") as logo_file:
                logo_file.write(response.content)
            os.replace(tmp_path, logo_path)
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

        return send_file(logo_path, mimetype=content_type, conditional=True)

    if only_not_found:
        _logo_negative_cache[cache_key] = now
    return send_file(os.path.join(app.root_path, "static", "images", "logo-fallback.png"), mimetype="image/png")


def _logo_mime_type(path):
    """Use a safe image MIME type for cached logo files."""
    # Provider logos are normally PNG/JPEG/WebP; sniff the stored file header.
    try:
        with open(path, "rb") as f:
            header = f.read(512)
        if header.startswith(b"\x89PNG\r\n\x1a\n"):
            return "image/png"
        if header.startswith(b"\xff\xd8\xff"):
            return "image/jpeg"
        if header[:4] == b"RIFF" and header[8:12] == b"WEBP":
            return "image/webp"
        if header.lstrip().startswith(b"<svg") or b"<svg" in header:
            return "image/svg+xml"
    except OSError:
        pass
    return "application/octet-stream"




# ── Application version / GitHub release check ────────────────────────────────
_VERSION_CACHE = {"checked_at": 0, "data": None}
_VERSION_CACHE_TTL = 1800
_GITHUB_REPO = "Neisi/Portfolio-Tracker"


def _version_key(value):
    """Convert a release tag such as v1.2.3 into a comparable numeric tuple."""
    numbers = re.findall(r"\d+", str(value or ""))
    return tuple(int(part) for part in numbers) if numbers else ()


@app.route("/api/version")
def api_version():
    """Return the installed version and, when available, the latest GitHub release."""
    current_version = os.getenv("APP_VERSION", "dev")
    current_commit = os.getenv("GIT_COMMIT", "unknown")
    force_refresh = request.args.get("refresh") == "1"
    now = time.time()

    if not force_refresh and _VERSION_CACHE["data"] and now - _VERSION_CACHE["checked_at"] < _VERSION_CACHE_TTL:
        result = dict(_VERSION_CACHE["data"])
        result.update({"currentVersion": current_version, "currentCommit": current_commit})
        return jsonify(result)

    result = {
        "currentVersion": current_version,
        "currentCommit": current_commit,
        "latestVersion": None,
        "updateAvailable": False,
        "releaseUrl": None,
        "lastChecked": datetime.now(timezone.utc).isoformat(),
        "checkError": None,
    }

    try:
        response = requests.get(
            f"https://api.github.com/repos/{_GITHUB_REPO}/releases/latest",
            headers={"Accept": "application/vnd.github+json"},
            timeout=8,
        )
        if response.status_code == 404:
            result["checkError"] = "unavailable"
        else:
            response.raise_for_status()
            release = response.json()
            latest_version = str(release.get("tag_name") or "").strip()
            result["latestVersion"] = latest_version or None
            result["releaseUrl"] = release.get("html_url")
            current_key = _version_key(current_version)
            latest_key = _version_key(latest_version)
            result["updateAvailable"] = bool(
                current_key and latest_key and latest_key > current_key
            )
    except requests.RequestException as exc:
        app.logger.warning("GitHub release check failed: %s", exc)
        result["checkError"] = "unavailable"
    except (ValueError, TypeError) as exc:
        app.logger.warning("Invalid GitHub release response: %s", exc)
        result["checkError"] = "unavailable"

    _VERSION_CACHE.update({"checked_at": now, "data": dict(result)})
    return jsonify(result)


@app.route("/api/languages")
def api_languages():
    """Return language codes backed by valid translation JSON files."""
    languages = get_available_languages()
    if DEFAULT_LANGUAGE not in languages:
        languages.insert(0, DEFAULT_LANGUAGE)
    return jsonify({"languages": languages, "default": DEFAULT_LANGUAGE})


@app.route("/api/settings", methods=["GET", "POST"])
def api_settings():
    if request.method == "GET":
        return jsonify(load_app_settings())

    body = request.get_json(silent=True) or {}
    settings = load_app_settings()

    # Update only the preferences supplied by the client. This keeps language
    # and currency independent when either setting is changed.
    if "currencyPreference" in body:
        preference = str(body.get("currencyPreference", "auto")).strip().lower()
        currency = (
            str(body.get("detectedCurrency", "EUR")).strip().upper()
            if preference == "auto"
            else preference.upper()
        )
        if preference != "auto" and preference.upper() not in SUPPORTED_CURRENCIES:
            return jsonify({"errorCode": "unsupported_currency"}), 400
        if currency not in SUPPORTED_CURRENCIES:
            return jsonify({"errorCode": "unsupported_detected_currency"}), 400
        settings["currencyPreference"] = "auto" if preference == "auto" else preference.upper()
        settings["currency"] = currency

    if "languagePreference" in body:
        preference = str(body.get("languagePreference", "auto")).strip().lower()
        language = (
            str(body.get("detectedLanguage", "de")).strip().lower()
            if preference == "auto"
            else preference
        )
        available_languages = get_available_languages()
        if DEFAULT_LANGUAGE not in available_languages:
            available_languages.insert(0, DEFAULT_LANGUAGE)
        if preference != "auto" and preference not in available_languages:
            return jsonify({"errorCode": "unsupported_language_preference"}), 400
        if language not in available_languages:
            return jsonify({"errorCode": "unsupported_detected_language"}), 400
        settings["languagePreference"] = preference
        settings["language"] = language

    try:
        save_app_settings(settings)
    except OSError:
        return jsonify({"errorCode": "settings_save_failed"}), 500

    if "currencyPreference" in body:
        _clear_portfolio_cache()
    return jsonify(settings)


def _resolve_benchmark_name(ticker: str) -> str:
    """Resolve a Yahoo Finance ticker to a human-readable instrument name."""
    try:
        info = yf.Ticker(ticker).info or {}
        for field in ("longName", "shortName", "displayName", "name"):
            value = str(info.get(field) or "").strip()
            if value and value.upper() != ticker.upper():
                return value[:80]
    except Exception as exc:
        print(f"[BENCHMARK] Name lookup failed for {ticker}: {exc}", flush=True)
    return ticker


@app.route("/api/benchmarks", methods=["GET", "POST"])
def api_benchmarks():
    """List configured benchmarks or add a new ticker."""
    if request.method == "GET":
        benchmarks = load_benchmarks()
        changed = False
        for item in benchmarks:
            ticker = str(item.get("ticker") or "").strip().upper()
            current_name = str(item.get("name") or "").strip()
            if ticker and (not current_name or current_name.upper() == ticker):
                resolved_name = _resolve_benchmark_name(ticker)
                if resolved_name != current_name:
                    item["name"] = resolved_name
                    changed = True
        if changed:
            try:
                save_benchmarks(benchmarks)
            except OSError:
                pass
        return jsonify({"benchmarks": benchmarks})

    body = request.get_json(silent=True) or {}
    ticker = str(body.get("ticker") or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9.^=_-]{1,30}", ticker):
        return jsonify({"errorCode": "benchmark_ticker_invalid"}), 400

    benchmarks = load_benchmarks()
    if any(item.get("ticker", "").upper() == ticker for item in benchmarks):
        return jsonify({"errorCode": "benchmark_ticker_exists"}), 409

    supplied_name = str(body.get("name") or "").strip()
    name = supplied_name[:80] if supplied_name else _resolve_benchmark_name(ticker)
    benchmarks.append({"ticker": ticker, "name": name, "active": True})
    try:
        save_benchmarks(benchmarks)
    except OSError:
        return jsonify({"errorCode": "benchmarks_save_failed"}), 500
    _cache.pop(f"benchmark_history_{ticker}", None)
    for key in list(_cache):
        if key.startswith("perf_comparison_"):
            _cache.pop(key, None)
    return jsonify({"benchmark": benchmarks[-1], "benchmarks": benchmarks}), 201


@app.route("/api/benchmarks/<path:ticker>", methods=["PUT", "DELETE"])
def api_benchmark_item(ticker):
    """Update or remove a configured benchmark."""
    ticker = str(ticker or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9.^=_-]{1,30}", ticker):
        return jsonify({"errorCode": "benchmark_ticker_invalid"}), 400

    benchmarks = load_benchmarks()
    index = next((i for i, item in enumerate(benchmarks)
                  if item.get("ticker", "").upper() == ticker), None)
    if index is None:
        return jsonify({"errorCode": "benchmark_not_found"}), 404

    if request.method == "DELETE":
        removed = benchmarks.pop(index)
    else:
        body = request.get_json(silent=True) or {}
        if "name" in body:
            name = str(body.get("name") or "").strip()
            if not name:
                return jsonify({"errorCode": "benchmark_name_invalid"}), 400
            benchmarks[index]["name"] = name[:80]
        if "active" in body:
            if not isinstance(body["active"], bool):
                return jsonify({"errorCode": "benchmark_active_invalid"}), 400
            benchmarks[index]["active"] = body["active"]
        removed = None

    try:
        save_benchmarks(benchmarks)
    except OSError:
        return jsonify({"errorCode": "benchmarks_save_failed"}), 500

    _cache.pop(f"benchmark_history_{ticker}", None)
    for key in list(_cache):
        if key.startswith("perf_comparison_"):
            _cache.pop(key, None)
    if request.method == "DELETE":
        return jsonify({"deleted": ticker, "benchmarks": benchmarks})
    return jsonify({"benchmark": benchmarks[index], "benchmarks": benchmarks})


@app.route("/api/portfolio")
def api_portfolio():
    return jsonify(_portfolio())



# ── Watchlist persistence and API ───────────────────────────────────────────────

def load_watchlist() -> list:
    """Read watchlist entries; an absent file represents an empty watchlist."""
    try:
        with open(WATCHLIST_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except FileNotFoundError:
        return []
    except (OSError, json.JSONDecodeError) as e:
        app.logger.error("Fehler beim Laden von watchlist.json: %r", e)
        return []


def save_watchlist(items: list) -> None:
    """Atomically persist watchlist entries."""
    tmp_fd, tmp_path = tempfile.mkstemp(dir=DATA_DIR, suffix=".tmp")
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
            json.dump(items, f, indent=2, ensure_ascii=False)
        os.replace(tmp_path, WATCHLIST_FILE)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _watchlist_quote(ticker: str) -> dict:
    """Fetch a current quote and company metadata for one watchlist symbol."""
    t = yf.Ticker(ticker)
    info = t.info or {}
    price = _price(info)
    currency_raw = str(info.get("currency") or "USD")
    currency = "GBP" if currency_raw == "GBp" else currency_raw.upper()
    if price is None:
        try:
            hist = t.history(period="5d")
            if hist is not None and not hist.empty:
                price = float(hist["Close"].dropna().iloc[-1])
        except Exception:
            price = None
    if price is not None and currency_raw == "GBp":
        price = float(price) / 100
    return {
        "price": float(price) if price is not None else None,
        "currency": currency,
        "name": info.get("shortName") or info.get("longName") or ticker,
        "exchange": info.get("exchange") or info.get("fullExchangeName"),
        "quoteType": info.get("quoteType"),
    }


@app.route("/api/watchlist", methods=["GET"])
def api_watchlist_list():
    """Return saved watchlist entries enriched with current market quotes."""
    items = load_watchlist()
    result = []
    for item in items:
        entry = dict(item)
        try:
            quote = _watchlist_quote(entry["ticker"])
            entry.update({
                "currentPrice": quote["price"],
                "currency": quote["currency"],
                "name": quote["name"] or entry.get("name") or entry["ticker"],
                "exchange": quote["exchange"],
            })
            if quote["price"] is not None and entry.get("initialPrice"):
                entry["change"] = quote["price"] - float(entry["initialPrice"])
                entry["changePct"] = quote["price"] / float(entry["initialPrice"]) - 1
            else:
                entry["change"] = None
                entry["changePct"] = None
            if entry.get("targetPrice") and quote["price"] is not None:
                entry["targetReached"] = (
                    quote["price"] <= float(entry["targetPrice"])
                    if entry.get("targetDirection", "below") == "below"
                    else quote["price"] >= float(entry["targetPrice"])
                )
            else:
                entry["targetReached"] = False
        except Exception as e:
            app.logger.warning("Watchlist quote failed for %s: %r", entry.get("ticker"), e)
            entry.update({"currentPrice": None, "change": None, "changePct": None,
                          "currency": entry.get("currency", "USD"), "targetReached": False})
        result.append(entry)
    return jsonify(result)


@app.route("/api/watchlist", methods=["POST"])
def api_watchlist_add():
    """Add a symbol and capture its current price as the performance baseline."""
    body = request.get_json(silent=True) or {}
    ticker = str(body.get("ticker", "")).strip().upper()
    if not ticker or not re.fullmatch(r"[A-Z0-9.^=_-]{1,24}", ticker):
        return jsonify({"errorCode": "ticker_required"}), 400

    items = load_watchlist()
    if any(str(x.get("ticker", "")).upper() == ticker for x in items):
        return jsonify({"errorCode": "watchlist_duplicate", "ticker": ticker}), 409

    try:
        quote = _watchlist_quote(ticker)
        if quote["price"] is None or quote["price"] <= 0:
            return jsonify({"errorCode": "quote_unavailable", "ticker": ticker}), 400
    except Exception as e:
        app.logger.warning("Watchlist add quote failed for %s: %r", ticker, e)
        return jsonify({"errorCode": "quote_unavailable", "ticker": ticker}), 400

    target_raw = body.get("targetPrice")
    try:
        target_price = float(target_raw) if target_raw not in (None, "") else None
        if target_price is not None and target_price <= 0:
            raise ValueError()
    except (TypeError, ValueError):
        return jsonify({"errorCode": "target_price_invalid"}), 400

    entry = {
        "ticker": ticker,
        "name": quote["name"],
        "currency": quote["currency"],
        "initialPrice": quote["price"],
        "addedAt": datetime.now(timezone.utc).isoformat(),
        "targetPrice": target_price,
        "targetDirection": "below" if body.get("targetDirection", "below") == "below" else "above",
        "note": str(body.get("note", "")).strip()[:500],
    }
    items.append(entry)
    save_watchlist(items)
    return jsonify(entry), 201


@app.route("/api/watchlist/<ticker>", methods=["PUT"])
def api_watchlist_update(ticker):
    ticker = ticker.upper().strip()
    body = request.get_json(silent=True) or {}
    items = load_watchlist()
    item = next((x for x in items if str(x.get("ticker", "")).upper() == ticker), None)
    if item is None:
        return jsonify({"errorCode": "ticker_not_found", "ticker": ticker}), 404

    if "note" in body:
        item["note"] = str(body.get("note", "")).strip()[:500]
    if "targetPrice" in body:
        raw = body.get("targetPrice")
        try:
            value = float(raw) if raw not in (None, "") else None
            if value is not None and value <= 0:
                raise ValueError()
            item["targetPrice"] = value
        except (TypeError, ValueError):
            return jsonify({"errorCode": "target_price_invalid"}), 400
    if "targetDirection" in body:
        item["targetDirection"] = "below" if body["targetDirection"] == "below" else "above"

    save_watchlist(items)
    return jsonify(item)


@app.route("/api/watchlist/<ticker>", methods=["DELETE"])
def api_watchlist_delete(ticker):
    ticker = ticker.upper().strip()
    items = load_watchlist()
    updated = [x for x in items if str(x.get("ticker", "")).upper() != ticker]
    if len(updated) == len(items):
        return jsonify({"errorCode": "ticker_not_found", "ticker": ticker}), 404
    save_watchlist(updated)
    return jsonify({"deleted": ticker})


# ── Holdings CRUD ──────────────────────────────────────────────────────────────

@app.route("/api/holdings", methods=["GET"])
def api_holdings_list():
    """Return the raw holdings list (no yfinance, instant)."""
    return jsonify(load_holdings())


@app.route("/api/holdings", methods=["POST"])
def api_holdings_add():
    """Add a new holding."""
    try:
        body = request.get_json(force=True) or {}
    except Exception:
        return jsonify({"errorCode": "invalid_payload"}), 400

    ticker = str(body.get("ticker", "")).strip().upper()
    if not ticker:
        return jsonify({"errorCode": "ticker_required"}), 400
    bank = str(body.get("bank", "")).strip()
    if not bank_exists(bank):
        return jsonify({"errorCode": "bank_invalid"}), 400
    isin = str(body.get("isin", "") or "").strip().upper()
    if isin and not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", isin):
        return jsonify({"errorCode": "isin_invalid"}), 400
    try:
        shares = float(body.get("shares", 0))
        avg_cost = float(body.get("avgCost", 0))
    except (TypeError, ValueError):
        return jsonify({"errorCode": "holding_values_not_numeric"}), 400

    if shares <= 0:
        return jsonify({"errorCode": "shares_invalid"}), 400
    if avg_cost < 0:
        return jsonify({"errorCode": "average_cost_invalid"}), 400

    holdings = load_holdings()
    if any(
    h["ticker"] == ticker and
    h.get("bank", "").strip().lower() == bank.lower()
    for h in holdings
):
        return jsonify({"errorCode": "holding_duplicate", "ticker": ticker}), 409

    # Validate ticker through yfinance. CASH is not a supported portfolio asset.
    if ticker == "CASH":
        return jsonify({"errorCode": "cash_not_supported"}), 400

    warning = None
    try:
        info = yf.Ticker(ticker).info or {}
        if not info.get("symbol") and not info.get("shortName"):
            warning = {"code": "ticker_unverified", "ticker": ticker}
    except Exception:
        warning = {"code": "ticker_unverified", "ticker": ticker}
    avg_cost_eur = convert_currency(avg_cost, get_portfolio_currency(), "EUR")
    if avg_cost_eur is None:
        return jsonify({"errorCode": "fx_unavailable"}), 503
    tax_category = str(body.get("taxCategory", "none") or "none")
    if tax_category not in _TAX_EXEMPTION_RATES:
        return jsonify({"errorCode": "tax_category_invalid"}), 400
    new_holding = {"ticker": ticker, "isin": isin, "bank": bank, "shares": shares, "avgCost": avg_cost_eur, "taxCategory": tax_category}
    holdings.append(new_holding)
    save_holdings(holdings)
    _clear_portfolio_cache()

    resp = dict(new_holding)
    if warning:
        resp["warningCode"] = warning["code"]
        resp["warningParams"] = {"ticker": warning["ticker"]}
    return jsonify(resp), 201


@app.route("/api/holdings/<ticker>", methods=["PUT"])
def api_holdings_update(ticker):
    """Update shares and/or avgCost for an existing holding."""
    ticker = ticker.upper().strip()
    bank = request.args.get("bank", "").strip()

    body = request.get_json(silent=True) or {}

    holdings = load_holdings()

    idx = next(
        (
            i for i, h in enumerate(holdings)
            if h["ticker"] == ticker
            and h.get("bank", "").strip().lower() == bank.lower()
        ),
        None
    )

    if idx is None:
        return jsonify({"errorCode": "holding_not_found", "ticker": ticker, "bank": bank}), 404

    h = holdings[idx]

    if "taxCategory" in body:
        tax_category = str(body.get("taxCategory", "none") or "none")
        if tax_category not in _TAX_EXEMPTION_RATES:
            return jsonify({"errorCode": "tax_category_invalid"}), 400
        h["taxCategory"] = tax_category

    if "isin" in body:
        new_isin = str(body.get("isin", "") or "").strip().upper()
        if new_isin and not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", new_isin):
            return jsonify({"errorCode": "isin_invalid"}), 400
        h["isin"] = new_isin

    if "bank" in body:
        new_bank = str(body["bank"]).strip()
        if not bank_exists(new_bank):
            return jsonify({"errorCode": "bank_invalid"}), 400

        # Prüfen, ob die Kombination ticker + neue Bank bereits existiert
        if any(
            i != idx
            and other["ticker"] == ticker
            and other.get("bank", "").strip().lower() == new_bank.lower()
            for i, other in enumerate(holdings)
        ):
            return jsonify({
                "errorCode": "holding_duplicate", "ticker": ticker, "bank": new_bank
            }), 409

        h["bank"] = new_bank

    if "shares" in body:
        try:
            h["shares"] = float(body["shares"])
        except (TypeError, ValueError):
            return jsonify({"errorCode": "shares_invalid"}), 400

    if "avgCost" in body:
        try:
            incoming_avg_cost = float(body["avgCost"])
        except (TypeError, ValueError):
            return jsonify({"errorCode": "average_cost_invalid"}), 400
        avg_cost_eur = convert_currency(incoming_avg_cost, get_portfolio_currency(), "EUR")
        if avg_cost_eur is None:
            return jsonify({"errorCode": "fx_unavailable"}), 503
        h["avgCost"] = avg_cost_eur

    holdings[idx] = h
    save_holdings(holdings)
    _clear_portfolio_cache()

    return jsonify(h)


@app.route("/api/holdings/<ticker>", methods=["DELETE"])
def api_holdings_delete(ticker):
    """Remove a holding."""
    ticker = ticker.upper().strip()
    bank = request.args.get("bank", "").strip()

    holdings = load_holdings()

    new_holdings = [
        h for h in holdings
        if not (
            h["ticker"] == ticker
            and h.get("bank", "").strip().lower() == bank.lower()
        )
    ]

    if len(new_holdings) == len(holdings):
        return jsonify({"errorCode": "holding_not_found", "ticker": ticker, "bank": bank}), 404

    save_holdings(new_holdings)
    _clear_portfolio_cache()

    return jsonify({
        "deleted": ticker,
        "bank": bank
    })


# ── Existing read-only endpoints ───────────────────────────────────────────────

@app.route("/api/predict/<ticker>")
def api_predict(ticker):
    ticker = ticker.upper().strip()
    cached = _cget(f"pred_{ticker}")
    if cached:
        return jsonify(cached)

    try:
        t = yf.Ticker(ticker)
        info = t.info or {}

        currency_raw = str(info.get("currency") or "USD")
        currency = "GBP" if currency_raw.upper() == "GBP" or currency_raw == "GBp" else currency_raw.upper()

        print(
            f"[YF DEBUG] {ticker}: "
            f"currency={currency_raw}, "
            f"quoteType={info.get('quoteType')}"
        )

        divs = t.dividends

        # Yahoo liefert britische Kurse teilweise in Pence (GBp).
        # Für die Anzeige wird auf GBP umgerechnet.
        if currency_raw == "GBp":
            if divs is not None and not divs.empty:
                divs = divs / 100

    except Exception as e:
        print(f"[PREDICT DEBUG] {ticker}: {repr(e)}", flush=True)
        return jsonify({"errorCode": "price_history_unavailable", "ticker": ticker}), 400

    if divs is None or divs.empty:
        return jsonify({"errorCode": "dividend_history_unavailable", "ticker": ticker}), 404

    price = _price(info)
    if price is not None and currency_raw == "GBp":
        price = price / 100
    name    = _s(info, "shortName") or ticker
    sector  = _s(info, "sector")
    eps     = _s(info, "trailingEps")
    pr      = _s(info, "payoutRatio")
    history = _quarterly_history(divs, 12)

    # CAGR — reuse shared helper (refactored from inline closure)
    c1, c5, c10, c20 = _div_cagr(divs, 1), _div_cagr(divs, 5), _div_cagr(divs, 10), _div_cagr(divs, 20)

    # Consistency: quarters with payment / total quarters in history
    try:
        q_series   = divs.resample("QE").sum()
        total_q    = max(1, len(q_series))
        paid_q     = int((q_series > 0).sum())
        consistency = round(paid_q / total_q * 100, 1)
    except Exception:
        consistency = 0.0

    streak  = _streak(divs)
    # BUG 2 fix: use dynamic frequency instead of hardcoded ×4
    freq_pred, freq_pred_est = _detect_div_frequency(divs)
    ann_div = round(float(divs.iloc[-1]) * freq_pred, 6)

    # Earnings coverage + payout ratio
    ec = round(eps / ann_div, 2) if eps and ann_div else None
    if not pr and eps and ann_div:
        pr = round(ann_div / eps, 4)

    # Confidence score
    cs   = consistency
    sb   = min(streak * 5, 50)
    crp  = 25 if (pr and pr > 0.75) else 0
    conf = min(100.0, max(0.0, cs + sb - crp))
    tier = "High" if conf >= 80 else ("Medium" if conf >= 50 else "Low")

    # Last raw payment (use actual payment, not quarterly-resampled)
    last_a = float(divs.iloc[-1])
    last_d_ts = divs.index[-1]
    last_d = last_d_ts  # keep as Timestamp for .date() / .strftime()

    # Forward projection using detected frequency (3 years = freq * 3 payments)
    gr          = c5 or c1 or 0.0
    today       = date.today()
    base_date   = last_d.date() if last_d is not None else today
    months_step = 12 // freq_pred  # months between payments

    payouts = []
    n_proj  = freq_pred * 3  # 3 years of payments
    for i in range(n_proj):
        amt = last_a * ((1 + gr / freq_pred) ** (i + 1))
        ed  = _add_months(base_date, (i + 1) * months_step)
        pd  = ed + timedelta(days=14)
        payouts.append({
            "exDate":     ed.strftime("%Y-%m-%d"),
            "payDate":    pd.strftime("%Y-%m-%d"),
            "amount":     round(amt, 4),
            "yoy":        round(gr, 4),
            "confidence": tier if i < freq_pred else ("Medium" if conf >= 50 else "Low"),
        })

    proj_annual = sum(p["amount"] for p in payouts[:freq_pred])  # first year of payments
    next_days   = (date.fromisoformat(payouts[0]["exDate"]) - today).days if payouts else None
    result = {
        "ticker":          ticker,
        "name":            name,
        "sector":          sector,
        "currency":        currency,
        "currentPrice":    price,
        "lastDeclared":    {
            "amount": round(last_a, 4),
            "date":   last_d.strftime("%Y-%m-%d") if last_d else None,
        },
        "nextPredicted":   {
            "amount":   payouts[0]["amount"] if payouts else None,
            "date":     payouts[0]["exDate"] if payouts else None,
            "daysAway": next_days,
        },
        "confidence":      round(conf, 1),
        "confidenceTier":  tier,
        "predictedPayouts":payouts,
        "history":         history,
        "growth":          {"cagr1y": c1, "cagr5y": c5, "cagr10y": c10, "cagr20y": c20},
        "consistency":     consistency,
        "consecutiveIncreases": streak,
        "safety":          {"payoutRatio": pr, "earningsCoverage": ec, "annualDivPerShare": ann_div},
        "confidenceBreakdown": {"consistencyScore": round(cs, 1), "streakBonus": round(sb, 1), "cutRiskPenalty": round(crp, 1)},
        "projectedAnnual":              round(proj_annual, 2),
        "projectedAnnualFor100Shares":  round(proj_annual * 100, 2),
    }
    _cset(f"pred_{ticker}", result)
    return jsonify(result)

@app.route("/api/tax-settings", methods=["GET", "POST"])
def api_tax_settings():
    if request.method == "GET":
        return jsonify(load_tax_settings())
    body = request.get_json(silent=True) or {}
    country = str(body.get("country", "DE")).upper()
    if country not in ("DE", "OTHER"):
        return jsonify({"errorCode": "tax_settings_invalid"}), 400
    # This first implementation models private assets only.
    settings = {"country": country, "assetType": "private"}
    try:
        save_tax_settings(settings)
        _clear_portfolio_cache()
    except Exception:
        app.logger.exception("Fehler beim Speichern der Steuer-Einstellungen")
        return jsonify({"errorCode": "save_failed"}), 500
    return jsonify(settings)


@app.route("/api/banks", methods=["GET"])
def api_banks_get():
    banks = load_banks()
    currency = get_portfolio_currency()
    holdings = _portfolio().get("holdings", [])
    tax_settings = load_tax_settings()
    total_allowance_eur = sum(float(x.get("taxAllowance", 0) or 0) for x in banks if isinstance(x, dict))
    enriched = []
    for bank in banks:
        allowance_eur = float(bank.get("taxAllowance", 0) or 0)
        bank_holdings = [h for h in holdings if str(h.get("bank", "")).strip().casefold() == str(bank.get("name", "")).strip().casefold()]
        gross_eur = sum(float(h.get("annualIncomeEUR", 0) or 0) for h in bank_holdings)
        exempt_eur = sum(float(h.get("annualIncomeEUR", 0) or 0) * _tax_exemption_rate(h.get("taxCategory", "none"), tax_settings) for h in bank_holdings)
        taxable_eur = gross_eur - exempt_eur
        remaining_eur = allowance_eur - taxable_eur
        enriched.append({
            **bank,
            "grossDividendsDisplay": convert_currency(gross_eur, "EUR", currency),
            "exemptIncomeDisplay": convert_currency(exempt_eur, "EUR", currency),
            "taxableIncomeDisplay": convert_currency(taxable_eur, "EUR", currency),
            "taxAllowanceDisplay": convert_currency(allowance_eur, "EUR", currency),
            "dividendsDisplay": convert_currency(gross_eur, "EUR", currency),
            "remainingDisplay": convert_currency(remaining_eur, "EUR", currency),
            "taxableIncomeEUR": round(taxable_eur, 2),
            "grossDividendsEUR": round(gross_eur, 2),
            "exemptIncomeEUR": round(exempt_eur, 2),
        })
    return jsonify({
        "banks": enriched,
        "totalTaxAllowance": total_allowance_eur,
        "totalTaxAllowanceDisplay": convert_currency(total_allowance_eur, "EUR", currency),
        "currency": currency,
        "comparisonBaseCurrency": "EUR",
        "taxSettings": tax_settings,
    })

@app.route("/api/banks", methods=["POST"])
def api_banks_save():
    body = request.get_json(silent=True) or {}
    entries = body.get("banks")
    if not isinstance(entries, list):
        return jsonify({"errorCode": "bank_data_invalid"}), 400
    result, seen = [], set()
    for item in entries:
        if not isinstance(item, dict): return jsonify({"errorCode": "bank_entry_invalid"}), 400
        name = str(item.get("name", "")).strip()
        if not name: return jsonify({"errorCode": "bank_name_required"}), 400
        key = name.casefold()
        if key in seen: return jsonify({"errorCode": "bank_duplicate", "bank": name}), 400
        seen.add(key)
        try: allowance = float(item.get("taxAllowance"))
        except (TypeError, ValueError): return jsonify({"errorCode": "tax_allowance_invalid", "bank": name}), 400
        if not 0 <= allowance <= 1000000: return jsonify({"errorCode": "tax_allowance_invalid", "bank": name}), 400
        result.append({"name": name, "taxAllowance": allowance})
    configured = {x["name"].casefold() for x in result}
    used = {str(h.get("bank", "")).strip().casefold() for h in load_holdings() if str(h.get("bank", "")).strip()}
    removed = sorted(used - configured)
    if removed:
        return jsonify({"errorCode": "bank_in_use", "securities": removed}), 409
    try: save_banks(result)
    except Exception:
        app.logger.exception("Fehler beim Speichern von banks.json")
        return jsonify({"errorCode": "save_failed"}), 500
    return jsonify({"banks": result, "totalTaxAllowance": sum(x["taxAllowance"] for x in result)})

@app.route("/api/income")
def api_income():
    currency = get_portfolio_currency()
    cache_key = f"income_{currency}"
    cached = _cget(cache_key)
    if cached:
        return jsonify(cached)

    port = _portfolio()
    today = date.today()
    monthly = _calendar_projection(port, today, 12)
    yearly_total = round(sum(v["total"] for v in monthly.values()), 2)
    result = {
        "monthly": monthly,
        "yearlyTotal": yearly_total,
        "monthlyAvg": round(yearly_total / 12, 2),
        "currency": currency,
    }
    _cset(cache_key, result)
    return jsonify(result)


@app.route("/api/calendar/subscription")
def api_calendar_subscription():
    if request.args.get("create") == "1":
        token = _load_calendar_token()
    else:
        # Nur prüfen, ob bereits ein Kalender-Token existiert.
        # Ein normaler Seitenaufruf darf keinen neuen Token erzeugen.
        try:
            with open(CALENDAR_TOKEN_FILE, "r", encoding="utf-8") as f:
                token = str(json.load(f).get("token", "")).strip()
            if len(token) < 40:
                return jsonify({"exists": False})
        except (OSError, ValueError, AttributeError):
            return jsonify({"exists": False})

    language = str(request.args.get("lang", DEFAULT_LANGUAGE)).strip().lower()
    available_languages = get_available_languages()
    if language not in available_languages:
        language = DEFAULT_LANGUAGE
    calendar_path = url_for("calendar_dividends_ics", token=token, lang=language)
    return jsonify({"exists": True, "path": calendar_path, "language": language})


def _merge_translation_dicts(base: dict, overrides: dict) -> dict:
    """Recursively merge translations; missing or blank values keep the base text."""
    result = dict(base) if isinstance(base, dict) else {}
    if not isinstance(overrides, dict):
        return result
    for key, value in overrides.items():
        if isinstance(value, dict):
            result[key] = _merge_translation_dicts(result.get(key, {}), value)
        elif value is not None and not (isinstance(value, str) and not value.strip()):
            result[key] = value
    return result


def _load_translation_payload(language: str) -> dict:
    """Load one validated translation JSON file."""
    if language not in get_available_languages():
        return {}
    try:
        with open(os.path.join(TRANSLATIONS_DIR, f"{language}.json"), "r", encoding="utf-8") as f:
            payload = json.load(f)
        return payload if isinstance(payload, dict) else {}
    except (OSError, ValueError):
        app.logger.warning("Übersetzungsdatei konnte nicht geladen werden: %s.json", language)
        return {}


def _calendar_translation(language: str) -> dict:
    """Load calendar labels and fill missing entries from the default language."""
    if language not in get_available_languages():
        language = DEFAULT_LANGUAGE
    default_payload = _load_translation_payload(DEFAULT_LANGUAGE)
    selected_payload = _load_translation_payload(language) if language != DEFAULT_LANGUAGE else default_payload
    default_section = default_payload.get("calendar", {})
    selected_section = selected_payload.get("calendar", {})
    return _merge_translation_dicts(
        default_section if isinstance(default_section, dict) else {},
        selected_section if isinstance(selected_section, dict) else {},
    )


@app.route("/calendar/dividends/<token>.ics")
def calendar_dividends_ics(token):
    expected = _load_calendar_token()
    if not secrets.compare_digest(token, expected):
        return jsonify({"errorCode": "unauthorized"}), 404

    language = str(request.args.get("lang", DEFAULT_LANGUAGE)).strip().lower()
    if language not in get_available_languages():
        language = DEFAULT_LANGUAGE
    labels = _calendar_translation(language)

    port = _portfolio()
    months = _calendar_projection(port, date.today(), 12)
    name_by_key = {}
    for h in port.get("holdings", []):
        key = (str(h.get("ticker", "")).upper(), str(h.get("bank", "")).casefold())
        name_by_key[key] = h.get("name") or h.get("ticker") or "Wertpapier"

    now_utc = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    calendar_name = labels.get("icsCalendarName", "Portfolio Tracker Dividends" if language != "de" else "Portfolio Tracker Dividenden")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:-//Portfolio Tracker//Dividend Calendar//{language.upper()}",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_ics_escape(calendar_name)}",
        "X-WR-TIMEZONE:Europe/Berlin",
    ]

    # Combine multiple lots of the same ticker at the same bank into one event.
    grouped_events = {}
    for month in months.values():
        for event in month["holdings"]:
               # Bereits erfolgte Ausschüttungen nicht ins Kalender-Abo übernehmen
            if not event.get("projected", True):
                continue
            ticker = str(event.get("ticker", "")).upper()
            bank = str(event.get("bank", ""))
            event_date = date.fromisoformat(event["date"])
            key = (ticker, bank.casefold(), event_date)
            if key not in grouped_events:
                grouped_events[key] = {"ticker": ticker, "bank": bank, "date": event_date, "amount": 0.0}
            grouped_events[key]["amount"] += float(event.get("amount") or 0)

    for event in sorted(grouped_events.values(), key=lambda item: (item["date"], item["ticker"], item["bank"])):
        ticker = event["ticker"]
        bank = event["bank"]
        event_date = event["date"]
        name = name_by_key.get((ticker, bank.casefold()), ticker)
        summary_template = labels.get("icsSummary", "Dividend: {name} ({ticker})" if language != "de" else "Dividende: {name} ({ticker})")
        summary = summary_template.format(name=name, ticker=ticker)
        bank_label = labels.get("icsBank", "Bank" if language != "de" else "Bank")
        bank_missing = labels.get("icsBankUnspecified", "Not specified" if language != "de" else "Nicht angegeben")
        amount_label = labels.get("icsExpectedAmount", "Expected amount" if language != "de" else "Erwarteter Betrag")
        forecast_label = labels.get("icsForecastSource", "Forecast from Portfolio Tracker" if language != "de" else "Prognose aus Portfolio Tracker")
        description = f"{bank_label}: {bank or bank_missing}\n{amount_label}: {event['amount']:.2f} {port.get('currency', 'EUR')}\n{forecast_label}"
        uid_source = f"{ticker}|{bank.casefold()}|{event_date.isoformat()}"
        uid = hashlib.sha256(uid_source.encode("utf-8")).hexdigest() + "@portfolio-tracker"
        lines.extend([
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTAMP:{now_utc}",
            f"DTSTART;VALUE=DATE:{event_date.strftime('%Y%m%d')}",
            f"DTEND;VALUE=DATE:{(event_date + timedelta(days=1)).strftime('%Y%m%d')}",
            f"SUMMARY:{_ics_escape(summary)}",
            f"DESCRIPTION:{_ics_escape(description)}",
            "STATUS:TENTATIVE",
            "TRANSP:TRANSPARENT",
            "END:VEVENT",
        ])

    lines.append("END:VCALENDAR")
    ics = "\r\n".join(_ics_fold(line) for line in lines) + "\r\n"
    response = app.response_class(ics, mimetype="text/calendar; charset=utf-8")
    response.headers["Content-Disposition"] = 'inline; filename="portfolio-tracker-dividends.ics"'
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    return response


@app.route("/api/performance")
def api_performance():
    currency = get_portfolio_currency()
    cache_key = f"perf_{currency}"
    cached = _cget(cache_key)
    if cached:
        return jsonify(cached)

    port = _portfolio()
    perf = []
    for h in port["holdings"]:
        pr = h["gainLossPct"] or 0.0
        # BUG 1 fix: guard against avgCost == 0
        dr = round(h["annualDividendPerShare"] / h["avgCost"], 6) if (h["annualDividendPerShare"] and h["avgCost"]) else 0.0
        perf.append({
            "ticker":        h["ticker"],
            "totalReturn":   round(pr + dr, 6),
            "priceReturn":   pr,
            "dividendReturn":dr,
            "gainLoss":      h["gainLoss"],
            "gainLossPct":   h["gainLossPct"],
        })

    m      = port["metadata"]
    result = {
        "holdings": perf,
        "portfolio": {
            "totalGainLoss":    m["totalGainLoss"],
            "totalGainLossPct": m["totalGainLossPct"],
        },
    }
    _cset(cache_key, result)
    return jsonify(result)



def _comparison_period_start(period: str):
    today = date.today()
    if period == "1m":
        return today - timedelta(days=31), "3mo"
    if period == "3m":
        return today - timedelta(days=93), "6mo"
    if period == "6m":
        return today - timedelta(days=186), "1y"
    if period == "ytd":
        return date(today.year, 1, 1), "1y"
    if period == "1y":
        return today - timedelta(days=366), "2y"
    if period == "5y":
        return today - timedelta(days=365 * 5 + 2), "max"
    return date(1900, 1, 1), "max"


def _history_close(ticker: str, period: str):
    """Fetch dividend-adjusted daily closes; return a date-indexed Series."""
    import pandas as pd
    history = yf.Ticker(ticker).history(period=period, interval="1d", auto_adjust=True)
    if history is None or history.empty or "Close" not in history:
        return pd.Series(dtype="float64")
    values = history["Close"].dropna().astype(float)
    if values.empty:
        return values
    values.index = pd.to_datetime(values.index).tz_localize(None).normalize()
    return values[~values.index.duplicated(keep="last")].sort_index()


def _historical_usd_per_currency(currency: str, period: str, cache: dict):
    """Historical USD value of one currency unit (USD itself is always 1)."""
    import pandas as pd
    currency = str(currency or "USD").strip().upper()
    if currency == "GBP":
        pair = "GBPUSD=X"
    elif currency == "CHF":
        pair = "CHFUSD=X"
    elif currency == "EUR":
        pair = "EURUSD=X"
    elif currency == "USD":
        return None
    else:
        raise ValueError(f"Unsupported currency: {currency}")
    if pair not in cache:
        cache[pair] = _history_close(pair, period)
    return cache[pair]


@app.route("/api/performance/comparison")
def api_performance_comparison():
    """Compare current holdings (held constant retrospectively) with active benchmarks."""
    import pandas as pd
    period = (request.args.get("period") or "1y").lower()
    if period not in ("1m", "3m", "6m", "ytd", "1y", "5y", "all"):
        return jsonify({"errorCode": "period_invalid"}), 400
    currency = get_portfolio_currency()
    cache_key = f"perf_comparison_{currency}_{period}"
    cached = None if request.args.get("refresh") == "1" else _cget(cache_key)
    if cached:
        return jsonify(cached)

    benchmarks = [b for b in load_benchmarks() if b.get("active", True)]
    if not benchmarks:
        return jsonify({"period": period, "currency": currency, "labels": [], "datasets": [], "message": "no_active_benchmarks"})

    start_date, yf_period = _comparison_period_start(period)
    fx_cache = {}
    series_by_name = {}
    errors = []

    # Simulated portfolio: today's share counts are held constant throughout the period.
    grouped = {}
    for holding in load_holdings():
        ticker = str(holding.get("ticker") or "").strip().upper()
        shares = float(holding.get("shares") or 0)
        if not ticker or shares <= 0:
            continue
        grouped.setdefault(ticker, {"shares": 0.0, "currency": None})
        grouped[ticker]["shares"] += shares

    current_port = _portfolio()
    currencies = {str(h.get("ticker", "")).upper(): h.get("currency", "USD") for h in current_port.get("holdings", [])}
    portfolio_components = {}
    for ticker, item in grouped.items():
        try:
            raw_currency = str(currencies.get(ticker) or "USD").strip()
            scale = 0.01 if raw_currency == "GBp" else 1.0
            native_currency = "GBP" if raw_currency == "GBp" else raw_currency.upper()
            prices = _history_close(ticker, yf_period)
            if prices.empty:
                errors.append(ticker)
                continue
            values = prices * item["shares"] * scale
            if native_currency != currency:
                source_usd = _historical_usd_per_currency(native_currency, yf_period, fx_cache)
                target_usd = _historical_usd_per_currency(currency, yf_period, fx_cache)
                if source_usd is None:
                    source_usd = pd.Series(1.0, index=values.index)
                if target_usd is None:
                    target_usd = pd.Series(1.0, index=values.index)
                fx = pd.concat([source_usd.rename("source"), target_usd.rename("target")], axis=1, sort=False).sort_index().ffill()
                fx = fx.reindex(values.index).ffill().dropna()
                values = values.reindex(fx.index) * fx["source"] / fx["target"]
            portfolio_components[ticker] = values.rename(ticker)
        except Exception as exc:
            print(f"[BENCHMARK] Portfolio history failed for {ticker}: {exc}", flush=True)
            errors.append(ticker)

    if portfolio_components:
        portfolio_frame = pd.concat(portfolio_components.values(), axis=1, sort=False).sort_index().ffill()
        portfolio_values = portfolio_frame.sum(axis=1, min_count=1).dropna()
        if not portfolio_values.empty:
            series_by_name["portfolio"] = ("Portfolio (current holdings)", portfolio_values)

    names_changed = False
    for benchmark in benchmarks:
        ticker = str(benchmark.get("ticker") or "").strip().upper()
        if not ticker:
            continue
        try:
            instrument = yf.Ticker(ticker)
            info = instrument.info or {}
            current_name = str(benchmark.get("name") or "").strip()
            if not current_name or current_name.upper() == ticker:
                resolved_name = next((str(info.get(field) or "").strip() for field in ("longName", "shortName", "displayName", "name") if str(info.get(field) or "").strip() and str(info.get(field) or "").strip().upper() != ticker), ticker)
                if resolved_name != current_name:
                    benchmark["name"] = resolved_name[:80]
                    names_changed = True
            raw_currency = str(info.get("currency") or "USD").strip()
            scale = 0.01 if raw_currency == "GBp" else 1.0
            native_currency = "GBP" if raw_currency == "GBp" else raw_currency.upper()
            prices = _history_close(ticker, yf_period)
            if prices.empty:
                errors.append(ticker)
                continue
            values = prices * scale
            if native_currency != currency:
                source_usd = _historical_usd_per_currency(native_currency, yf_period, fx_cache)
                target_usd = _historical_usd_per_currency(currency, yf_period, fx_cache)
                if source_usd is None:
                    source_usd = pd.Series(1.0, index=values.index)
                if target_usd is None:
                    target_usd = pd.Series(1.0, index=values.index)
                fx = pd.concat([source_usd.rename("source"), target_usd.rename("target")], axis=1, sort=False).sort_index().ffill()
                fx = fx.reindex(values.index).ffill().dropna()
                values = values.reindex(fx.index) * fx["source"] / fx["target"]
            series_by_name[ticker] = (benchmark.get("name") or ticker, values)
        except Exception as exc:
            print(f"[BENCHMARK] History failed for {ticker}: {exc}", flush=True)
            errors.append(ticker)

    if names_changed:
        try:
            save_benchmarks(benchmarks)
        except OSError:
            pass

    if not series_by_name:
        result = {"period": period, "currency": currency, "labels": [], "datasets": [], "errors": errors, "message": "no_history_data"}
        _cset(cache_key, result)
        return jsonify(result)

    # Align all lines to the same calendar and common start date, then normalize to 100.
    frame = pd.concat({key: value[1] for key, value in series_by_name.items()}, axis=1, sort=False).sort_index().ffill()
    frame = frame.loc[frame.index.date >= start_date].dropna(how="all")
    first_common = frame.dropna().index.min() if not frame.dropna().empty else None
    if first_common is not None:
        frame = frame.loc[first_common:].dropna(how="any")
    datasets = []
    for key, (label, _) in series_by_name.items():
        if key not in frame or frame[key].dropna().empty:
            continue
        values = frame[key].dropna()
        base = float(values.iloc[0])
        if base <= 0:
            continue
        normalized = (values / base * 100).round(3)
        datasets.append({"key": key, "label": label, "data": [round(float(v), 3) if pd.notna(v) else None for v in normalized.reindex(frame.index)]})

    result = {
        "period": period, "currency": currency,
        "labels": [idx.strftime("%Y-%m-%d") for idx in frame.index],
        "datasets": datasets, "errors": sorted(set(errors)),
        "simulation": True,
    }
    _cset(cache_key, result)
    return jsonify(result)

@app.route("/api/performance/treemap")
def api_performance_treemap():
    """Historical price performance per holding for the portfolio treemap."""
    period = (request.args.get("period") or "1d").lower()
    if period not in ("1d", "1m", "ytd", "1y"):
        return jsonify({"errorCode": "period_invalid"}), 400

    cache_key = f"perf_treemap_{get_portfolio_currency()}_{period}"
    cached = _cget(cache_key)
    if cached:
        return jsonify(cached)

    port = _portfolio()
    grouped = {}
    for h in port.get("holdings", []):
        ticker = str(h.get("ticker") or "").strip().upper()
        if not ticker:
            continue
        item = grouped.setdefault(ticker, {
            "ticker": ticker,
            "marketValue": 0.0,
            "shares": 0.0,
        })
        item["marketValue"] += float(h.get("marketValue") or 0)
        item["shares"] += float(h.get("shares") or 0)

    results = []
    today = date.today()
    for ticker, item in grouped.items():
        change = None
        try:
            hist = yf.Ticker(ticker).history(
                period="2y", interval="1d", auto_adjust=True
            )
            if hist is not None and not hist.empty and "Close" in hist:
                closes = hist["Close"].dropna()
                if len(closes) >= 2:
                    latest_date = closes.index[-1].date()
                    latest_price = float(closes.iloc[-1])
                    if period == "1d":
                        base_price = float(closes.iloc[-2])
                    else:
                        if period == "1m":
                            cutoff = latest_date - timedelta(days=30)
                        elif period == "ytd":
                            cutoff = date(latest_date.year, 1, 1)
                        else:
                            cutoff = latest_date - timedelta(days=365)

                        eligible = [
                            (idx, value) for idx, value in closes.items()
                            if idx.date() <= cutoff
                        ]
                        base_price = float(eligible[-1][1]) if eligible else None

                    if base_price and base_price > 0:
                        change = (latest_price / base_price) - 1
        except Exception as exc:
            print(f"[TREEMAP] Historische Daten für {ticker} fehlgeschlagen: {exc}", flush=True)

        results.append({
            "ticker": ticker,
            "marketValue": round(item["marketValue"], 2),
            "shares": round(item["shares"], 6),
            "performance": round(change, 6) if change is not None else None,
        })

    total_value = sum(max(0, x["marketValue"]) for x in results)
    for item in results:
        item["weight"] = round(item["marketValue"] / total_value, 6) if total_value > 0 else 0

    result = {
        "period": period,
        "totalMarketValue": round(total_value, 2),
        "holdings": sorted(results, key=lambda x: x["marketValue"], reverse=True),
    }
    _cset(cache_key, result)
    return jsonify(result)


# ── Stock Deep-Dive financials ────────────────────────────────────────────────

@app.route("/api/financials/<ticker>")
def api_financials(ticker):
    ticker    = ticker.upper().strip()

    cache_key = f"fin_{ticker}"

    # In-memory cache (15 min)
    cached = _cget(cache_key)
    if cached:
        return jsonify(cached)

    # File cache (90 days)
    file_cached = _load_cache(ticker)
    if file_cached and file_cached.get("currency"):
        try:
            lu = date.fromisoformat(file_cached.get("last_updated", ""))
            if (date.today() - lu).days < 90:
                _cset(cache_key, file_cached)
                return jsonify(file_cached)
        except Exception:
            pass

    try:
        t    = yf.Ticker(ticker)
        info = t.info or {}
    except Exception:
        return jsonify({"errorCode": "fetch_failed", "ticker": ticker})

    # ── ETF detection ──────────────────────────────────────────────────────────
    quote_type = (info.get("quoteType") or "").upper()
    has_sector = bool(info.get("sector"))
    is_etf     = quote_type in ("ETF", "MUTUALFUND") or not has_sector

    if is_etf:
        # Double-check: if income statement exists, treat as stock
        try:
            stmt = t.income_stmt
            if stmt is not None and not stmt.empty:
                is_etf = False
        except Exception:
            pass

    if is_etf:
        price_history = []
        try:
            hist = t.history(period="5y", interval="1mo")
            for ts, row in hist.iterrows():
                try:
                    close = float(row["Close"])
                    if close == close and close > 0:   # NaN check
                        price_history.append({
                            "date":  ts.strftime("%Y-%m-%d"),
                            "price": round(close, 2),
                        })
                except (TypeError, ValueError, KeyError):
                    pass
        except Exception:
            pass

        try:
            _etf_divs = t.dividends
        except Exception:
            _etf_divs = None
        div_history = _quarterly_history(_etf_divs, 20)

        _etf_div_growth   = _compute_div_growth(_etf_divs)   if (_etf_divs is not None and not _etf_divs.empty) else None
        _etf_div_pershare = _compute_div_pershare(_etf_divs) if (_etf_divs is not None and not _etf_divs.empty) else None
        result = {
            "isETF":          True,
            "ticker":         ticker,
            "name":           _s(info, "shortName"),
            "currency":       _s(info, "currency") or "USD",
            "currentPrice":   _price(info),
            "priceHistory":   price_history,
            "dividendHistory": div_history,
            # Top-level for backwards compatibility
            "divGrowth":      _etf_div_growth,
            "divPerShare":    _etf_div_pershare,
            # Also in annual dict so renderDeepDiveCharts can display them
            "annual": {
                "divGrowth":     _etf_div_growth,
                "divPerShare":   _etf_div_pershare,
                "payoutHistory": None,  # ETFs have no income statement
            },
        }
        _cset(cache_key, result)
        _save_cache(ticker, result)
        return jsonify(result)

    # ── Stock path ─────────────────────────────────────────────────────────────

    def _extract_row(df, *row_names):
        if df is None or df.empty:
            return None
        for name in row_names:
            if name in df.index:
                row = df.loc[name].dropna()
                items = sorted(
                    [{"period": str(col.date() if hasattr(col, "date") else col)[:10],
                      "value":  round(float(v), 2)}
                     for col, v in row.items()],
                    key=lambda x: x["period"]
                )
                return items or None
        return None

    # yfinance data
    ann_yf = {"revenue": None, "netIncome": None, "eps": None, "expenses": None}
    qtr_yf = {"revenue": None, "netIncome": None, "eps": None, "expenses": None}

    try:
        stmt = t.income_stmt
        if stmt is not None and not stmt.empty:
            ann_yf["revenue"]   = _extract_row(stmt, "Total Revenue", "Revenue")
            ann_yf["netIncome"] = _extract_row(stmt, "Net Income", "Net Income Common Stockholders")
            ann_yf["eps"]       = _extract_row(stmt, "Basic EPS", "Diluted EPS")
            ann_yf["expenses"]  = _extract_row(stmt, "Total Expenses", "Operating Expense",
                                               "Total Operating Expenses", "Cost Of Revenue")
    except Exception:
        pass

    try:
        qstmt = t.quarterly_income_stmt
        if qstmt is not None and not qstmt.empty:
            qtr_yf["revenue"]   = _extract_row(qstmt, "Total Revenue", "Revenue")
            qtr_yf["netIncome"] = _extract_row(qstmt, "Net Income", "Net Income Common Stockholders")
            qtr_yf["eps"]       = _extract_row(qstmt, "Basic EPS", "Diluted EPS")
            qtr_yf["expenses"]  = _extract_row(qstmt, "Total Expenses", "Operating Expense",
                                               "Total Operating Expenses", "Cost Of Revenue")
    except Exception:
        pass

    # Alpha Vantage enrichment + merge with yfinance
    av_data    = _fetch_av_financials(ticker)
    av_annual  = av_data["annual"]    if av_data else None
    av_qtr     = av_data["quarterly"] if av_data else None

    time.sleep(13)  # stay within 5 req/min AV free tier limit
    cf_data    = _fetch_av_cashflow(ticker)
    cf_annual  = cf_data["annual"]    if cf_data else None
    cf_qtr     = cf_data["quarterly"] if cf_data else None
    annual_fcf = cf_annual.get("fcf") if cf_annual else None
    qtr_fcf    = cf_qtr.get("fcf")    if cf_qtr    else None

    def _m(av_src, yf_src, key):
        tv = av_src.get(key) if av_src else None
        yv = yf_src.get(key)
        if tv and yv:
            return _merge_periods(tv, yv)
        return tv or yv

    annual_rev = _m(av_annual, ann_yf, "revenue")
    annual_ni  = _m(av_annual, ann_yf, "netIncome")
    annual_eps = _m(av_annual, ann_yf, "eps")
    annual_exp = _m(av_annual, ann_yf, "expenses")

    # Explicit yfinance EPS fill: cover any periods yfinance has that are still missing
    if ann_yf.get("eps") and annual_ni:
        have_eps   = {e["period"] for e in (annual_eps or [])}
        yf_eps_map = {e["period"]: e for e in ann_yf["eps"]}
        yf_fill    = [yf_eps_map[p["period"]] for p in annual_ni
                      if p["period"] not in have_eps and p["period"] in yf_eps_map]
        if yf_fill:
            annual_eps = _merge_periods(annual_eps or [], yf_fill)

    qtr_rev = _m(av_qtr, qtr_yf, "revenue")
    qtr_ni  = _m(av_qtr, qtr_yf, "netIncome")
    qtr_eps = _m(av_qtr, qtr_yf, "eps")
    qtr_exp = _m(av_qtr, qtr_yf, "expenses")

    # Computed metrics (percent values)
    annual_margin = _compute_margin(annual_rev, annual_ni)
    annual_growth = _compute_growth(annual_rev)
    qtr_margin    = _compute_margin(qtr_rev, qtr_ni)
    qtr_growth    = _compute_growth(qtr_rev)

    # Dividend metrics (yfinance dividend history)
    try:
        _divs = t.dividends
    except Exception:
        _divs = None
    ann_div_growth   = _compute_div_growth(_divs)   if (_divs is not None and not _divs.empty) else None
    ann_div_pershare = _compute_div_pershare(_divs) if (_divs is not None and not _divs.empty) else None
    payout_hist      = _compute_payout_history(cf_annual, annual_ni)

    # ── Forward estimates ──────────────────────────────────────────────────────
    fwd = {
        "epsCurrentYear": None, "epsNextYear": None,
        "revCurrentYear": None, "revNextYear": None,
        "ltGrowthRate":   None,
        "priceTargetLow": None, "priceTargetMean": None, "priceTargetHigh": None,
        "currentPrice":   _price(info),
    }

    try:
        ee = t.earnings_estimate
        if ee is not None and not ee.empty:
            def _ee_val(col):
                if col not in ee.columns:
                    return None
                for rn in ("Avg", "avg", "Average"):
                    if rn in ee.index:
                        v = ee.loc[rn, col]
                        return round(float(v), 4) if v is not None and str(v) != "nan" else None
                return None
            fwd["epsCurrentYear"] = _ee_val("0y")
            fwd["epsNextYear"]    = _ee_val("+1y")
    except Exception:
        pass

    # EPS fallbacks from info
    if fwd["epsCurrentYear"] is None:
        try:
            v = info.get("trailingEps")
            if v is not None:
                fwd["epsCurrentYear"] = round(float(v), 4)
        except Exception:
            pass
    if fwd["epsNextYear"] is None:
        try:
            v = info.get("forwardEps")
            if v is not None:
                fwd["epsNextYear"] = round(float(v), 4)
        except Exception:
            pass

    try:
        re = t.revenue_estimate
        if re is not None and not re.empty:
            def _re_val(col):
                if col not in re.columns:
                    return None
                for rn in ("Avg", "avg", "Average"):
                    if rn in re.index:
                        v = re.loc[rn, col]
                        return round(float(v), 2) if v is not None and str(v) != "nan" else None
                return None
            fwd["revCurrentYear"] = _re_val("0y")
            fwd["revNextYear"]    = _re_val("+1y")
    except Exception:
        pass

    try:
        ge = t.growth_estimates
        if ge is not None and not ge.empty:
            for idx_name in ("5 Years (per annum)", "Next 5 Years (per annum)", "+5y", "5y"):
                if idx_name in ge.index:
                    col = ge.columns[0] if len(ge.columns) else None
                    if col is not None:
                        v = ge.loc[idx_name, col]
                        if v is not None and str(v) != "nan":
                            fwd["ltGrowthRate"] = round(float(v), 4)
                    break
    except Exception:
        pass

    # LT growth fallback
    if fwd["ltGrowthRate"] is None:
        for k in ("earningsGrowth", "revenueGrowth"):
            try:
                v = info.get(k)
                if v is not None:
                    fwd["ltGrowthRate"] = round(float(v), 4)
                    break
            except Exception:
                pass

    try:
        apt = t.analyst_price_targets
        if apt is not None and isinstance(apt, dict):
            fwd["priceTargetLow"]  = apt.get("low")
            fwd["priceTargetMean"] = apt.get("mean")
            fwd["priceTargetHigh"] = apt.get("high")
    except Exception:
        pass

    # Price target fallbacks
    for fwd_key, info_key in (
        ("priceTargetMean", "targetMeanPrice"),
        ("priceTargetLow",  "targetLowPrice"),
        ("priceTargetHigh", "targetHighPrice"),
    ):
        if fwd[fwd_key] is None:
            try:
                v = info.get(info_key)
                if v is not None:
                    fwd[fwd_key] = round(float(v), 2)
            except Exception:
                pass

    result = {
        "isETF":        False,
        "ticker":       ticker,
        "name":         _s(info, "shortName"),
        "currency":     _s(info, "currency") or "USD",
        "sector":       _s(info, "sector"),
        "currentPrice": _price(info),
        "annual": {
            "revenue": annual_rev, "netIncome": annual_ni,
            "eps": annual_eps,     "expenses":  annual_exp,
            "margin": annual_margin, "growth": annual_growth,
            "divGrowth":     ann_div_growth,
            "divPerShare":   ann_div_pershare,
            "payoutHistory": payout_hist,
            "fcf":           annual_fcf,
        },
        "quarterly": {
            "revenue": qtr_rev, "netIncome": qtr_ni,
            "eps": qtr_eps,     "expenses":  qtr_exp,
            "margin": qtr_margin, "growth": qtr_growth,
            "fcf":    qtr_fcf,
        },
        "forward": fwd,
    }
    _cset(cache_key, result)
    _save_cache(ticker, result)
    return jsonify(result)


@app.route("/api/financials/<ticker>/refresh", methods=["POST"])
def api_financials_refresh(ticker):
    ticker = ticker.upper().strip()
    path   = _cache_path(ticker)
    try:
        if os.path.exists(path):
            os.remove(path)
    except Exception:
        pass
    _cache.pop(f"fin_{ticker}", None)
    return jsonify({"ok": True})


# ── Goal settings ─────────────────────────────────────────────────────────────

@app.route("/api/goal", methods=["GET"])
def api_goal_get():
    goal_data = load_goal()
    currency = get_portfolio_currency()
    return jsonify({
        "goal": goal_data["goal"],
        "milestones": goal_data["milestones"],
        "currency": currency,
    })


@app.route("/api/goal", methods=["POST"])
def api_goal_post():
    try:
        body = request.get_json(force=True) or {}
    except Exception:
        return jsonify({"errorCode": "invalid_payload"}), 400

    try:
        goal = float(body.get("goal", 24000))
    except (TypeError, ValueError):
        return jsonify({"errorCode": "yearly_goal_not_numeric"}), 400

    if goal <= 0:
        return jsonify({"errorCode": "yearly_goal_invalid"}), 400

    raw_ms = body.get("milestones", _GOAL_DEFAULTS["milestones"])
    try:
        milestones = [float(x) for x in raw_ms]
    except (TypeError, ValueError):
        return jsonify({"errorCode": "milestones_invalid"}), 400

    if len(milestones) != 4:
        return jsonify({"errorCode": "milestones_count_invalid"}), 400

    currency = get_portfolio_currency()
    # Persist the entered numbers unchanged: the goal is always denominated
    # in the currently selected portfolio currency, not a fixed base currency.
    stored = {"goal": goal, "milestones": milestones}
    save_goal(stored)
    _clear_portfolio_cache()
    return jsonify({"goal": goal, "milestones": milestones, "currency": currency})


# ── Startup ────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print()
    print("  Portfolio Tracker running at http://localhost:5000")
    print()
    app.run(host="0.0.0.0", port=5000, debug=False)
