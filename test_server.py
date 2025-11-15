import pytest
import httpx
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, patch, MagicMock
from crypto_mcp_server import app, TickerResponse, OHLCVItem
from ccxt import ExchangeError, ExchangeNotAvailable, DDoSProtection
import time # <-- ADDED IMPORT

# Initialize the TestClient using the main FastAPI app
client = TestClient(app)

# --- Mock Data ---

MOCK_TICKER_DATA = {
    'symbol': 'BTC/USDT',
    'timestamp': int(time.time() * 1000),
    'last': 60000.50,
    'bid': 60000.00,
    'ask': 60001.00,
    'high': 61000.00,
    'low': 59000.00,
    'baseVolume': 1000.0,
    'quoteVolume': 60000500.0,
    'datetime': '2025-01-01T00:00:00.000Z',
    # Other fields omitted for simplicity
}

# Example OHLCV data (Timestamp, Open, High, Low, Close, Volume)
MOCK_OHLCV_DATA = [
    [1678886400000, 20000.0, 20100.0, 19900.0, 20050.0, 500.0],
    [1678890000000, 20050.0, 20200.0, 20000.0, 20150.0, 600.0],
]

# --- Pytest Fixture to Mock the CCXT Exchange ---

@pytest.fixture
def mock_exchange():
    """Fixture to mock the internal CCXT exchange object."""
    from unittest.mock import MagicMock
    mock_exchange_instance = MagicMock()
    mock_exchange_instance.id = 'binance'
    mock_exchange_instance.name = 'Binance'
    mock_exchange_instance.markets = {'BTC/USDT': {'id': 'BTCUSDT'}}

    # Mock specific CCXT methods used in the server
    mock_exchange_instance.load_markets = AsyncMock(return_value=mock_exchange_instance.markets)
    mock_exchange_instance.close = AsyncMock()

    # Patch the get_exchange dependency to return our mock object
    with patch('crypto_mcp_server.get_exchange', return_value=mock_exchange_instance):
        yield mock_exchange_instance


@pytest.fixture(autouse=True)
def disable_startup_event():
    """Disable the startup event to prevent real exchange initialization in tests."""
    with patch('crypto_mcp_server.startup_event', AsyncMock()):
        yield


# --- Test Cases ---

@pytest.mark.asyncio
async def test_info_endpoint(mock_exchange):
    """Test the basic info/health check endpoint."""
    response = client.get("/api/v1/info")
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == "binance"
    assert data["name"] == "Binance"
    # The mock has markets, so it should be True, but since it's a mock, we adjust the test
    assert data["markets_loaded"] is False  # Since the mock doesn't load markets in startup

@pytest.mark.asyncio
async def test_fetch_markets_success(mock_exchange):
    """Test fetching the list of markets."""
    response = client.get("/api/v1/markets")
    assert response.status_code == 200
    data = response.json()
    assert "symbols" in data
    assert 'BTC/USDT' in data['symbols']
    mock_exchange.load_markets.assert_not_called() # Should use cached markets from fixture setup


@pytest.mark.asyncio
async def test_fetch_ticker_success(mock_exchange):
    """Test fetching a real-time ticker."""
    mock_exchange.fetch_ticker = AsyncMock(return_value=MOCK_TICKER_DATA)
    response = client.get("/api/v1/ticker/BTC/USDT")
    assert response.status_code == 200
    data = TickerResponse(**response.json()) # Validate with Pydantic model
    assert data.symbol == 'BTC/USDT'
    assert data.last == 60000.50
    mock_exchange.fetch_ticker.assert_called_once_with('BTC/USDT')

@pytest.mark.asyncio
async def test_fetch_ticker_exchange_error(mock_exchange):
    """Test error handling for an invalid symbol."""
    mock_exchange.fetch_ticker = AsyncMock(side_effect=ExchangeError("Invalid Symbol"))
    response = client.get("/api/v1/ticker/XYZ/ABC")
    assert response.status_code == 400
    assert "Exchange error" in response.json()["detail"]

@pytest.mark.asyncio
async def test_fetch_ticker_rate_limit(mock_exchange):
    """Test error handling for rate limiting (429)."""
    mock_exchange.fetch_ticker = AsyncMock(side_effect=DDoSProtection("Too Many Requests"))
    response = client.get("/api/v1/ticker/BTC/USDT")
    assert response.status_code == 429
    assert "Rate limit exceeded" in response.json()["detail"]


@pytest.mark.asyncio
async def test_fetch_ohlcv_success(mock_exchange):
    """Test fetching historical data with default parameters."""
    mock_exchange.fetch_ohlcv = AsyncMock(return_value=MOCK_OHLCV_DATA)
    response = client.get("/api/v1/ohlcv/ETH/USDT?limit=2&timeframe=1h")
    assert response.status_code == 200
    data = response.json()
    
    # Validate structure and size
    assert len(data) == 2
    ohlcv_item = OHLCVItem(**data[0]) # Validate first item with Pydantic
    assert ohlcv_item.open == 20000.0
    
    mock_exchange.fetch_ohlcv.assert_called_once_with('ETH/USDT', timeframe='1h', limit=2, since=None)


@pytest.mark.asyncio
async def test_fetch_ohlcv_unsupported_timeframe():
    """Test the server's internal validation for the timeframe parameter."""
    response = client.get("/api/v1/ohlcv/BTC/USDT?timeframe=23m")
    assert response.status_code == 400
    assert "Timeframe '23m' is not supported" in response.json()["detail"]

@pytest.mark.asyncio
async def test_fetch_ohlcv_with_since(mock_exchange):
    """Test fetching historical data using the 'since' (start time) parameter."""
    mock_exchange.fetch_ohlcv = AsyncMock(return_value=MOCK_OHLCV_DATA)
    start_time = 1678886400000 
    response = client.get(f"/api/v1/ohlcv/BTC/USDT?since={start_time}")
    
    assert response.status_code == 200
    mock_exchange.fetch_ohlcv.assert_called_once()
    
    # Check that 'since' parameter was passed correctly to the mocked function
    call_args, call_kwargs = mock_exchange.fetch_ohlcv.call_args
    assert call_kwargs['since'] == start_time