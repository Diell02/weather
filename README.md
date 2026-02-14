# Weather API (FastAPI + OpenWeather)

A small async Weather API built with FastAPI. It fetches data from OpenWeather, stores each response as a JSON file in `/data`, logs events to SQLite, and returns cached results if the last fetch is < 5 minutes old.

## What’s implemented

### Core requirements
- **GET `/weather?city=...`** – current weather for a city
- **Async fetching** using `httpx.AsyncClient`
- **Storage**: each response is stored as `data/{city}_{timestamp}.json`
- **Event logging**: SQLite (`data/events.db`) logs `city_key`, timestamp, and file path
- **5-minute cache**: returns the most recent stored response if it’s still fresh
- **Docker deployment**: `Dockerfile` + `docker-compose.yml`

### Bonuses
- **Unit tests** with `pytest` + `pytest-asyncio` (+ `respx` mocking)
- **CI**: GitHub Actions runs tests on push/PR
- **CD**: GitHub Actions builds & pushes Docker image to GHCR
- **Rate limiting** (optional): simple in-memory per-IP limit
- **Extended API**
  - `GET /weather/batch?city=A&city=B...`
  - `GET /forecast?city=...&days=1..3`

---

## Quick start (Docker)

1. Create an env file:

```bash
cp .env.example .env
# edit .env and set OWM_API_KEY
```

2. Run:
```bash
docker compose up --build
```
3. Try:

- API docs: http://localhost:8000/docs

- Weather: http://localhost:8000/weather?city=London
- http://localhost:8000/weather?city=Pristina&units=metric - You can specify units (default: metric) {metric, standard, imperial}

- Weather Batch: http://localhost:8000/weather/batch?city=London&city=Berlin&city=Pristina

- Forecast: http://localhost:8000/forecast?city=Pristina&days=3&units=metric

- Data is persisted to ./data on your machine (mounted as /data in the container).

---
Local Run Setup Python
```bash
python -m venv venv

venv\Scripts\activate

pip install -r requirements.txt

cp .env.example .env
# edit .env and set OWM_API_KEY

uvicorn app.main:create_app --factory --reload --host 0.0.0.0 --port 8000
```