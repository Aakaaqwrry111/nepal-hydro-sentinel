// API contract v0.1.0. Mirror of backend/schemas.py. Change both or neither.
export const CONTRACT_VERSION = "0.1.0";

export type RiskLevel = "LOW" | "MODERATE" | "HIGH" | "CRITICAL";
export type DataMode = "live" | "cached";
export type HazardKey = "flood_nowcast" | "landslide_72h";
export type Priority = "INFO" | "ADVISORY" | "WARNING" | "EMERGENCY";

export const RISK_COLORS: Record<RiskLevel, string> = {
  LOW: "#16a34a",
  MODERATE: "#eab308",
  HIGH: "#f97316",
  CRITICAL: "#dc2626",
};

export function riskLevel(score: number): RiskLevel {
  if (score >= 0.75) return "CRITICAL";
  if (score >= 0.5) return "HIGH";
  if (score >= 0.25) return "MODERATE";
  return "LOW";
}

export interface Plant {
  id: string;
  name: string;
  capacity_mw: number;
  type: "ROR" | "PROR" | "STORAGE";
  status: "operational" | "under_construction" | "unknown";
  river: string;
  basin: "Koshi" | "Gandaki" | "Bagmati" | "Karnali" | "Mahakali";
  district: string;
  lat: number;
  lon: number;
  coord_point: string;
  coord_confidence: "high" | "medium" | "low";
  coord_source: string;
  elevation_m: number;
  slope_deg: number;
  relief_1km_m: number;
  glof_exposed: boolean | null;
  notes: string;
  glofas_lat?: number | null;
  glofas_lon?: number | null;
  glofas_median_m3s?: number | null;
}

export interface HazardScore {
  score: number; // 0..1
  level: RiskLevel;
  horizon: "1-6h" | "24-72h";
}

export interface Risks {
  flood_nowcast: HazardScore;
  landslide_72h: HazardScore;
  overall_level: RiskLevel;
}

export interface Conditions {
  observed_at: string; // ISO 8601 UTC
  precip_1h_mm: number;
  precip_24h_mm: number;
  precip_72h_mm: number;
  soil_moisture_0_7cm: number;
  discharge_m3s: number;
  discharge_change_1d_pct: number;
}

// GET /api/plants
export interface PlantSummary extends Plant {
  current: Conditions;
  risks: Risks;
}
export interface PlantsResponse {
  contract_version: string;
  generated_at: string;
  data_mode: DataMode;
  replay_as_of?: string | null;
  plants: PlantSummary[];
}

// GET /api/plants/{plant_id}/history?hours=72
export interface HistoryPoint {
  t: string;
  precip_mm: number;
  discharge_m3s: number;
  soil_moisture_0_7cm: number;
}
export interface HistoryResponse {
  plant_id: string;
  data_mode: DataMode;
  points: HistoryPoint[];
}

// POST /api/predict
export interface Shocks {
  rainfall_multiplier: number; // 0..5, default 1
  discharge_spike_pct: number; // 0..500, default 0
  soil_moisture_override: number | null; // 0..0.6 or null
}
export const DEFAULT_SHOCKS: Shocks = {
  rainfall_multiplier: 1,
  discharge_spike_pct: 0,
  soil_moisture_override: null,
};

export interface PredictRequest {
  plant_id: string;
  shocks?: Partial<Shocks>;
}

export interface Driver {
  feature: string;
  label: string;
  value: number;
  unit: string;
  shap: number;
  direction: "up" | "down";
}

export interface OperatorAction {
  code: string;
  hazard: HazardKey;
  priority: Priority;
  title_en: string;
  title_ne: string | null;
  detail_en: string;
  detail_ne: string | null;
}

export interface PredictResponse {
  contract_version: string;
  plant_id: string;
  generated_at: string;
  data_mode: DataMode;
  shocks_applied: Shocks;
  features: Record<string, number>;
  baseline: Risks;
  simulated: Risks;
  drivers: Record<HazardKey, Driver[]>;
  actions: OperatorAction[];
}

export interface ErrorResponse {
  detail: string;
  code: "PLANT_NOT_FOUND" | "MODEL_UNAVAILABLE" | "UPSTREAM_TIMEOUT" | "BAD_REQUEST";
}
