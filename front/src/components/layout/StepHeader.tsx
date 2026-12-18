import React from "react";
import { ChevronLeft } from "lucide-react";

interface StepHeaderProps {
  stepCode: string;
  stepLabel: string;
  title: string;
  subtitle?: string;
  onBack?: () => void;
}

export const StepHeader: React.FC<StepHeaderProps> = ({
  stepCode,
  stepLabel,
  title,
  subtitle,
  onBack,
}) => {
  return (
    <div className="mb-4">
      <div className="flex items-center justify-between text-xs text-muted mb-1">
        <span className="inline-flex items-center gap-1.5 font-bold text-pri">
          <span className="px-1.5 py-0.5 rounded bg-peach text-pri font-extrabold">{stepCode}</span>
          <span>{stepLabel}</span>
        </span>
        {onBack && (
          <button
            type="button"
            onClick={onBack}
            className="no-print inline-flex items-center gap-0.5 text-xs font-semibold text-muted hover:text-ink py-1 px-1.5 rounded-lg"
          >
            <ChevronLeft className="w-3.5 h-3.5" />
            이전
          </button>
        )}
      </div>
      <h1 className="text-[1.35rem] font-extrabold text-ink leading-snug tracking-tight">{title}</h1>
      {subtitle && <p className="text-xs text-muted mt-1 leading-relaxed">{subtitle}</p>}
    </div>
  );
};
