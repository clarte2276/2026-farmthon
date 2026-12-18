import { formatWon } from "./api/client";
import type { PlanItem, PolicyCitation } from "./api/planable";

type PricedItem = Pick<PlanItem, "unit_price" | "unit_label">;
export const PENDING_COST = "비용 확인 필요";
export const PENDING_COST_NOTE = "비용을 확인하지 못한 항목은 총 사용 예정 금액과 남은 예산 계산에 넣지 않았어요.";

export function unitCostLabel(item: PricedItem): string {
  if (item.unit_price == null) return PENDING_COST;
  if (item.unit_price === 0) return item.unit_label === "연계" ? "지원 제도 연계" : "본인부담 0원";
  return `${item.unit_label}당 ${formatWon(item.unit_price)}`;
}

export function itemCostLabel(item: PricedItem, count: number): string {
  return item.unit_price == null ? PENDING_COST : formatWon(item.unit_price * count);
}

export function hasPendingCosts(items: (PricedItem & { count: number })[], counts?: number[]): boolean {
  return items.some((item, i) => item.unit_price == null && (counts?.[i] ?? item.count) > 0);
}

export function limitPlanCounts(items: PlanItem[], requested: number[]): number[] {
  const counts = items.map((item, i) => Math.min(item.max_count ?? Infinity, Math.max(0, requested[i] ?? item.count)));
  let experiences = 2;
  items.forEach((item, i) => {
    if (item.count_kind !== "experience") return;
    counts[i] = Math.min(counts[i], experiences);
    experiences -= counts[i];
  });
  let trips = items.reduce((sum, item, i) => sum + (item.count_kind === "regular" || item.count_kind === "experience" ? counts[i] : 0), 0);
  items.forEach((item, i) => {
    if (item.count_kind !== "mobility") return;
    counts[i] = Math.min(counts[i], trips);
    trips -= counts[i];
  });
  return counts;
}

export const SOURCE_TYPE_META: Record<
  PlanItem["source_type"],
  { label: string; badgeClass: string }
> = {
  activity: { label: "활동·교육", badgeClass: "bg-peach text-pri border-acc/35" },
  assistive_device: { label: "보조기기", badgeClass: "bg-sky-50 text-sky-800 border-sky-300" },
  welfare_service: { label: "복지서비스", badgeClass: "bg-mint text-trust border-trust/30" },
};

export function citationLabel(citation: PolicyCitation): string {
  return `${citation.program_name || "사업 안내"}${citation.page_num ? ` · ${citation.page_num}쪽` : ""}`;
}