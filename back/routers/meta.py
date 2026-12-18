"""Metadata & Ontology static reference endpoints (/api/v1/meta/*)."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from agent.ontology_store import get_ontology_store
from back.schemas.ontology import (
    DisabilitiesResponse,
    DisabilityMeta,
    POIClusterMeta,
    RegionMeta,
    RegionPOIsResponse,
    RegionsResponse,
    VouchersMetaResponse,
)
from back.services.voucher_calc import get_vouchers_metadata

router = APIRouter(prefix="/api/v1/meta", tags=["meta"])


@router.get("/regions", response_model=RegionsResponse)
async def list_regions(sido: Optional[str] = Query(default=None, description="시/도 필터 (예: 서울특별시)")):
    store = get_ontology_store()
    all_regions = list(store.regions.values())
    sidos = sorted({r["sido"] for r in all_regions})

    filtered = [r for r in all_regions if not sido or r["sido"] == sido]
    filtered.sort(key=lambda r: (r["sido"], r["sigungu"]))

    items = [
        RegionMeta(
            sigungu_code=r["sigungu_code"],
            sido=r["sido"],
            sigungu=r["sigungu"],
            korean_name=r["korean_name"],
            is_pilot_2026=r["is_personal_budget_pilot_2026"],
            infra_gap_grade=r["infra_gap_grade"],
            livability_index=r["composite_livability_index"],
            total_welfare_facilities=r["total_welfare_facilities"],
            barrier_free_tour_count=r["barrier_free_tour_count"],
            disabled_toilet_count=r["disabled_toilet_count"],
            disabled_parking_count=r["disabled_parking_count"],
        )
        for r in filtered
    ]
    return RegionsResponse(
        total=len(items),
        pilot_count=sum(1 for r in items if r.is_pilot_2026),
        sidos=sidos,
        regions=items,
    )


@router.get("/regions/{sigungu_code}/pois", response_model=RegionPOIsResponse)
async def get_region_pois(sigungu_code: str):
    store = get_ontology_store()
    reg = store.regions.get(sigungu_code)
    if not reg:
        raise HTTPException(
            status_code=404,
            detail={"error_code": "REGION_NOT_FOUND", "message": f"시군구 코드({sigungu_code})를 찾지 못했습니다."},
        )
    clusters = [
        POIClusterMeta(**store.poi_clusters[pid])
        for pid in reg.get("poi_cluster_ids", [])
        if pid in store.poi_clusters
    ]
    return RegionPOIsResponse(
        sigungu_code=reg["sigungu_code"],
        korean_name=reg["korean_name"],
        is_pilot_2026=reg["is_personal_budget_pilot_2026"],
        infra_gap_grade=reg["infra_gap_grade"],
        livability_index=reg["composite_livability_index"],
        poi_clusters=clusters,
    )


@router.get("/disabilities", response_model=DisabilitiesResponse)
async def list_disabilities():
    store = get_ontology_store()
    # Exclude D00 general bucket from primary user selector while exposing D01~D15, D99
    ordered = sorted(
        (d for code, d in store.disabilities.items() if code != "D00"),
        key=lambda x: x["disability_code"],
    )
    items = [
        DisabilityMeta(
            code=d["disability_code"],
            korean_name=d["korean_name"],
            major_category=d["major_category"],
            sub_category=d["sub_category"],
            is_nhis_coverage_gap=d["is_nhis_coverage_gap"],
            nhis_count=d["nhis_device_count"],
            kead_count=d["kead_device_count"],
            mohw_count=d["mohw_grant_device_count"],
            total_eligible_devices=d["total_eligible_devices"],
            welfare_service_count=d["welfare_service_count"],
        )
        for d in ordered
    ]
    return DisabilitiesResponse(
        total=len(items),
        coverage_gap_codes=[d.code for d in items if d.is_nhis_coverage_gap],
        disabilities=items,
    )


@router.get("/vouchers", response_model=VouchersMetaResponse)
async def list_vouchers():
    return VouchersMetaResponse(**get_vouchers_metadata())
