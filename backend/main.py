"""Nepal Hydro Sentinel API (contract v0.1.0).

Run from the project root (the folder that holds backend/, ml/, data/):
    pip install -r requirements.txt
    uvicorn backend.main:app --port 8000
Then open http://localhost:8000 . The dashboard is served from frontend/mockup/sentinel.html.

Modes
  live    Open-Meteo forecast API (hourly rain, soil moisture, temperature; past 14 days) + GloFAS discharge,
          fetched for all 15 plants, scored by the same models. Cached for SENTINEL_LIVE_TTL_MIN minutes (default 30).
  replay  The 27 Sep 2024 snapshot in ml/artifacts/ (works with no internet).
If live data can't be fetched, /api/plants and /api/predict fall back to the replay and say data_mode="cached".
/api/bundle?mode=live returns 503 instead, so the dashboard can tell the user and stay on the replay.
"""
import logging
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "ml"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from fastapi import FastAPI, Query, Request  # noqa: E402
from fastapi.exceptions import RequestValidationError  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse, Response  # noqa: E402

import live as L  # noqa: E402  (ml/live.py)
from inference import Engine  # noqa: E402
from backend.actions import actions_for  # noqa: E402
from backend.schemas import (CONTRACT_VERSION, HistoryResponse, PlantsResponse, PredictRequest,  # noqa: E402
                             PredictResponse)

log = logging.getLogger("sentinel")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

TTL_S = float(os.getenv("SENTINEL_LIVE_TTL_MIN", "30")) * 60
WORKERS = int(os.getenv("SENTINEL_FETCH_WORKERS", "4"))
DASHBOARD = ROOT / "frontend/mockup/sentinel.html"
Mode = Literal["live", "replay"]

ENG = Engine()
import json  # noqa: E402
PLANTS = json.loads((ROOT / "data/plants_nepal.json").read_text(encoding="utf-8"))["plants"]
META = {p["id"]: p for p in PLANTS}
REPLAY, REPLAY_AS_OF = L.replay_snapshots()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class LiveUnavailable(Exception):
    pass


class LiveCache:
    """One live snapshot per plant, refreshed at most every TTL_S. Thread-safe."""

    def __init__(self):
        self.lock = threading.Lock()
        self.snaps: dict | None = None
        self.fetched_at = 0.0
        self.errors: dict = {}
        self.stale: set = set()
        self.bundle: bytes | None = None  # pre-encoded JSON (FastAPI's encoder is slow on the 400 KB grid)

    def fresh(self) -> bool:
        return self.snaps is not None and time.time() - self.fetched_at < TTL_S

    def get(self, force: bool = False) -> dict:
        with self.lock:
            if self.fresh() and not force:
                return self.snaps
            t0 = time.time()

            def one(p):
                try:
                    return p["id"], L.live_snapshot(p, ENG.p95[p["id"]]), None
                except Exception as e:  # network, rate limit, missing data
                    return p["id"], None, f"{type(e).__name__}: {e}"

            snaps, errs = {}, {}
            with ThreadPoolExecutor(WORKERS) as ex:
                for pid, sn, err in ex.map(one, PLANTS):
                    if sn:
                        snaps[pid] = sn
                    else:
                        errs[pid] = err
            stale = set()
            for pid in list(errs):  # keep the last good snapshot for a plant that failed this round
                if self.snaps and pid in self.snaps:
                    snaps[pid] = self.snaps[pid]
                    stale.add(pid)
            missing = [pid for pid in errs if pid not in snaps]
            self.errors = errs
            if missing:
                log.warning("live fetch failed for %s: %s", missing, [errs[m] for m in missing][:3])
                raise LiveUnavailable(f"Live data unavailable for {len(missing)} of {len(PLANTS)} plants "
                                      f"({', '.join(missing[:5])}). First error: {errs[missing[0]]}")
            self.snaps, self.fetched_at, self.stale, self.bundle = snaps, time.time(), stale, None
            log.info("live snapshot for %d plants in %.1fs (%d stale)", len(snaps), time.time() - t0, len(stale))
            return snaps


LIVE = LiveCache()
_replay_bundle: bytes | None = None


def snapshots(mode: Mode) -> tuple[dict, str, str]:
    """(snapshots, as_of, data_mode). Live failures fall back to the replay, per the contract."""
    if mode == "live":
        try:
            s = LIVE.get()
            return s, max(v["observed_at"] for v in s.values()), "live"
        except LiveUnavailable as e:
            log.warning("falling back to replay: %s", e)
    return REPLAY, REPLAY_AS_OF, "cached"


def build_bundle(snaps: dict, as_of: str, data_mode: str, mode: Mode) -> dict:
    """Everything the dashboard swaps in when it changes mode (same shape as frontend/mockup/data.json)."""
    F = {pid: s["features"] for pid, s in snaps.items()}
    return {
        "contract_version": CONTRACT_VERSION, "model_version": ENG.version, "generated_at": now_iso(),
        "mode": mode, "data_mode": data_mode, "as_of": as_of,
        "axes": {"rain": L.RAIN, "spike": L.SPIKE, "soil": L.SOIL},
        "plants": [{**META[pid], "current": L.conditions(F[pid], snaps[pid]["observed_at"]), "risks": ENG.score(F[pid])}
                   for pid in META if pid in F],
        "baseFeatures": {pid: L.base_features(f) for pid, f in F.items()},
        "history": {pid: s["history"] for pid, s in snaps.items()},
        "grid": L.build_grid(ENG, F),
        "stale_plants": sorted(LIVE.stale) if mode == "live" else [],
        "source": ("Open-Meteo forecast API (weather-model analysis for past hours) + GloFAS v4 river discharge"
                   if mode == "live" else "Replay of 27 Sep 2024 from ERA5 reanalysis + GloFAS"),
    }


def _encode(obj) -> bytes:
    return json.dumps(obj, separators=(",", ":"), allow_nan=False).encode()


def err(status: int, code: str, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"detail": detail, "code": code})


@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.getenv("SENTINEL_WARM", "1") != "0":  # keep live data pre-built in the background; startup stays instant
        threading.Thread(target=_keep_warm, daemon=True).start()
    yield


def _keep_warm():
    """Pre-build the replay bundle once, then refresh the live bundle every TTL, so the Live button answers at once."""
    global _replay_bundle
    try:
        if _replay_bundle is None:
            _replay_bundle = _encode(build_bundle(REPLAY, REPLAY_AS_OF, "cached", "replay"))
    except Exception as e:
        log.warning("replay bundle build failed: %s", e)
    while True:
        try:
            snaps = LIVE.get(force=LIVE.snaps is not None)
            if LIVE.bundle is None:
                LIVE.bundle = _encode(build_bundle(snaps, max(v["observed_at"] for v in snaps.values()), "live", "live"))
            log.info("live bundle ready")
            time.sleep(TTL_S)
        except Exception as e:
            log.warning("live warm-up failed, retrying in 2 min (replay still works): %s", e)
            time.sleep(120)


app = FastAPI(title="Nepal Hydro Sentinel API", version=CONTRACT_VERSION, lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.exception_handler(RequestValidationError)
async def _bad_request(_: Request, e: RequestValidationError):
    return err(422, "BAD_REQUEST", str(e.errors()[:3]))


@app.get("/")
def dashboard():
    if not DASHBOARD.exists():
        return err(404, "BAD_REQUEST", "frontend/mockup/sentinel.html not found. Run: python frontend/mockup/build.py")
    return FileResponse(DASHBOARD, media_type="text/html")


@app.get("/api/health")
def health():
    return {"status": "ok", "contract_version": CONTRACT_VERSION, "model_version": ENG.version,
            "data_mode": "live" if LIVE.fresh() else "cached",
            "live": {"ready": LIVE.snaps is not None,
                     "fetched_at": datetime.fromtimestamp(LIVE.fetched_at, timezone.utc).isoformat() if LIVE.snaps else None,
                     "ttl_min": TTL_S / 60, "stale_plants": sorted(LIVE.stale), "errors": LIVE.errors},
            "replay_as_of": REPLAY_AS_OF, "plants": len(PLANTS)}


@app.get("/api/plants", response_model=PlantsResponse)
def plants(mode: Mode = "live"):
    snaps, as_of, dm = snapshots(mode)
    return {"generated_at": now_iso(), "data_mode": dm, "replay_as_of": as_of if dm == "cached" else None,
            "plants": [{**META[pid], "current": L.conditions(s["features"], s["observed_at"]),
                        "risks": ENG.score(s["features"])} for pid, s in snaps.items()]}


@app.get("/api/plants/{plant_id}/history", response_model=HistoryResponse)
def history(plant_id: str, hours: int = Query(72, ge=1, le=336), mode: Mode = "live"):
    if plant_id not in META:
        return err(404, "PLANT_NOT_FOUND", f"unknown plant_id {plant_id!r}")
    snaps, _, dm = snapshots(mode)
    return {"plant_id": plant_id, "data_mode": dm, "points": snaps[plant_id]["history"][-hours:]}


@app.post("/api/predict", response_model=PredictResponse)
def predict(req: PredictRequest, mode: Mode = "live"):
    if req.plant_id not in META:
        return err(404, "PLANT_NOT_FOUND", f"unknown plant_id {req.plant_id!r}")
    snaps, _, dm = snapshots(mode)
    r = ENG.predict(req.plant_id, snaps[req.plant_id]["features"], req.shocks.model_dump())
    return {**r, "plant_id": req.plant_id, "generated_at": now_iso(), "data_mode": dm,
            "actions": actions_for(r["simulated"])}


@app.get("/api/bundle")
def bundle(mode: Mode = "live", refresh: bool = False):
    """Dashboard data for one mode. Live: 503 with a reason when live data can't be fetched."""
    global _replay_bundle
    if mode == "replay":
        if _replay_bundle is None:
            _replay_bundle = _encode(build_bundle(REPLAY, REPLAY_AS_OF, "cached", "replay"))
        return Response(_replay_bundle, media_type="application/json")
    try:
        snaps = LIVE.get(force=refresh)
    except LiveUnavailable as e:
        return err(503, "UPSTREAM_TIMEOUT", str(e))
    if LIVE.bundle is None:
        LIVE.bundle = _encode(build_bundle(snaps, max(v["observed_at"] for v in snaps.values()), "live", "live"))
    return Response(LIVE.bundle, media_type="application/json")


@app.post("/api/live/refresh")
def live_refresh():
    try:
        LIVE.get(force=True)
    except LiveUnavailable as e:
        return err(503, "UPSTREAM_TIMEOUT", str(e))
    return health()


# ---------- real alert delivery (Dispatch agent "Approve & send") ----------
from pydantic import BaseModel, Field  # noqa: E402
from backend import notify  # noqa: E402


class DispatchRequest(BaseModel):
    plant_id: str = Field(..., max_length=40)
    level: str = Field("HIGH", max_length=10)
    text: str = Field(..., min_length=5, max_length=600)
    to: list[str] = Field(default_factory=list, max_length=3)


@app.get("/api/dispatch/status")
def dispatch_status():
    return notify.status()


@app.post("/api/dispatch/send")
def dispatch_send(req: DispatchRequest):
    try:
        return notify.send(req.text, key=req.plant_id, extra_to=req.to or None)
    except notify.SendError as e:
        return err(400, "SEND_FAILED", str(e))
