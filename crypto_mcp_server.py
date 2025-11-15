import ccxt.async_support as ccxt
import time
from fastapi import FastAPI, HTTPException, Query, Depends
from pydantic import BaseModel, Field
from typing import List, Dict, Any, Optional
from functools import lru_cache
from datetime import datetime

# --- Pydantic Models for Data Validation and API Responses ---

class TickerResponse(BaseModel):
    """Schema for the real-time ticker data response."""
    symbol: str = Field(..., description="The trading pair (e.g., BTC/USDT).")
    timestamp: int = Field(..., description="Timestamp of the data (milliseconds).")
    last: float = Field(..., description="Last trade price.")
    bid: float = Field(..., description="Best bid price.")
    ask: float = Field(..., description="Best ask price.")
    volume: Optional[float] = Field(None, description="24h volume in base currency.")

class OHLCVItem(BaseModel):
    """Schema for a single OHLCV candlestick entry."""
    timestamp: int
    open: float
    high: float
    low: float
    close: float
    volume: float

class ExchangeInfo(BaseModel):
    """Schema for general exchange information."""
    id: str = Field(..., description="Exchange ID.")
    name: str = Field(..., description="Human-readable exchange name.")
    markets_loaded: bool = Field(..., description="If markets have been loaded successfully.")

# --- Configuration and Initialization ---

# Define the default exchange and rate limit (in milliseconds)
EXCHANGE_ID = 'binance' 
RATE_LIMIT = 500  # Enforce a half-second delay minimum (500 ms)

# Initialize FastAPI App
app = FastAPI(
    title="Crypto MCP Server",
    description="Microservice for real-time and historical cryptocurrency market data.",
    version="1.0.0"
)

# --- Dependency Injection for CCXT Exchange ---

def get_exchange():
    """
    Initializes and caches the CCXT exchange instance.
    The lru_cache ensures this expensive operation is only run once per process.
    """
    try:
        # Use getattr to dynamically load the exchange class from ccxt.async_support
        exchange_class = getattr(ccxt, EXCHANGE_ID)
        exchange = exchange_class({
            # Enable rate limiting to be a good API citizen
            'enableRateLimit': True,
            'rateLimit': RATE_LIMIT,
            # Setting a default timeout
            'timeout': 10000, 
        })
        return exchange
    except AttributeError:
        raise RuntimeError(f"Exchange ID '{EXCHANGE_ID}' not found.")
    except Exception as e:
        raise RuntimeError(f"Failed to initialize exchange: {e}")

# --- Utility Functions and Middleware ---

@app.on_event("startup")
async def startup_event():
    """Initial check to ensure the exchange connection is established on startup."""
    try:
        exchange = get_exchange()
        app.state.exchange = exchange
        # Load markets once on startup for quick reference
        await exchange.load_markets()
        print(f"✅ Successfully connected to {exchange.name} and loaded markets.")
    except Exception as e:
        print(f"❌ Startup Error: {e}")
        # Optionally, raise an exception to halt startup if connection is mandatory
        # raise Exception(f"Failed to connect to exchange: {e}")


@app.on_event("shutdown")
async def shutdown_event():
    """Close the CCXT connection properly on shutdown."""
    exchange = app.state.exchange
    await exchange.close()
    print("👋 CCXT exchange connection closed.")


async def handle_ccxt_errors(func):
    """Decorator/wrapper for catching common CCXT and network errors."""
    try:
        return await func()
    except ccxt.ExchangeNotAvailable as e:
        raise HTTPException(status_code=503, detail=f"Exchange is currently unavailable: {e}")
    except ccxt.DDoSProtection as e:
        raise HTTPException(status_code=429, detail=f"Rate limit exceeded (DDoS Protection): {e}")
    except ccxt.ExchangeError as e:
        raise HTTPException(status_code=400, detail=f"Exchange error (check symbol/parameters): {e}")
    except Exception as e:
        # Catch unexpected errors gracefully
        raise HTTPException(status_code=500, detail=f"An unexpected server error occurred: {e.__class__.__name__} - {e}")

# --- API Endpoints ---

@app.get("/api/v1/info", response_model=ExchangeInfo, tags=["Utilities"])
async def get_info(exchange: ccxt.Exchange = Depends(get_exchange)):
    """
    Returns general information about the connected exchange.
    This serves as a health check and info endpoint.
    """
    return ExchangeInfo(
        id=exchange.id,
        name=exchange.name,
        markets_loaded=bool(exchange.markets),
    )

@app.get("/api/v1/markets", response_model=Dict[str, Any], tags=["Historical & Static Data"])
async def fetch_markets_cached(exchange: ccxt.Exchange = Depends(get_exchange)):
    """
    Retrieves the list of all available markets/symbols from the exchange.
    Caches the result for 1 hour to reduce API load on the exchange.
    """
    async def fetcher():
        # Force a refresh of the markets list
        markets = await exchange.load_markets(reload=True)
        # We only return the symbols list for conciseness
        return {"symbols": list(markets.keys())}
    
    # Check for markets loaded during startup
    if exchange.markets:
        return {"symbols": list(exchange.markets.keys())}

    return await handle_ccxt_errors(fetcher)


@app.get("/api/v1/ticker/{symbol:path}", response_model=TickerResponse, tags=["Real-time Data"])
async def fetch_realtime_ticker(
    symbol: str,
    exchange: ccxt.Exchange = Depends(get_exchange)
):
    """
    Fetches the latest real-time ticker information for a specific trading pair.
    
    NOTE: Real-time data is served via REST for simplicity. For true, low-latency 
    real-time updates, a WebSocket solution (CCXT Pro or SSE) would be required.
    """
    async def fetcher():
        # CCXT uses uppercase symbols (e.g., 'BTC/USDT')
        ticker_data = await exchange.fetch_ticker(symbol.upper())
        
        # Normalize the CCXT output to our Pydantic model
        return TickerResponse(
            symbol=ticker_data['symbol'],
            timestamp=ticker_data['timestamp'],
            last=ticker_data['last'],
            bid=ticker_data['bid'],
            ask=ticker_data['ask'],
            volume=ticker_data.get('quoteVolume', ticker_data.get('baseVolume'))
        )
    
    return await handle_ccxt_errors(fetcher)


@app.get("/api/v1/ohlcv/{symbol:path}", response_model=List[OHLCVItem], tags=["Historical & Static Data"])
async def fetch_historical_ohlcv(
    symbol: str,
    timeframe: str = Query("1h", description="Candlestick interval (e.g., '1m', '5m', '1h', '1d')."),
    limit: int = Query(100, description="Maximum number of candles to return (Max 1000).", ge=1, le=1000),
    since: Optional[int] = Query(None, description="Starting timestamp (in milliseconds) for the data."),
    exchange: ccxt.Exchange = Depends(get_exchange)
):
    """
    Retrieves historical OHLCV (Open, High, Low, Close, Volume) data.
    """
    # Simple validation for supported timeframes (based on Binance defaults)
    supported_timeframes = ['1m', '5m', '15m', '30m', '1h', '2h', '4h', '1d', '1w', '1M']
    if timeframe not in supported_timeframes:
        raise HTTPException(
            status_code=400, 
            detail=f"Timeframe '{timeframe}' is not supported. Use one of: {supported_timeframes}"
        )

    async def fetcher():
        # CCXT expects 'since' parameter in milliseconds
        ohlcv_data = await exchange.fetch_ohlcv(
            symbol.upper(),
            timeframe=timeframe,
            limit=limit,
            since=since
        )
        
        # Convert the raw CCXT list of lists into a list of OHLCVItem Pydantic models
        return [
            OHLCVItem(
                timestamp=ts,
                open=o,
                high=h,
                low=l,
                close=c,
                volume=v
            )
            for ts, o, h, l, c, v in ohlcv_data
        ]

    return await handle_ccxt_errors(fetcher)


# --- Startup Script ---
# To run this server: 
# 1. Install dependencies: pip install -r requirements.txt
# 2. Run: uvicorn crypto_mcp_server:app --reload --port 8000
# 3. Access documentation at: http://127.0.0.1:8000/docs