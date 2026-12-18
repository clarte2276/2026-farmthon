import type { PlanItem } from "../../api/planable";
import { hasPendingCosts, itemCostLabel, PENDING_COST_NOTE } from "../../planPresentation";

type Expense = Pick<PlanItem, "title" | "count" | "unit_label" | "unit_price">;

export function PlanExpenses({ items }: { items: Expense[] }) {
  const active = items.filter((item) => item.count > 0);
  return (
    <div className="space-y-2.5 text-xs">
      {active.map((item, i) => (
        <div key={i} className="print-keep flex items-start justify-between gap-2">
          <div>
            <span className="font-bold text-ink">{item.title}</span>
            <span className="ml-1.5 text-muted">{item.count}{item.unit_label}</span>
          </div>
          <span className="shrink-0 font-extrabold text-ink">{itemCostLabel(item, item.count)}</span>
        </div>
      ))}
      {hasPendingCosts(active) && <p className="leading-relaxed text-muted">{PENDING_COST_NOTE}</p>}
    </div>
  );
}