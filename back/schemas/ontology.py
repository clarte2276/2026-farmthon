"""Metadata & Ontology reference schemas."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel


class RegionMeta(BaseModel):
    sigungu_code: str
    sido: str
    sigungu: str
    korean_name: str
    is_pilot_2026: bool
    infra_gap_grade: str
    livability_index: Optional[float] = None
    total_welfare_facilities: int = 0
    barrier_free_tour_count: int = 0
    disabled_toilet_count: int = 0
    disabled_parking_count: int = 0


class RegionsResponse(BaseModel):
    total: int
    pilot_count: int
    sidos: List[str]
    regions: List[RegionMeta]


class DisabilityMeta(BaseModel):
    code: str
    korean_name: str
    major_category: str
    sub_category: str
    is_nhis_coverage_gap: bool
    nhis_count: int
    kead_count: int
    mohw_count: int
    total_eligible_devices: int
    welfare_service_count: int


class DisabilitiesResponse(BaseModel):
    total: int
    coverage_gap_codes: List[str]
    disabilities: List[DisabilityMeta]


class POIClusterMeta(BaseModel):
    id: str
    korean_name: str
    place_type: str
    total_places: int
    with_disabled_toilet: int
    with_disabled_parking: int
    with_elevator: int
    with_wheelchair_access: int
    with_braille_audio: int


class RegionPOIsResponse(BaseModel):
    sigungu_code: str
    korean_name: str
    is_pilot_2026: bool
    infra_gap_grade: str
    livability_index: Optional[float] = None
    poi_clusters: List[POIClusterMeta]


class VouchersMetaResponse(BaseModel):
    activity_tiers: List[Dict[str, Any]]
    day_activity_options: List[Dict[str, Any]]
    after_school_option: Dict[str, Any]
    rehab_options: List[Dict[str, Any]]
    eligibility_rules: List[Dict[str, Any]]
