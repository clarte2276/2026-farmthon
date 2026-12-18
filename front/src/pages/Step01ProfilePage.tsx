import React, { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Calendar, CheckCircle2, Info, MapPin, Plus, ShieldAlert, X } from "lucide-react";
import { fetchDisabilities, fetchRegionPois, fetchRegions } from "../api/meta";
import { saveProfile } from "../api/planable";
import { DateWheelModal } from "../components/common/DateWheelModal";
import { OntologyBadge } from "../components/common/OntologyBadge";
import { MobileShell } from "../components/layout/MobileShell";
import { StepHeader } from "../components/layout/StepHeader";
import { usePlanStore } from "../store/usePlanStore";

const DEFAULT_REGION = { sido: "서울특별시", sigungu: "강북구", code: "11305", center: "강북장애인종합복지관" };
const WRITER_ROLES = ["본인", "가족·보호자", "후견인", "사회복지사 등"];
const INCOME_OPTIONS: { id: "basic_livelihood" | "near_poverty" | "general"; label: string; desc: string }[] = [
  { id: "basic_livelihood", label: "기초생활수급자", desc: "보조기기 지원 확인" },
  { id: "near_poverty", label: "차상위계층", desc: "본인부담 감면 확인" },
  { id: "general", label: "일반", desc: "표준 본인부담 기준" },
];

function calcAge(birthDate: string): number | null {
  if (!birthDate) return null;
  const parts = birthDate.split("-").map(Number);
  if (parts.length !== 3) return null;
  const now = new Date();
  let age = now.getFullYear() - parts[0];
  const mDiff = now.getMonth() + 1 - parts[1];
  if (mDiff < 0 || (mDiff === 0 && now.getDate() < parts[2])) age--;
  return Math.max(0, age);
}

export const Step01ProfilePage: React.FC = () => {
  const { session, setSession, setStep, setTtsText, showToast } = usePlanStore();
  const prof = session?.profile;

  const [writerRole, setWriterRole] = useState(prof?.writer_role || "본인");
  const [birthDate, setBirthDate] = useState(prof?.birth_date || "1995-05-10");
  const [wheelOpen, setWheelOpen] = useState(false);
  const [sido, setSido] = useState(prof?.sido || DEFAULT_REGION.sido);
  const [sigunguCode, setSigunguCode] = useState(prof?.sigungu_code || DEFAULT_REGION.code);
  const autoCenter = useRef(!prof?.sigungu_code && !prof?.welfare_center);
  const [welfareCenter, setWelfareCenter] = useState(autoCenter.current ? DEFAULT_REGION.center : prof?.welfare_center ?? "");
  const [primaryDisability, setPrimaryDisability] = useState(prof?.primary_disability || "D01");
  const [secondaryDisabilities, setSecondaryDisabilities] = useState<string[]>(
    prof?.secondary_disabilities || [],
  );
  const [severity, setSeverity] = useState<"중증" | "경증">(prof?.severity || "중증");
  const [incomeBracket, setIncomeBracket] = useState<"basic_livelihood" | "near_poverty" | "general">(
    prof?.income_bracket || "basic_livelihood",
  );
  const [saving, setSaving] = useState(false);

  const regionsQuery = useQuery({ queryKey: ["meta-regions"], queryFn: () => fetchRegions() });
  const disabilitiesQuery = useQuery({ queryKey: ["meta-disabilities"], queryFn: fetchDisabilities });

  const filteredRegions = useMemo(() => {
    const list = regionsQuery.data?.regions || [];
    return sido ? list.filter((r) => r.sido === sido) : list;
  }, [regionsQuery.data, sido]);

  const selectedRegion = useMemo(
    () => (regionsQuery.data?.regions || []).find((r) => r.sigungu_code === sigunguCode),
    [regionsQuery.data, sigunguCode],
  );

  const poisQuery = useQuery({
    queryKey: ["meta-pois", sigunguCode],
    queryFn: () => fetchRegionPois(sigunguCode),
    enabled: Boolean(sigunguCode),
  });

  const selectedDisabilities = useMemo(() => {
    const map = new Map((disabilitiesQuery.data?.disabilities || []).map((d) => [d.code, d]));
    return [primaryDisability, ...secondaryDisabilities].map((c) => map.get(c)).filter(Boolean);
  }, [disabilitiesQuery.data, primaryDisability, secondaryDisabilities]);

  const hasCoverageGap = selectedDisabilities.some((d) => d?.is_nhis_coverage_gap);
  const age = calcAge(birthDate);

  // Sync sigungu when sido changes and current sigungu isn't in sido
  useEffect(() => {
    if (filteredRegions.length > 0 && !filteredRegions.some((r) => r.sigungu_code === sigunguCode)) {
      setSigunguCode(filteredRegions[0].sigungu_code);
    }
  }, [filteredRegions, sigunguCode]);

  useEffect(() => {
    if (autoCenter.current) setWelfareCenter(sigunguCode === DEFAULT_REGION.code ? DEFAULT_REGION.center : "");
  }, [sigunguCode]);

  useEffect(() => {
    const pilotMsg = selectedRegion?.is_pilot_2026
      ? "선택한 지역은 2026 개인예산제 시범지역이에요."
      : "시범지역은 아니지만 모의계획을 체험해 볼 수 있어요.";
    setTtsText(
      `1단계 이용자 정보. 누구의 계획을 세울까요? 작성자, 생년월일, 사는 지역, 장애유형을 선택해 주세요. ${pilotMsg}`,
    );
  }, [selectedRegion, setTtsText]);

  const handleAddSecondary = () => {
    const all = disabilitiesQuery.data?.disabilities || [];
    const next = all.find((d) => d.code !== primaryDisability && !secondaryDisabilities.includes(d.code));
    if (next) setSecondaryDisabilities([...secondaryDisabilities, next.code]);
  };

  const handleSubmit = async () => {
    if (!session) return;
    if (!sigunguCode || !primaryDisability) {
      showToast("사는 지역과 주 장애유형을 선택해 주세요.");
      return;
    }
    setSaving(true);
    try {
      const updated = await saveProfile(session.session_id, {
        writer_role: writerRole,
        birth_date: birthDate,
        sido: selectedRegion?.sido || sido,
        sigungu: selectedRegion?.sigungu || (sigunguCode === DEFAULT_REGION.code ? DEFAULT_REGION.sigungu : ""),
        sigungu_code: sigunguCode,
        welfare_center: welfareCenter.trim(),
        primary_disability: primaryDisability,
        secondary_disabilities: secondaryDisabilities.filter(Boolean),
        severity,
        income_bracket: incomeBracket,
      });
      setSession(updated);
      setStep("1b");
    } catch (err: any) {
      showToast(err?.message || "이용자 정보 저장에 실패했어요.");
    } finally {
      setSaving(false);
    }
  };

  const poiTotals = useMemo(() => {
    const clusters = poisQuery.data?.poi_clusters || [];
    return clusters.reduce(
      (acc, c) => ({
        places: acc.places + c.total_places,
        toilet: acc.toilet + c.with_disabled_toilet,
        parking: acc.parking + c.with_disabled_parking,
        elevator: acc.elevator + c.with_elevator,
      }),
      { places: 0, toilet: 0, parking: 0, elevator: 0 },
    );
  }, [poisQuery.data]);

  return (
    <MobileShell
      stepNum={1}
      footer={
        <button
          type="button"
          disabled={saving}
          onClick={handleSubmit}
          className="touch-btn w-full rounded-xl bg-pri text-white font-extrabold text-sm shadow-sm active:scale-[0.99] transition disabled:opacity-50"
        >
          {saving ? "정보를 확인하고 있어요…" : "예산과 목표 입력하기 →"}
        </button>
      }
    >
      <StepHeader
        stepCode="01"
        stepLabel="이용자 정보"
        title="누구의 계획을 세울까요?"
        subtitle="사는 지역과 장애유형을 선택하면 알아볼 수 있는 도움을 안내해 드려요."
      />

      <p className="mb-5 rounded-xl border border-line bg-canvas px-3 py-2 text-xs text-muted">
        공개 시연용입니다. AI를 이용하면 대화와 계획에 필요한 일부 정보가 외부 AI 서비스로 전송될 수 있어요. 실제 생년월일, 장애·소득 정보나 개인정보를 입력하지 마세요.
      </p>

      {/* 1. 작성자 */}
      <section className="mb-5">
        <label className="block text-xs font-extrabold text-ink mb-2">작성하는 분</label>
        <div className="grid grid-cols-2 gap-2">
          {WRITER_ROLES.map((role) => (
            <button
              key={role}
              type="button"
              onClick={() => setWriterRole(role)}
              className={`touch-btn px-3 py-2.5 rounded-xl border text-xs font-bold transition ${
                writerRole === role
                  ? "bg-peach border-acc text-pri"
                  : "bg-white border-line text-ink hover:bg-canvas"
              }`}
            >
              {writerRole === role ? `✓ ${role}` : role}
            </button>
          ))}
        </div>
      </section>

      {/* 2. 생년월일 */}
      <section className="mb-5">
        <div className="flex items-center justify-between mb-2">
          <label className="text-xs font-extrabold text-ink">생년월일</label>
          {age !== null && (
            <span className="text-xs font-extrabold text-pri bg-peach px-2 py-0.5 rounded-full">
              만 {age}세
            </span>
          )}
        </div>
        <button
          type="button"
          onClick={() => setWheelOpen(true)}
          className="touch-btn w-full flex items-center justify-between px-3.5 py-2.5 rounded-xl border border-line bg-white text-sm font-bold text-ink hover:border-acc"
        >
          <span>{birthDate ? birthDate.replace(/-/g, ". ") : "생년월일을 선택해 주세요"}</span>
          <Calendar className="w-4 h-4 text-pri" />
        </button>
      </section>

      {/* 3. 사는 지역 */}
      <section className="mb-5">
        <label className="block text-xs font-extrabold text-ink mb-2">사는 지역 (전국 269개 시군구)</label>
        <div className="grid grid-cols-2 gap-2">
          <select
            aria-label="시/도 선택"
            value={sido}
            onChange={(e) => setSido(e.target.value)}
            className="touch-btn px-3 py-2.5 rounded-xl border border-line bg-white text-xs font-bold text-ink"
          >
            {(regionsQuery.data?.sidos || ["제주특별자치도", "서울특별시"]).map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>

          <select
            aria-label="시/군/구 선택"
            value={sigunguCode}
            onChange={(e) => setSigunguCode(e.target.value)}
            className="touch-btn px-3 py-2.5 rounded-xl border border-line bg-white text-xs font-bold text-ink"
          >
            {!regionsQuery.data && <option value={DEFAULT_REGION.code}>{DEFAULT_REGION.sigungu}</option>}
            {filteredRegions.map((r) => (
              <option key={r.sigungu_code} value={r.sigungu_code}>
                {r.sigungu} {r.is_pilot_2026 ? "★시범" : ""}
              </option>
            ))}
          </select>
        </div>

        {/* Real-time Ontology Feedback Card (R1/R2/R3 + Barrier-Free POI) */}
        {selectedRegion && (
          <div
            className={`mt-3 rounded-2xl p-3.5 border ${
              selectedRegion.is_pilot_2026
                ? "bg-mint border-trust/30"
                : "bg-canvas border-line"
            }`}
          >
            <div className="flex items-start gap-2">
              {selectedRegion.is_pilot_2026 ? (
                <CheckCircle2 className="w-4 h-4 text-trust shrink-0 mt-0.5" />
              ) : (
                <Info className="w-4 h-4 text-muted shrink-0 mt-0.5" />
              )}
              <div className="flex-1 min-w-0">
                <p
                  className={`text-xs font-extrabold ${
                    selectedRegion.is_pilot_2026 ? "text-trust" : "text-ink"
                  }`}
                >
                  {selectedRegion.is_pilot_2026
                    ? "2026 개인예산제 시범지역이에요"
                    : "시범지역은 아니지만 모의계획을 체험해 볼 수 있어요"}
                </p>
                <div className="flex flex-wrap gap-1.5 mt-2">
                  {selectedRegion.infra_gap_grade === "A_Excellent" && (
                    <OntologyBadge label="편의시설이 많은 지역" />
                  )}
                  {selectedRegion.infra_gap_grade === "C_Moderate" && (
                    <OntologyBadge label="이동 도움을 먼저 살펴봐요" />
                  )}
                  {selectedRegion.livability_index !== null && (
                    <OntologyBadge label={`생활 편의 점수 ${selectedRegion.livability_index.toFixed(1)}점`} />
                  )}
                </div>

                {/* Barrier-Free POI summary */}
                {poisQuery.data && poisQuery.data.poi_clusters.length > 0 && (
                  <div className="mt-2.5 pt-2 border-t border-black/10 text-[11px] text-ink/80">
                    <div className="flex items-center gap-1 font-bold mb-1">
                      <MapPin className="w-3 h-3 text-trust" />
                      <span>이용하기 편한 시설 ({poisQuery.data.poi_clusters.length}가지)</span>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      <span className="px-2 py-0.5 rounded bg-white/80 border border-line">
                        장애인화장실 {poiTotals.toilet.toLocaleString()}
                      </span>
                      <span className="px-2 py-0.5 rounded bg-white/80 border border-line">
                        전용주차 {poiTotals.parking.toLocaleString()}
                      </span>
                      <span className="px-2 py-0.5 rounded bg-white/80 border border-line">
                        승강기 {poiTotals.elevator.toLocaleString()}
                      </span>
                      <span className="px-2 py-0.5 rounded bg-white/80 border border-line">
                        무장애관광 {selectedRegion.barrier_free_tour_count}
                      </span>
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </section>

      {/* 4. 이용 중인 복지관 */}
      <section className="mb-5">
        <label htmlFor="welfare-center" className="block text-xs font-extrabold text-ink mb-2">
          이용 중인 복지관 <span className="font-normal text-muted">(선택)</span>
        </label>
        <input
          id="welfare-center"
          type="text"
          value={welfareCenter}
          onChange={(e) => { autoCenter.current = false; setWelfareCenter(e.target.value); }}
          placeholder="예) 강북장애인종합복지관"
          className="touch-btn w-full px-3.5 py-2.5 rounded-xl border border-line bg-white text-sm text-ink placeholder:text-muted/70"
        />
      </section>

      {/* 5. 장애유형 & 정도 */}
      <section className="mb-5">
        <div className="flex items-center justify-between mb-2">
          <label className="text-xs font-extrabold text-ink">등록 장애유형</label>
          <button
            type="button"
            onClick={handleAddSecondary}
            className="inline-flex items-center gap-0.5 text-xs font-bold text-pri"
          >
            <Plus className="w-3.5 h-3.5" /> 부 장애 추가
          </button>
        </div>

        <select
          aria-label="주 장애유형"
          value={primaryDisability}
          onChange={(e) => {
            const nextPrimary = e.target.value;
            setPrimaryDisability(nextPrimary);
            setSecondaryDisabilities((prev) => prev.filter((c) => c !== nextPrimary));
          }}
          className="touch-btn w-full px-3 py-2.5 rounded-xl border border-line bg-white text-sm font-bold text-ink"
        >
          {(disabilitiesQuery.data?.disabilities || []).map((d) => (
            <option key={d.code} value={d.code}>
              {d.korean_name} {d.is_nhis_coverage_gap ? "· 건강보험 보조기기 지원 없음" : ""}
            </option>
          ))}
        </select>

        {secondaryDisabilities.map((code, idx) => (
          <div key={idx} className="flex items-center gap-2 mt-2">
            <select
              aria-label={`부 장애유형 ${idx + 1}`}
              value={code}
              onChange={(e) => {
                const next = [...secondaryDisabilities];
                next[idx] = e.target.value;
                setSecondaryDisabilities(next);
              }}
              className="touch-btn flex-1 px-3 py-2 rounded-xl border border-line bg-white text-xs font-bold text-ink"
            >
              {(disabilitiesQuery.data?.disabilities || [])
                .filter((d) => d.code === code || (d.code !== primaryDisability && !secondaryDisabilities.includes(d.code)))
                .map((d) => (
                  <option key={d.code} value={d.code}>
                    부 장애: {d.korean_name}
                  </option>
                ))}
            </select>
            <button
              type="button"
              onClick={() => setSecondaryDisabilities(secondaryDisabilities.filter((_, i) => i !== idx))}
              className="touch-btn px-3 rounded-xl border border-line text-muted hover:text-danger"
              aria-label="부 장애 삭제"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        ))}

        {/* Severity */}
        <div className="grid grid-cols-2 gap-2 mt-3">
          {(["중증", "경증"] as const).map((sev) => (
            <button
              key={sev}
              type="button"
              onClick={() => setSeverity(sev)}
              className={`touch-btn rounded-xl border text-xs font-bold transition ${
                severity === sev ? "bg-peach border-acc text-pri" : "bg-white border-line text-ink"
              }`}
            >
              {severity === sev ? `✓ ${sev} (장애의 정도가 ${sev === "중증" ? "심함" : "심하지 않음"})` : sev}
            </button>
          ))}
        </div>

        {/* Real-time R7 Coverage Gap Alert */}
        {hasCoverageGap && (
          <div className="mt-3 rounded-2xl p-3.5 bg-dangerBg border border-danger/30 flex items-start gap-2.5">
            <ShieldAlert className="w-4 h-4 text-danger shrink-0 mt-0.5" />
            <div className="text-xs leading-relaxed">
              <p className="font-extrabold text-danger">
                이 장애유형은 건강보험 보조기기 지원이 없어요
              </p>
              <p className="text-ink/80 mt-0.5">
                한국장애인고용공단이나 보건복지부에서 받을 수 있는 보조기기 지원을 먼저 살펴볼게요.
              </p>
            </div>
          </div>
        )}
      </section>

      {/* 6. 소득계층 (R5 매칭) */}
      <section className="mb-2">
        <label className="block text-xs font-extrabold text-ink mb-2">
          소득계층 <span className="font-normal text-muted">(보조기기 본인부담금 확인용)</span>
        </label>
        <div className="grid grid-cols-3 gap-2">
          {INCOME_OPTIONS.map((opt) => (
            <button
              key={opt.id}
              type="button"
              onClick={() => setIncomeBracket(opt.id)}
              className={`touch-btn px-2 py-2.5 rounded-xl border text-center transition ${
                incomeBracket === opt.id
                  ? "bg-peach border-acc text-pri"
                  : "bg-white border-line text-ink"
              }`}
            >
              <div className="text-xs font-extrabold">{opt.label}</div>
              <div className="text-[10px] text-muted mt-0.5">{opt.desc}</div>
            </button>
          ))}
        </div>
      </section>

      <DateWheelModal
        open={wheelOpen}
        value={birthDate}
        onClose={() => setWheelOpen(false)}
        onConfirm={setBirthDate}
      />
    </MobileShell>
  );
};
