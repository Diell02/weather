from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone, timedelta

import httpx
from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse

from .config import Settings
from .models import Units, WeatherEnvelope, ForecastEnvelope, ForecastDay, BatchWeatherResponse, CityError
from .openweather import CityNotFound, OpenWeatherClient, UpstreamWeatherError
from .rate_limit import RateLimitMiddleware
from .storage import LocalFileStore, SQLiteEventLog, StorageError, CachedFileMissing

from collections import defaultdict

def _now_utc() -> datetime:
    return datetime.now(timezone.utc)

def _now_unix() -> int:
    return int(_now_utc().timestamp())

def _city_key(city: str, units: Units) -> str:
    return f"{city.strip().lower()}|{units}"

class CityLockManager:
    def __init__(self) -> None:
        self._guard = asyncio.Lock()
        self._locks: dict[str, asyncio.Lock] = {}

    async def lock_for(self, key: str) -> asyncio.Lock:
        async with self._guard:
            if key not in self._locks:
                self._locks[key] = asyncio.Lock()
            return self._locks[key]

def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    file_store = LocalFileStore(settings.data_dir)
    event_log = SQLiteEventLog(settings.sqlite_path)
    ow = OpenWeatherClient(settings.owm_api_key, settings.owm_base_url)
    locks = CityLockManager()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        await event_log.init()

        async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
            app.state.http = client
            yield

    app = FastAPI(
        title="Weather API",
        version="1.0.0",
        description="Async weather API with local storage + SQLite event log + 5-minute cache.",
        lifespan=lifespan,
    )

    if settings.rate_limit_per_minute > 0:
        app.add_middleware(RateLimitMiddleware, limit=settings.rate_limit_per_minute)

    @app.exception_handler(CityNotFound)
    async def _city_not_found(_: Request, exc: CityNotFound):
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(UpstreamWeatherError)
    async def _upstream(_: Request, exc: UpstreamWeatherError):
        code = exc.status_code or 502
        return JSONResponse(status_code=code, content={"detail": str(exc)})

    @app.exception_handler(StorageError)
    async def _storage(_: Request, exc: StorageError):
        return JSONResponse(status_code=500, content={"detail": str(exc)})

    @app.get(
        "/weather",
        response_model=WeatherEnvelope,
        tags=["weather"],
        summary="Fetch current weather for a city",
        description="Returns cached data if available and <5 minutes old; otherwise fetches from OpenWeather and stores a JSON file in /data and logs to SQLite.",
    )
    async def get_weather(
        request: Request,
        city: str = Query(..., min_length=1, description="City name (e.g., 'Pristina')"),
        units: Units = Query("metric", description="standard | metric | imperial"),
    ):
        key = _city_key(city, units)
        now_unix = _now_unix()

        latest = await event_log.latest(key)
        if latest and (now_unix - latest.ts_unix) < settings.cache_ttl_seconds:
            try:
                cached_payload = await file_store.read_json(latest.file_path)
            except CachedFileMissing:
                pass
            else:
                cached_payload["storage_path"] = latest.file_path
                cached_payload["cached"] = True
                cached_payload["cache_age_seconds"] = now_unix - latest.ts_unix
                return cached_payload

        lock = await locks.lock_for(key)
        async with lock:
            latest = await event_log.latest(key)
            now_unix = _now_unix()
            if latest and (now_unix - latest.ts_unix) < settings.cache_ttl_seconds:
                try:
                    cached_payload = await file_store.read_json(latest.file_path)
                except CachedFileMissing:
                    pass
                else:
                    cached_payload["storage_path"] = latest.file_path
                    cached_payload["cached"] = True
                    cached_payload["cache_age_seconds"] = now_unix - latest.ts_unix
                    return cached_payload

            client: httpx.AsyncClient = request.app.state.http
            geo = await ow.geocode(city, client=client)
            raw = await ow.current_weather(geo.lat, geo.lon, units=units, client=client)

            fetched_at = _now_utc()
            envelope = WeatherEnvelope(
                city_query=city,
                resolved_name=geo.name,
                country=geo.country,
                state=geo.state,
                lat=geo.lat,
                lon=geo.lon,
                units=units,
                fetched_at_utc=fetched_at,
                cached=False,
                storage_path=None,
                raw=raw,
            ).model_dump(mode="json")

            path = await file_store.save_json(city=city, dt_utc=fetched_at, payload=envelope)
            envelope["storage_path"] = str(path)

            await event_log.log_event(
                city_key=key,
                ts_unix=int(fetched_at.timestamp()),
                ts_iso=fetched_at.isoformat(),
                file_path=str(path),
            )

            return envelope
    
    @app.get(
        "/weather/batch",
        response_model=BatchWeatherResponse,
        tags=["weather"],
        summary="Fetch current weather for multiple cities",
        description="Call with repeated ?city=... query params. Returns results + per-city errors.",
    )
    async def get_weather_batch(
        request: Request,
        cities: list[str] = Query(..., alias="city", min_length=1),
        units: Units = Query("metric"),
    ):

        tasks = [get_weather(request=request, city=c, units=units) for c in cities]
        outcomes = await asyncio.gather(*tasks, return_exceptions=True)

        results = []
        errors = []
        for city, out in zip(cities, outcomes):
            if isinstance(out, Exception):
                status = 500
                detail = str(out)

                if isinstance(out, CityNotFound):
                    status = 404
                elif isinstance(out, UpstreamWeatherError) and getattr(out, "status_code", None):
                    status = out.status_code

                errors.append(CityError(city=city, status_code=status, detail=detail))
            else:
                results.append(out)

        return BatchWeatherResponse(results=results, errors=errors)

    @app.get(
        "/forecast",
        response_model=ForecastEnvelope,
        tags=["weather"],
        summary="Fetch 3-day forecast for a city",
    )
    async def get_forecast(
        request: Request,
        city: str = Query(..., min_length=1),
        days: int = Query(3, ge=1, le=3),
        units: Units = Query("metric"),
    ):
        key = f"forecast|{city.strip().lower()}|{units}|{days}"
        now_unix = _now_unix()

        latest = await event_log.latest(key)
        if latest and (now_unix - latest.ts_unix) < settings.cache_ttl_seconds:
            try:
                cached_payload = await file_store.read_json(latest.file_path)
            except CachedFileMissing:
                pass
            else:
                cached_payload["cached"] = True
                cached_payload["cache_age_seconds"] = now_unix - latest.ts_unix
                cached_payload["storage_path"] = latest.file_path
                return cached_payload

        lock = await locks.lock_for(key)
        async with lock:
            latest = await event_log.latest(key)
            now_unix = _now_unix()
            if latest and (now_unix - latest.ts_unix) < settings.cache_ttl_seconds:
                try:
                    cached_payload = await file_store.read_json(latest.file_path)
                except CachedFileMissing:
                    pass
                else:
                    cached_payload["cached"] = True
                    cached_payload["cache_age_seconds"] = now_unix - latest.ts_unix
                    cached_payload["storage_path"] = latest.file_path
                    return cached_payload

            client: httpx.AsyncClient = request.app.state.http
            geo = await ow.geocode(city, client=client)
            raw = await ow.forecast_5day(geo.lat, geo.lon, units=units, client=client)

            tz_offset = int(raw.get("city", {}).get("timezone", 0))
            items = raw.get("list", [])

            by_date = defaultdict(list)
            for it in items:
                dt_local = datetime.fromtimestamp(int(it["dt"]) + tz_offset, tz=timezone.utc)
                by_date[str(dt_local.date())].append((dt_local, it))

            today_local = datetime.fromtimestamp(_now_unix() + tz_offset, tz=timezone.utc).date()
            wanted_dates = []
            d = today_local
            while len(wanted_dates) < days:
                sd = str(d)
                if sd in by_date:
                    wanted_dates.append(sd)
                d = d + timedelta(days=1)

            daily = []
            for sd in wanted_dates:
                entries = by_date[sd]

                temps_min = [float(x[1]["main"].get("temp_min", x[1]["main"]["temp"])) for x in entries]
                temps_max = [float(x[1]["main"].get("temp_max", x[1]["main"]["temp"])) for x in entries]

                target_hour = 12
                rep = min(entries, key=lambda x: abs(x[0].hour - target_hour))[1]
                w = (rep.get("weather") or [{}])[0]
                daily.append(
                    ForecastDay(
                        date=sd,
                        temp_min=min(temps_min),
                        temp_max=max(temps_max),
                        description=w.get("description", "n/a"),
                        icon=w.get("icon"),
                    )
                )

            fetched_at = _now_utc()
            envelope = ForecastEnvelope(
                city_query=city,
                resolved_name=geo.name,
                country=geo.country,
                state=geo.state,
                lat=geo.lat,
                lon=geo.lon,
                units=units,
                days=days,
                fetched_at_utc=fetched_at,
                cached=False,
                storage_path=None,
                daily=daily,
                raw=raw,
            ).model_dump(mode="json")

            path = await file_store.save_json(city=f"forecast_{city}", dt_utc=fetched_at, payload=envelope)
            envelope["storage_path"] = str(path)

            await event_log.log_event(
                city_key=key,
                ts_unix=int(fetched_at.timestamp()),
                ts_iso=fetched_at.isoformat(),
                file_path=str(path),
            )

            return envelope

    return app