import React from "react";
import { Volume2, VolumeX, Type } from "lucide-react";
import { usePlanStore, type WizardStep } from "../../store/usePlanStore";
import { useSpeechTTS } from "../../hooks/useSpeechTTS";

const STEP_INDEX: Record<WizardStep, number> = {
  "1a": 1,
  "1b": 1,
  "2": 2,
  "3": 3,
  "4": 4,
  "5": 5,
  "6": 6,
};

interface MobileShellProps {
  children: React.ReactNode;
  footer?: React.ReactNode;
  stepNum?: number;
  hideProgress?: boolean;
}

export const MobileShell: React.FC<MobileShellProps> = ({
  children,
  footer,
  stepNum,
  hideProgress = false,
}) => {
  const { step, bigFont, toggleBigFont, ttsText, toast, clearToast } = usePlanStore();
  const { speaking, toggle } = useSpeechTTS();
  const current = stepNum ?? STEP_INDEX[step];

  return (
    <div className="mobile-shell relative">
      {/* Top sticky accessibility header */}
      <header className="no-print sticky top-0 z-30 bg-white/95 backdrop-blur border-b border-line px-4 py-2.5">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 font-extrabold text-[1rem] tracking-tight text-ink">
            <span className="inline-grid place-items-center w-6 h-6 rounded-md bg-acc text-white text-xs font-black">
              P
            </span>
            <span>플랜에이블</span>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => toggle(ttsText || "플랜에이블 개인예산 모의계획 서비스입니다.")}
              aria-pressed={speaking}
              className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-full text-xs font-bold border transition ${
                speaking
                  ? "bg-pri text-white border-pri"
                  : "bg-peach text-pri border-acc/40 hover:border-acc"
              }`}
            >
              {speaking ? <VolumeX className="w-3.5 h-3.5" /> : <Volume2 className="w-3.5 h-3.5" />}
              <span>{speaking ? "멈추기" : "읽어주기"}</span>
            </button>

            <button
              type="button"
              onClick={toggleBigFont}
              aria-pressed={bigFont}
              className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-full text-xs font-bold border transition ${
                bigFont
                  ? "bg-ink text-white border-ink"
                  : "bg-canvas text-ink border-line hover:border-ink/40"
              }`}
            >
              <Type className="w-3.5 h-3.5" />
              <span>큰 글씨</span>
            </button>
          </div>
        </div>

        {/* 6-step progress bar */}
        {!hideProgress && (
          <div className="flex gap-1 mt-2.5" aria-label={`6단계 중 ${current}단계`}>
            {[1, 2, 3, 4, 5, 6].map((n) => (
              <span
                key={n}
                className={`flex-1 h-1 rounded-full transition-colors ${
                  n <= current ? "bg-acc" : "bg-line"
                }`}
              />
            ))}
          </div>
        )}
      </header>

      {/* Toast alert */}
      {toast && (
        <div
          role="alert"
          onClick={clearToast}
          className="no-print fixed top-16 left-1/2 -translate-x-1/2 z-50 w-[90%] max-w-[400px] bg-ink text-white text-xs font-medium px-4 py-3 rounded-xl shadow-lg cursor-pointer"
        >
          {toast}
        </div>
      )}

      {/* Main scrollable content */}
      <main className="flex-1 px-4 pt-4 pb-6">{children}</main>

      {/* Sticky bottom CTA bar */}
      {footer && (
        <div className="no-print sticky bottom-0 z-20 bg-white/95 backdrop-blur border-t border-line px-4 pt-3 safe-bottom">
          {footer}
        </div>
      )}
    </div>
  );
};
