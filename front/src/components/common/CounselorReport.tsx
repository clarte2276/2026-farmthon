import React from "react";
import { formatWon } from "../../api/client";
import type { CounselorReportData } from "../../api/planable";
import { PENDING_COST_NOTE } from "../../planPresentation";
import { ProgramApplyLinks } from "./LocalProgramList";

interface CounselorReportProps {
  report: CounselorReportData;
  className?: string;
}

export const CounselorReport: React.FC<CounselorReportProps> = ({ report, className = "" }) => {
  const { applicant, chat_analysis: analysis, user_plan: plan, verified_sources: sources } = report;

  return (
    <article className={`bg-white text-ink text-[12px] leading-relaxed ${className}`}>
      {/* Document Header */}
      <header className="border-b-2 border-ink pb-3 mb-4 flex flex-wrap items-end justify-between gap-2">
        <div>
          <p className="text-[10px] font-bold tracking-wider text-muted uppercase">
            ONTORI COUNSELOR BRIEF
          </p>
          <h2 className="text-lg print:text-xl font-black text-ink mt-0.5 leading-snug">
            상담사용 이용계획 분석 보고서
          </h2>
        </div>
        <div className="text-left print:text-right text-[11px] text-muted">
          <div>생성일시: {report.generated_at}</div>
          {report.share_code && <div>공유코드: {report.share_code}</div>}
          <div className="font-bold text-ink mt-0.5">
            {applicant.is_pilot_2026 ? "2026 시범지역 대상" : "비시범지역 모의계획"}
          </div>
        </div>
      </header>

      {/* Section 1: Applicant Profile & Vouchers */}
      <section className="print-keep mb-5">
        <h3 className="text-sm font-black border-l-4 border-trust pl-2 mb-2">
          1. 이용자 인적사항 및 바우처 현황
        </h3>
        <div className="overflow-x-auto">
          <table className="w-full border-collapse border border-line text-[11px]">
            <tbody>
              <tr>
                <th className="w-[24%] print:w-[18%] bg-canvas border border-line px-2 py-1.5 text-left font-bold">작성자</th>
                <td className="w-[26%] print:w-[32%] border border-line px-2 py-1.5">{applicant.writer_role}</td>
                <th className="w-[24%] print:w-[18%] bg-canvas border border-line px-2 py-1.5 text-left font-bold">생년월일</th>
                <td className="w-[26%] print:w-[32%] border border-line px-2 py-1.5">
                  {applicant.birth_date} {applicant.age != null ? `(만 ${applicant.age}세)` : ""}
                </td>
              </tr>
              <tr>
                <th className="bg-canvas border border-line px-2 py-1.5 text-left font-bold">거주지</th>
                <td className="border border-line px-2 py-1.5">
                  {applicant.region_name}
                  {applicant.sigungu_code ? ` (${applicant.sigungu_code})` : ""}
                </td>
                <th className="bg-canvas border border-line px-2 py-1.5 text-left font-bold">복지관</th>
                <td className="border border-line px-2 py-1.5">{applicant.welfare_center}</td>
              </tr>
              <tr>
                <th className="bg-canvas border border-line px-2 py-1.5 text-left font-bold">주 장애</th>
                <td className="border border-line px-2 py-1.5 font-semibold">
                  {applicant.primary_disability} · {applicant.severity}
                </td>
                <th className="bg-canvas border border-line px-2 py-1.5 text-left font-bold">부 장애</th>
                <td className="border border-line px-2 py-1.5">
                  {applicant.secondary_disabilities.length > 0 ? applicant.secondary_disabilities.join(", ") : "없음"}
                </td>
              </tr>
              <tr>
                <th className="bg-canvas border border-line px-2 py-1.5 text-left font-bold">소득계층</th>
                <td className="border border-line px-2 py-1.5">{applicant.income_bracket_label}</td>
                <th className="bg-canvas border border-line px-2 py-1.5 text-left font-bold">지역 인프라</th>
                <td className="border border-line px-2 py-1.5">
                  {applicant.infra_gap_grade}
                  {applicant.livability_index != null ? ` (${applicant.livability_index.toFixed(1)})` : ""}
                </td>
              </tr>
              <tr>
                <th className="bg-canvas border border-line px-2 py-1.5 text-left font-bold">이용 바우처</th>
                <td colSpan={3} className="border border-line px-2 py-1.5">
                  {applicant.vouchers.length > 0 ? (
                    <ul className="space-y-0.5">
                      {applicant.vouchers.map((v, idx) => (
                        <li key={idx}>
                          • <strong>{v.name}</strong> ({v.detail})
                          {v.monthly_krw != null ? ` — 월 ${formatWon(v.monthly_krw)}` : " — 금액 확인 필요"}
                        </li>
                      ))}
                    </ul>
                  ) : (
                    "선택된 바우처 없음"
                  )}
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        {applicant.warnings.length > 0 && (
          <div className="mt-2 border border-amber-300 bg-amber-50 p-2.5 rounded-xl">
            <div className="font-bold text-[11px] text-amber-900 mb-1">자격·제도 관련 주의사항</div>
            <ul className="space-y-0.5 text-[11px] text-amber-950">
              {applicant.warnings.map((w, idx) => (
                <li key={idx}>
                  • <strong>{w.title}</strong>: {w.message}
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>

      {/* Section 2: User Chat Analysis & Needs */}
      <section className="mb-5">
        <h3 className="text-sm font-black border-l-4 border-trust pl-2 mb-2">
          2. 이용자 대화 분석 및 희망 욕구 요약
        </h3>

        <div className="print-keep border border-trust/25 rounded-xl p-3 mb-2.5 bg-mint/60">
          <div className="text-[11px] font-bold text-trust mb-1">상담원 핵심 요약</div>
          <p className="text-[12px] text-ink font-medium">{analysis.summary}</p>
        </div>

        <div className="print-keep grid grid-cols-1 print:grid-cols-3 gap-2 mb-2.5 text-[11px]">
          <div className="border border-line rounded-xl p-2.5 bg-white">
            <div className="font-bold mb-1">핵심 관심 키워드</div>
            <p className="text-ink/85">
              {analysis.core_interests.length > 0 ? analysis.core_interests.join(", ") : "추출된 키워드 없음"}
            </p>
          </div>
          <div className="border border-line rounded-xl p-2.5 bg-white">
            <div className="font-bold mb-1">파악된 지원 영역</div>
            <p className="text-ink/85">
              {analysis.identified_needs.length > 0 ? analysis.identified_needs.join(", ") : "일반 활동 지원"}
            </p>
          </div>
          <div className="border border-line rounded-xl p-2.5 bg-white">
            <div className="font-bold mb-1">대화·조정 참여 이력</div>
            <p className="text-ink/85">
              비전 탐색 {analysis.vision_turn_count}회 / 계획 조정 요청 {analysis.simulation_request_count}회
            </p>
          </div>
        </div>

        {analysis.desired_goals.length > 0 && (
          <div className="print-keep border border-line rounded-xl p-2.5 mb-2.5 text-[11px]">
            <div className="font-bold mb-1">이용자가 직접 밝힌 희망 목표</div>
            <ul className="list-disc pl-4 space-y-0.5">
              {analysis.desired_goals.map((g, idx) => (
                <li key={idx}>{g}</li>
              ))}
            </ul>
          </div>
        )}

        {analysis.counseling_points.length > 0 && (
          <div className="print-keep border border-ink/25 rounded-xl p-2.5 mb-2.5 text-[11px] bg-canvas">
            <div className="font-bold mb-1">상담 시 확인·안내 포인트</div>
            <ul className="list-disc pl-4 space-y-1">
              {analysis.counseling_points.map((pt, idx) => (
                <li key={idx}>{pt}</li>
              ))}
            </ul>
          </div>
        )}

        {analysis.transcript.length > 0 && (
          <div className="border border-line rounded-xl p-2.5 text-[11px]">
            <div className="font-bold mb-1.5">이용자 채팅 원문 기록 ({analysis.transcript.length}건)</div>
            <div className="space-y-1.5">
              {analysis.transcript.map((m, idx) => (
                <div key={idx} className="print-keep flex gap-2 border-b border-line/60 pb-1.5 last:border-b-0 last:pb-0">
                  <span className="shrink-0 w-16 font-bold text-muted">
                    [{m.step === "simulation" ? "조정" : "탐색"}] {m.role === "user" ? "이용자" : "안내"}
                  </span>
                  <span className={m.role === "user" ? "font-semibold text-ink" : "text-ink/75"}>
                    {m.content}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </section>

      {/* Section 3: Full User Plan (Everything Provided to the User) */}
      <section className="mb-5">
        <h3 className="text-sm font-black border-l-4 border-trust pl-2 mb-2">
          3. 이용자에게 제공된 최종 모의 이용계획서 전체
        </h3>

        <div className="print-keep mb-2.5 flex flex-wrap items-baseline justify-between gap-1 border border-line rounded-xl px-3 py-2 bg-canvas">
          <div>
            <span className="font-black text-[13px]">{plan.name}</span>
            {plan.description && <p className="text-[11px] text-muted mt-0.5">{plan.description}</p>}
          </div>
          <span className="text-[11px] font-bold shrink-0">계획 기간: {plan.months}개월</span>
        </div>

        <div className="overflow-x-auto mb-2.5">
          <table className="print-keep w-full border-collapse border border-line text-[11px]">
            <thead>
              <tr className="bg-canvas">
                <th className="border border-line px-2 py-1.5 text-left">항목명</th>
                <th className="border border-line px-2 py-1.5 text-center">구분</th>
                <th className="border border-line px-2 py-1.5 text-right">단가</th>
                <th className="border border-line px-2 py-1.5 text-center">횟수</th>
                <th className="border border-line px-2 py-1.5 text-right">소계</th>
              </tr>
            </thead>
            <tbody>
              {plan.items.map((it, idx) => (
                <tr key={idx}>
                  <td className="border border-line px-2 py-1.5">
                    <div className="font-semibold">{it.title}</div>
                    {it.badges.length > 0 && (
                      <div className="text-[10px] text-muted mt-0.5">{it.badges.join(" · ")}</div>
                    )}
                    <ProgramApplyLinks programs={it.local_programs} />
                  </td>
                  <td className="border border-line px-2 py-1.5 text-center whitespace-nowrap">{it.source_type_label}</td>
                  <td className="border border-line px-2 py-1.5 text-right whitespace-nowrap">
                    {it.unit_price == null ? "확인 필요" : formatWon(it.unit_price)}
                  </td>
                  <td className="border border-line px-2 py-1.5 text-center whitespace-nowrap">
                    {it.count}{it.unit_label}
                  </td>
                  <td className="border border-line px-2 py-1.5 text-right font-bold whitespace-nowrap">
                    {it.subtotal == null ? "확인 필요" : formatWon(it.subtotal)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {plan.has_pending_cost && (
          <p className="text-[11px] text-muted mb-2">{PENDING_COST_NOTE}</p>
        )}

        <table className="print-keep w-full border-collapse border border-line text-[11px] mb-2.5">
          <tbody>
            <tr>
              <th className="bg-canvas border border-line px-2 py-1.5 text-left">월 바우처 합계</th>
              <td className="border border-line px-2 py-1.5 text-right">{formatWon(plan.monthly_voucher_total)}</td>
              <th className="bg-canvas border border-line px-2 py-1.5 text-left">한 달 한도(20%)</th>
              <td className="border border-line px-2 py-1.5 text-right">{formatWon(plan.monthly_limit)}</td>
            </tr>
            <tr>
              <th className="bg-canvas border border-line px-2 py-1.5 text-left">{plan.months}개월 총 한도</th>
              <td className="border border-line px-2 py-1.5 text-right">{formatWon(plan.total_limit)}</td>
              <th className="bg-canvas border border-line px-2 py-1.5 text-left">희망 예산</th>
              <td className="border border-line px-2 py-1.5 text-right font-bold">{formatWon(plan.target_budget)}</td>
            </tr>
            <tr>
              <th className="bg-canvas border border-line px-2 py-1.5 text-left">총 사용 예정</th>
              <td className="border border-line px-2 py-1.5 text-right font-black text-pri">
                {formatWon(plan.total_cost)} ({plan.usage_pct}%)
              </td>
              <th className="bg-canvas border border-line px-2 py-1.5 text-left">남은 예산</th>
              <td className="border border-line px-2 py-1.5 text-right font-bold text-trust">
                {formatWon(plan.remaining_budget)}
              </td>
            </tr>
          </tbody>
        </table>

        {plan.expected_changes.length > 0 && (
          <div className="print-keep border border-line rounded-xl p-2.5 mb-2.5 text-[11px]">
            <div className="font-bold mb-1">이용자에게 안내된 기대 변화</div>
            <ul className="list-disc pl-4 space-y-0.5">
              {plan.expected_changes.map((c, idx) => (
                <li key={idx}>{c}</li>
              ))}
            </ul>
          </div>
        )}

        {plan.policy_checklist.length > 0 && (
          <div className="border border-line rounded-xl p-2.5 text-[11px]">
            <div className="font-bold mb-1.5">이용자에게 제공된 사전 확인 체크리스트 ({plan.policy_checklist.length}건)</div>
            <div className="space-y-1.5">
              {plan.policy_checklist.map((item, idx) => (
                <div key={idx} className="print-keep border-b border-line/60 pb-1.5 last:border-b-0 last:pb-0">
                  <div className="font-bold">• {item.title}</div>
                  <div className="pl-3 text-ink/85 whitespace-pre-line">{item.detail}</div>
                </div>
              ))}
            </div>
          </div>
        )}
      </section>

      {/* Section 4: Provenance-Backed Reference Materials */}
      <section className="mb-3">
        <h3 className="text-sm font-black border-l-4 border-trust pl-2 mb-2">
          4. 출처 기반 제도·데이터 근거 자료 (상담원 확인용)
        </h3>

        {sources.region_basis && (
          <div className="print-keep border border-line rounded-xl p-2.5 mb-2.5 text-[11px]">
            <div className="font-bold mb-1">지역 시범사업 및 무장애 인프라 근거</div>
            <p>
              • 대상 지역: <strong>{sources.region_basis.region_name}</strong> ({sources.region_basis.is_pilot_2026 ? "2026 시범지역 지정" : "비시범지역"}) · 인프라 등급 {sources.region_basis.infra_grade_label}
              {sources.region_basis.livability_index != null ? ` (생활편의지수 ${sources.region_basis.livability_index.toFixed(1)})` : ""}
            </p>
            <p className="mt-0.5 text-ink/80">
              • 등록 통계: 복지시설 {sources.region_basis.welfare_facilities.toLocaleString()}개소 · 무장애관광 {sources.region_basis.barrier_free_tour_count.toLocaleString()}건 · 장애인화장실 {sources.region_basis.disabled_toilet_count.toLocaleString()}개소 · 전용주차 {sources.region_basis.disabled_parking_count.toLocaleString()}개소 · 접근성 클러스터 {sources.region_basis.poi_cluster_count}개
            </p>
          </div>
        )}

        {sources.disability_basis.length > 0 && (
          <div className="print-keep mb-2.5 overflow-x-auto">
            <div className="font-bold text-[11px] mb-1">장애유형별 공적 보조기기·복지서비스 지원 현황 근거</div>
            <table className="w-full border-collapse border border-line text-[11px]">
              <thead>
                <tr className="bg-canvas">
                  <th className="border border-line px-2 py-1 text-left">장애유형</th>
                  <th className="border border-line px-1.5 py-1 text-center">건보</th>
                  <th className="border border-line px-1.5 py-1 text-center">고용공단</th>
                  <th className="border border-line px-1.5 py-1 text-center">복지부</th>
                  <th className="border border-line px-1.5 py-1 text-center">서비스</th>
                  <th className="border border-line px-1.5 py-1 text-center">사각지대</th>
                </tr>
              </thead>
              <tbody>
                {sources.disability_basis.map((d, idx) => (
                  <tr key={idx}>
                    <td className="border border-line px-2 py-1 font-semibold">{d.korean_name} ({d.code})</td>
                    <td className="border border-line px-1.5 py-1 text-center">{d.nhis_device_count}종</td>
                    <td className="border border-line px-1.5 py-1 text-center">{d.kead_device_count}종</td>
                    <td className="border border-line px-1.5 py-1 text-center">{d.mohw_grant_device_count}종</td>
                    <td className="border border-line px-1.5 py-1 text-center">{d.welfare_service_count}건</td>
                    <td className="border border-line px-1.5 py-1 text-center font-bold">
                      {d.is_nhis_coverage_gap ? "해당" : "미해당"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {sources.device_rules.length > 0 && (
          <div className="print-keep mb-2.5 overflow-x-auto">
            <div className="font-bold text-[11px] mb-1">계획 포함 보조기기 지급규칙 및 비용 기준</div>
            <table className="w-full border-collapse border border-line text-[11px]">
              <thead>
                <tr className="bg-canvas">
                  <th className="border border-line px-2 py-1 text-left">기기명</th>
                  <th className="border border-line px-2 py-1 text-left">소관 사업</th>
                  <th className="border border-line px-2 py-1 text-right">기준가</th>
                  <th className="border border-line px-2 py-1 text-left">필수 절차</th>
                </tr>
              </thead>
              <tbody>
                {sources.device_rules.map((dev, idx) => {
                  const flags = [
                    dev.high_cost_preapproval && "사전승인 필수",
                    dev.inspection_required && "지급 후 검수 필수",
                    dev.low_income_zero_copay && "저소득층 0원 가능",
                  ].filter(Boolean);
                  return (
                    <tr key={idx}>
                      <td className="border border-line px-2 py-1 font-semibold">{dev.device_name}</td>
                      <td className="border border-line px-2 py-1">{dev.program_name}</td>
                      <td className="border border-line px-2 py-1 text-right whitespace-nowrap">
                        {dev.price_krw != null ? formatWon(dev.price_krw) : "-"}
                      </td>
                      <td className="border border-line px-2 py-1">
                        {flags.length > 0 ? flags.join(", ") : "일반 절차"}
                        {dev.rule_names.length > 0 ? ` (${dev.rule_names.join(", ")})` : ""}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {sources.policy_documents.length > 0 && (
          <div className="border border-line rounded-xl p-2.5 text-[11px]">
            <div className="font-bold mb-1.5">
              참고 정책·지침 원문 출처 ({sources.policy_documents.length}건)
            </div>
            <div className="space-y-2">
              {sources.policy_documents.map((doc, idx) => (
                <div key={doc.chunk_id || idx} className="print-keep border-b border-line/60 pb-2 last:border-b-0 last:pb-0">
                  <div className="font-bold text-ink">
                    [{idx + 1}] {doc.program_name} · {doc.section_title}
                    {doc.page_num ? ` (${doc.page_num}쪽)` : ""}
                  </div>
                  <div className="text-[10px] text-muted mt-0.5">
                    출처 문서: {doc.document_title} | 분류: {doc.rule_category} | 식별코드: {doc.chunk_id}
                  </div>
                  <p className="mt-1 text-ink/85">{doc.excerpt}</p>
                </div>
              ))}
            </div>
          </div>
        )}
      </section>

      <footer className="mt-4 pt-2 border-t border-dashed border-line text-[10px] text-muted text-center">
        ※ 본 보고서는 이용자가 작성한 모의 이용계획과 대화 기록을 바탕으로 생성된 상담 참고 자료이며, 실제 급여 자격 및 지원 금액은 담당 기관의 최종 심사를 통해 확정됩니다.
      </footer>
    </article>
  );
};
