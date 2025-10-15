# finance_mcp.py
# Remote MCP exposing two tools backed by yfinance:
#  - stock_price(symbol: str) -> current price + currency + timestamp
#  - stock_history(symbol: str, start: str|None, end: str|None, period: str|None, interval: str) -> historical rows

import asyncio
import json
import datetime as dt
from typing import Optional
import yfinance as yf
from fastmcp import FastMCP

# Create FastMCP instance
mcp = FastMCP("finance_mcp", version="1.0.0")

# Helper: pretty content wrapper compatible with MCP content format
def _text_content_from_data(data) -> dict:
    text = data if isinstance(data, str) else json.dumps(data, indent=2, ensure_ascii=False)
    return {"content": [{"type": "text", "text": text}]}


def _safe_float(x):
    try:
        return float(x)
    except Exception:
        return None


# pandas helpers (lazy import to avoid module-level overhead)
def pd_ts_to_iso(ts):
    try:
        # pandas Timestamp has to_pydatetime
        return ts.to_pydatetime().isoformat()
    except Exception:
        return str(ts)


def pd_isna(x):
    try:
        import pandas as _pd
        return _pd.isna(x)
    except Exception:
        return x is None


# --- Tools ---
@mcp.tool
async def stock_price(symbol: str) -> dict:
    """Return current price for the ticker symbol using yfinance.

    Example: symbol='TCS.NS' or 'AAPL'
    """
    try:
        # yfinance is synchronous; run in threadpool
        def _fetch():
            t = yf.Ticker(symbol)
            info = getattr(t, "info", None) or {}
            price = info.get("currentPrice") or info.get("regularMarketPrice") or None
            currency = info.get("currency")
            # fallback to history if price missing
            if price is None:
                try:
                    hist = t.history(period="1d", interval="1m")
                    if not hist.empty:
                        price = hist["Close"].iloc[-1]
                except Exception:
                    pass
            return {"symbol": symbol, "price": _safe_float(price), "currency": currency}

        data = await asyncio.to_thread(_fetch)
        data["timestamp"] = dt.datetime.utcnow().isoformat() + "Z"
        return _text_content_from_data(data)
    except Exception as e:
        return _text_content_from_data({"error": str(e)})


@mcp.tool
async def stock_history(
    symbol: str,
    start: Optional[str] = None,
    end: Optional[str] = None,
    period: Optional[str] = None,
    interval: str = "1d",
) -> dict:
    """Return historical OHLCV rows for a ticker.

    - Provide either start+end (ISO YYYY-MM-DD) OR period (e.g. '1mo','6mo','1y').
    - interval examples: '1d','1h','1m','5m'.

    Example: stock_history('TCS.NS', period='1mo', interval='1d')
    """
    try:
        def _fetch_hist():
            t = yf.Ticker(symbol)
            # choose fetch strategy
            if start and end:
                try:
                    start_dt = dt.datetime.fromisoformat(start)
                    end_dt = dt.datetime.fromisoformat(end)
                    hist = t.history(start=start_dt, end=end_dt, interval=interval)
                except Exception as e:
                    raise RuntimeError(f"Invalid start/end format: {e}")
            elif period:
                hist = t.history(period=period, interval=interval)
            else:
                hist = t.history(period="1mo", interval=interval)
            return hist

        hist = await asyncio.to_thread(_fetch_hist)

        rows = []
        # hist may be an empty DataFrame
        try:
            for idx, row in hist.iterrows():
                rows.append({
                    "datetime": pd_ts_to_iso(idx),
                    "open": _safe_float(row.get("Open")),
                    "high": _safe_float(row.get("High")),
                    "low": _safe_float(row.get("Low")),
                    "close": _safe_float(row.get("Close")),
                    "volume": int(row.get("Volume")) if (not pd_isna(row.get("Volume")) and row.get("Volume") is not None) else None,
                })
        except Exception:
            # if hist isn't a DataFrame or has different layout, fall back to stringifying
            return _text_content_from_data({"symbol": symbol, "rows": str(hist)})

        start_out = start if start else (rows[0]["datetime"] if rows else None)
        end_out = end if end else (rows[-1]["datetime"] if rows else None)

        out = {
            "symbol": symbol,
            "start": start_out,
            "end": end_out,
            "interval": interval,
            "rows": rows,
        }
        return _text_content_from_data(out)
    except Exception as e:
        return _text_content_from_data({"error": str(e)})


# Expose as ASGI app so an MCP transport or HTTP client can call the tools
mcp.http_app()


if __name__ == "__main__":
    # for local dev you can run:
    # uvicorn finance_mcp:app --reload --port 8000
    import uvicorn
    # uvicorn.run("finance_mcp:app", host="0.0.0.0", port=8000, reload=True)
    print("finance_mcp module loaded. Use an MCP transport to call the tools.")
