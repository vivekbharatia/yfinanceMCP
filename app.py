# app.py
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel
import yfinance as yf
from typing import Optional
import datetime as dt

app = FastAPI(title="Finance API (yfinance-backed)")

class PriceResponse(BaseModel):
    symbol: str
    price: Optional[float]
    currency: Optional[str]
    timestamp: Optional[str]

class HistoryResponse(BaseModel):
    symbol: str
    start: str
    end: str
    interval: str
    rows: list

def _safe_float(x):
    try:
        return float(x)
    except Exception:
        return None

@app.get("/price", response_model=PriceResponse)
def get_price(symbol: str = Query(..., description="Ticker symbol, e.g. TCS.NS or AAPL")):
    """
    Get current price for a ticker using yfinance.
    Example: /price?symbol=TCS.NS
    """
    try:
        ticker = yf.Ticker(symbol)
        info = ticker.info or {}
        # yfinance sometimes uses 'currentPrice' or 'regularMarketPrice'
        price = info.get("currentPrice") or info.get("regularMarketPrice") or None
        currency = info.get("currency")
        # fallback to fast history check if price missing
        if price is None:
            hist = ticker.history(period="1d", interval="1m")
            if not hist.empty:
                price = hist["Close"].iloc[-1]
        timestamp = dt.datetime.utcnow().isoformat() + "Z"
        return PriceResponse(symbol=symbol, price=_safe_float(price), currency=currency, timestamp=timestamp)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/history", response_model=HistoryResponse)
def get_history(
    symbol: str = Query(..., description="Ticker symbol"),
    start: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end: Optional[str] = Query(None, description="YYYY-MM-DD"),
    period: Optional[str] = Query(None, description="Alternative to start/end, e.g. 1mo, 6mo, 1y"),
    interval: str = Query("1d", description="data interval: 1d,1h,1m,5m etc")
):
    """
    Get historical data for a ticker.
    Example: /history?symbol=TCS.NS&period=1mo&interval=1d
    or: /history?symbol=TCS.NS&start=2024-01-01&end=2024-10-01
    """
    try:
        ticker = yf.Ticker(symbol)

        # parse dates if provided
        if start and end:
            start_dt = dt.datetime.fromisoformat(start)
            end_dt = dt.datetime.fromisoformat(end)
            hist = ticker.history(start=start_dt, end=end_dt, interval=interval)
        elif period:
            hist = ticker.history(period=period, interval=interval)
            # yfinance may return index in timezone-aware; ensure string conversion later
        else:
            # default to 1mo if nothing provided
            hist = ticker.history(period="1mo", interval=interval)

        rows = []
        for idx, row in hist.iterrows():
            # idx can be Timestamp
            rows.append({
                "datetime": pd_ts_to_iso(idx),
                "open": _safe_float(row.get("Open")),
                "high": _safe_float(row.get("High")),
                "low": _safe_float(row.get("Low")),
                "close": _safe_float(row.get("Close")),
                "volume": int(row.get("Volume")) if not pd_isna(row.get("Volume")) else None
            })

        start_out = start if start else (rows[0]["datetime"] if rows else None)
        end_out = end if end else (rows[-1]["datetime"] if rows else None)
        return HistoryResponse(symbol=symbol, start=start_out, end=end_out, interval=interval, rows=rows)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# small helpers to avoid importing pandas in top level if not needed
def pd_ts_to_iso(ts):
    try:
        return ts.to_pydatetime().isoformat()
    except Exception:
        # fallback str
        return str(ts)

def pd_isna(x):
    try:
        import pandas as _pd
        return _pd.isna(x)
    except Exception:
        return x is None
