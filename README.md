# Crypto MCP Server

A FastAPI-based microservice for fetching real-time and historical cryptocurrency market data using CCXT library.

## Features

- **Real-time Ticker Data**: Fetch latest price information for trading pairs
- **Historical OHLCV Data**: Retrieve candlestick data with customizable timeframes
- **Exchange Information**: Get details about connected exchanges
- **Market Lists**: Fetch available trading pairs
- **Error Handling**: Comprehensive error handling for exchange issues and rate limits

## Setup

### Prerequisites

- Python 3.8+
- pip

### Installation

1. Clone the repository:
```bash
git clone <repository-url>
cd crypto-mcp-server
```

2. Install dependencies:
```bash
pip install fastapi uvicorn ccxt pydantic pytest httpx
```

### Running the Server

Start the server with:
```bash
uvicorn crypto_mcp_server:app --reload --port 8000
```

The API documentation will be available at: http://127.0.0.1:8000/docs

## API Endpoints

### GET /api/v1/info
Returns information about the connected exchange.

### GET /api/v1/markets
Returns list of available trading pairs.

### GET /api/v1/ticker/{symbol}
Fetches real-time ticker data for a symbol (e.g., BTC/USDT).

### GET /api/v1/ohlcv/{symbol}
Fetches historical OHLCV data with optional parameters:
- `timeframe`: Candlestick interval (1m, 5m, 15m, 30m, 1h, 2h, 4h, 1d, 1w, 1M)
- `limit`: Number of candles (1-1000, default 100)
- `since`: Start timestamp in milliseconds

## Testing

Run tests with:
```bash
pytest
```

## Configuration

The server is configured to use Binance exchange by default. To change the exchange, modify `EXCHANGE_ID` in `crypto_mcp_server.py`.

## Approach

This implementation uses:
- **FastAPI**: For building the REST API with automatic OpenAPI documentation
- **CCXT**: For unified access to cryptocurrency exchanges
- **Pydantic**: For data validation and serialization
- **Async/Await**: For non-blocking I/O operations
- **Dependency Injection**: For managing exchange connections

## Assumptions

- Default exchange is Binance (can be changed in code)
- Rate limiting is enabled to be a good API citizen
- Startup loads markets for faster subsequent requests
- Symbols are case-insensitive (converted to uppercase internally)
- Error responses follow HTTP status codes with descriptive messages

## Architecture

- `crypto_mcp_server.py`: Main FastAPI application with endpoints
- `test_server.py`: Comprehensive test suite with mocking
- Uses dependency injection for exchange management
- Async error handling wrapper for CCXT operations
- Startup/shutdown events for proper connection management
