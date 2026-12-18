import { apiFetch } from "./client";

export interface RegionMeta {
  sigungu_code: string;
  sido: string;
  sigungu: string;
  korean_name: string;
  is_pilot_2026: boolean;
  infra_gap_grade: string;
  livability_index: number | null;
  total_welfare_facilities: number;
  barrier_free_tour_count: number;
  disabled_toilet_count: number;
  disabled_parking_count: number;
}

export interface RegionsResponse {
  total: number;
  pilot_count: number;
  sidos: string[];
  regions: RegionMeta[];
}

export interface POIClusterMeta {
  id: string;
  korean_name: string;
  place_type: string;
  total_places: number;
  with_disabled_toilet: number;
  with_disabled_parking: number;
  with_elevator: number;
  with_wheelchair_access: number;
  with_braille_audio: number;
}

export interface RegionPOIsResponse {
  sigungu_code: string;
  korean_name: string;
  is_pilot_2026: boolean;
  infra_gap_grade: string;
  livability_index: number | null;
  poi_clusters: POIClusterMeta[];
}

export interface DisabilityMeta {
  code: string;
  korean_name: string;
  major_category: string;
  sub_category: string;
  is_nhis_coverage_gap: boolean;
  nhis_count: number;
  kead_count: number;
  mohw_count: number;
  total_eligible_devices: number;
  welfare_service_count: number;
}

export interface DisabilitiesResponse {
  total: number;
  coverage_gap_codes: string[];
  disabilities: DisabilityMeta[];
}

export interface VouchersMetaResponse {
  activity_tiers: { index: number; tier: string; score_range: string; monthly_krw: number; notice?: string }[];
  day_activity_options: { id: string; label: string; hours: number; ref_monthly_krw: number; notice?: string }[];
  after_school_option: { id: string; label: string; hours: number; ref_monthly_krw: number };
  rehab_options: { id: string; label: string; monthly_krw: number }[];
  eligibility_rules: { id: string; name: string; rule: string }[];
}

export const fetchRegions = (sido?: string) =>
  apiFetch<RegionsResponse>(sido ? `/meta/regions?sido=${encodeURIComponent(sido)}` : "/meta/regions");

export const fetchRegionPois = (sigunguCode: string) =>
  apiFetch<RegionPOIsResponse>(`/meta/regions/${encodeURIComponent(sigunguCode)}/pois`);

export const fetchDisabilities = () => apiFetch<DisabilitiesResponse>("/meta/disabilities");

export const fetchVouchersMeta = () => apiFetch<VouchersMetaResponse>("/meta/vouchers");
