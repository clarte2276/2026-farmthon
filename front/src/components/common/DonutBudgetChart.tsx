import React from "react";
import { formatWon } from "../../api/client";

interface DonutBudgetChartProps {
  used: number;
  target: number;
}

export const DonutBudgetChart: React.FC<DonutBudgetChartProps> = ({ used, target }) => {
  const pct = target > 0 ? Math.round((used / target) * 100) : 0;
  const clamped = Math.min(100, Math.max(0, pct));
  const overflow = used > target;
  const remaining = target - used;

  const r = 42;
  const circ = 2 * Math.PI * r;
  const dash = circ - (clamped / 100) * circ;

  return (
    <div className="flex items-center gap-4 bg-canvas border border-line rounded-2xl p-4">
      <div className="relative w-24 h-24 shrink-0">
        <svg viewBox="0 0 100 100" className="w-full h-full -rotate-90">
          <circle
            cx="50"
            cy="50"
            r={r}
            fill="none"
            stroke="var(--peach)"
            strokeWidth="10"
          />
          <circle
            cx="50"
            cy="50"
            r={r}
            fill="none"
            stroke={overflow ? "var(--rose)" : "var(--acc)"}
            strokeWidth="10"
            strokeLinecap="round"
            strokeDasharray={circ}
            strokeDashoffset={dash}
            className="transition-all duration-500"
          />
        </svg>
        <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
          <span className={`text-base font-extrabold ${overflow ? "text-danger" : "text-ink"}`}>
            {pct}%
          </span>
          <span className="text-[10px] text-muted">예산 사용</span>
        </div>
      </div>

      <div className="flex-1 space-y-1.5 text-xs">
        <div className="flex justify-between">
          <span className="text-muted">희망 예산</span>
          <span className="font-bold text-ink">{formatWon(target)}</span>
        </div>
        <div className="flex justify-between">
          <span className="text-muted">사용 예정</span>
          <span className="font-extrabold text-pri">{formatWon(used)}</span>
        </div>
        <div className="pt-1 border-t border-line flex justify-between">
          <span className="text-muted">{overflow ? "초과 금액" : "남은 예산"}</span>
          <span className={`font-extrabold ${overflow ? "text-danger" : "text-trust"}`}>
            {overflow ? `-${formatWon(Math.abs(remaining))}` : formatWon(remaining)}
          </span>
        </div>
      </div>
    </div>
  );
};
