"""API contract v0.1.0. Mirror of frontend/src/types/api.ts. Change both or neither."""
from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

CONTRACT_VERSION = "0.1.0"

RiskLevel = Literal["LOW", "MODERATE", "HIGH", "CRITICAL"]
DataMode = Literal["live", "cached"]
HazardKey = Literal["flood_nowcast", "landslide_72h"]
Priority = Literal["INFO", "ADVISORY", "WARNING", "EMERGENCY"]


def risk_level(score: float) -> RiskLevel:
    if score >= 0.75:
        return "CRITICAL"
    if score >= 0.50:
        return "HIGH"
    if score >= 0.25:
        return "MODERATE"
    return "LOW"


# ---------- static plant metadata (data/plants_nepal.json) ----------
class Plant(BaseModel):
    id: str
    name: str
    capacity_mw: float
    type: Literal["ROR", "PROR", "STORAGE"]
    status: Literal["operational", "under_construction", "unknown"]
    river: str
    basin: Literal["Koshi", "Gandaki", "Bagmati", "Karnali", "Mahakali"]
    district: str
    lat: float
    lon: float
    coord_point: str
    coord_confidence: Literal["high", "medium", "low"]
    coord_source: str
    elevation_m: float
    slope_deg: float
    relief_1km_m: float
    glof_exposed: Optional[bool] = None
    notes: str = ""
    glofas_lat: Optional[float] = None
    glofas_lon: Optional[float] = None
    glofas_median_m3s: Optional[float] = None


# ---------- risk ----------
class HazardScore(BaseModel):
    score: float = Field(ge=0.0, le=1.0)
    level: RiskLevel
    horizon: Literal["1-6h", "24-72h"]


class Risks(BaseModel):
    flood_nowcast: HazardScore
    landslide_72h: HazardScore
    overall_level: RiskLevel  # max of the two


class Conditions(BaseModel):
    observed_at: datetime
    precip_1h_mm: float
    precip_24h_mm: float
    precip_72h_mm: float
    soil_moisture_0_7cm: float
    discharge_m3s: float
    discharge_change_1d_pct: float


# ---------- GET /api/plants ----------
class PlantSummary(Plant):
    current: Conditions
    risks: Risks


class PlantsResponse(BaseModel):
    contract_version: str = CONTRACT_VERSION
    generated_at: datetime
    data_mode: DataMode
    replay_as_of: Optional[datetime] = None  # set when serving the cached replay
    plants: list[PlantSummary]


# ---------- GET /api/plants/{plant_id}/history?hours=72 ----------
class HistoryPoint(BaseModel):
    t: datetime
    precip_mm: float
    discharge_m3s: float
    soil_moisture_0_7cm: float


class HistoryResponse(BaseModel):
    plant_id: str
    data_mode: DataMode
    points: list[HistoryPoint]  # oldest first, hourly


# ---------- POST /api/predict ----------
class Shocks(BaseModel):
    rainfall_multiplier: float = Field(1.0, ge=0.0, le=5.0)
    discharge_spike_pct: float = Field(0.0, ge=0.0, le=500.0)
    soil_moisture_override: Optional[float] = Field(None, ge=0.0, le=0.6)


class PredictRequest(BaseModel):
    plant_id: str
    shocks: Shocks = Shocks()


class Driver(BaseModel):
    feature: str          # key from contracts/features.json
    label: str            # human label from contracts/features.json
    value: float          # feature value AFTER shocks
    unit: str
    shap: float           # signed contribution
    direction: Literal["up", "down"]


class OperatorAction(BaseModel):
    code: str             # e.g. "SPILLWAY_PREOPEN"
    hazard: HazardKey
    priority: Priority
    title_en: str
    title_ne: Optional[str] = None   # Member 3 fills
    detail_en: str
    detail_ne: Optional[str] = None


class PredictResponse(BaseModel):
    contract_version: str = CONTRACT_VERSION
    plant_id: str
    generated_at: datetime
    data_mode: DataMode
    shocks_applied: Shocks
    features: dict[str, float]        # full vector after shocks, keyed by feature name
    baseline: Risks                   # no shocks
    simulated: Risks                  # with shocks (== baseline when shocks are default)
    drivers: dict[HazardKey, list[Driver]]  # top 3 per hazard, sorted by |shap| desc
    actions: list[OperatorAction]     # sorted EMERGENCY -> INFO


class ErrorResponse(BaseModel):
    detail: str
    code: Literal["PLANT_NOT_FOUND", "MODEL_UNAVAILABLE", "UPSTREAM_TIMEOUT", "BAD_REQUEST"]
