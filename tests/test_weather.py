import pytest
import respx
import httpx
from asgi_lifespan import LifespanManager
from pathlib import Path

from app.config import Settings
from app.main import create_app

@pytest.mark.asyncio
async def test_weather_caches_and_stores(tmp_path: Path):
    settings = Settings(
        owm_api_key="test",
        owm_base_url="https://api.openweathermap.org",
        data_dir=tmp_path / "data",
        sqlite_path=tmp_path / "events.db",
        cache_ttl_seconds=300,
        rate_limit_per_minute=0,
    )
    app = create_app(settings)

    geo_url = "https://api.openweathermap.org/geo/1.0/direct"
    weather_url = "https://api.openweathermap.org/data/2.5/weather"

    with respx.mock(assert_all_called=False) as mock:
        mock.get(geo_url).respond(
            200,
            json=[{"name": "Pristina", "lat": 42.6667, "lon": 21.1667, "country": "XK"}],
        )
        mock.get(weather_url).respond(
            200,
            json={"main": {"temp": 10}, "weather": [{"description": "clear"}]},
        )

        async with LifespanManager(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                r1 = await client.get("/weather", params={"city": "Pristina"})
                assert r1.status_code == 200
                body1 = r1.json()
                assert body1["cached"] is False
                assert body1["storage_path"]

                r2 = await client.get("/weather", params={"city": "Pristina"})
                assert r2.status_code == 200
                body2 = r2.json()
                assert body2["cached"] is True
                assert body2["storage_path"] == body1["storage_path"]


@pytest.mark.asyncio
async def test_city_not_found(tmp_path: Path):
    settings = Settings(
        owm_api_key="test",
        owm_base_url="https://api.openweathermap.org",
        data_dir=tmp_path / "data",
        sqlite_path=tmp_path / "events.db",
        rate_limit_per_minute=0,
    )
    app = create_app(settings)

    with respx.mock() as mock:
        mock.get("https://api.openweathermap.org/geo/1.0/direct").respond(200, json=[])

        async with LifespanManager(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                r = await client.get("/weather", params={"city": "NoSuchCity"})
                assert r.status_code == 404