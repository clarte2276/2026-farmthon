import React from "react";
import type { PlanOption } from "../../api/planable";

const STRATEGY_LABEL: Record<PlanOption["strategy"], string> = {
  balanced: "균형 있게",
  focused: "핵심 중심",
  light: "가볍게 60%",
};

interface PlanTabsProps {
  plans: PlanOption[];
  activeIndex: number;
  disabled?: boolean;
  onSelect: (index: number) => void;
  className?: string;
}

export const PlanTabs: React.FC<PlanTabsProps> = ({
  plans,
  activeIndex,
  disabled = false,
  onSelect,
  className = "",
}) => (
  <div className={`grid grid-cols-3 gap-1.5 ${className}`}>
    {plans.map((p, idx) => (
      <button
        key={idx}
        type="button"
        aria-pressed={activeIndex === idx}
        disabled={disabled}
        onClick={() => onSelect(idx)}
        className={`touch-btn px-2 py-2 rounded-xl border text-center transition ${
          activeIndex === idx
            ? "bg-pri text-white border-pri shadow-sm"
            : "bg-white text-ink border-line hover:bg-canvas"
        }`}
      >
        <div className="text-[11px] font-extrabold">조합 {idx + 1}</div>
        <div
          className={`text-[10px] truncate mt-0.5 ${
            activeIndex === idx ? "text-white/90" : "text-muted"
          }`}
        >
          {STRATEGY_LABEL[p.strategy] ?? "맞춤 조합"}
        </div>
      </button>
    ))}
  </div>
);
