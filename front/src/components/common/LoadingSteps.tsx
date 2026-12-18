import React from "react";
import { CheckCircle2, Circle, Loader2 } from "lucide-react";
import { OntoriLoading } from "./Ontori";

export interface ProgressStepItem {
  step: number;
  label: string;
  status: "pending" | "active" | "done";
}

interface LoadingStepsProps {
  title: string;
  subtitle: string;
  steps: ProgressStepItem[];
  variant?: "load" | "jump";
}

export const LoadingSteps: React.FC<LoadingStepsProps> = ({
  title,
  subtitle,
  steps,
  variant = "load",
}) => {
  return (
    <div className="py-10 flex flex-col items-center text-center">
      <OntoriLoading variant={variant} />
      <h2 className="text-lg font-extrabold text-ink">{title}</h2>
      <p className="text-xs text-muted mt-1 max-w-[280px]">{subtitle}</p>

      <div className="w-full mt-6 bg-canvas border border-line rounded-2xl p-4 space-y-3 text-left">
        {steps.map((s) => (
          <div key={s.step} className="flex items-center justify-between gap-2 text-xs">
            <span
              className={
                s.status === "done"
                  ? "text-trust font-bold"
                  : s.status === "active"
                    ? "text-pri font-extrabold"
                    : "text-muted"
              }
            >
              {s.step}. {s.label}
            </span>
            {s.status === "done" ? (
              <CheckCircle2 className="w-4 h-4 text-trust shrink-0" />
            ) : s.status === "active" ? (
              <Loader2 className="w-4 h-4 text-pri animate-spin motion-reduce:animate-none shrink-0" />
            ) : (
              <Circle className="w-4 h-4 text-line shrink-0" />
            )}
          </div>
        ))}
      </div>
    </div>
  );
};
