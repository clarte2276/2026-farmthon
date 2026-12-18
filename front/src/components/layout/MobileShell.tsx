import React, { useEffect, useLayoutEffect, useRef } from "react";
import { Volume2, VolumeX, Type } from "lucide-react";
import ontoriLogo from "../../assets/ontori-logo.png";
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
  onBrandClick?: () => void;
}

export const MobileShell: React.FC<MobileShellProps> = ({
  children,
  footer,
  stepNum,
  hideProgress = false,
  onBrandClick,
}) => {
  const { step, resetSession, bigFont, toggleBigFont, ttsText, toast, clearToast } = usePlanStore();
  const { speaking, toggle, stop } = useSpeechTTS();
  const current = stepNum ?? STEP_INDEX[step];
  const headerRef = useRef<HTMLElement>(null);

  useLayoutEffect(() => {
    const header = headerRef.current;
    if (!header) return;
    const syncHeight = () => header.parentElement?.style.setProperty(
      "--header-height", `${Math.ceil(header.getBoundingClientRect().height)}px`,
    );
    syncHeight();
    const observer = new ResizeObserver(syncHeight);
    observer.observe(header);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    stop();
  }, [step, stop]);

  return (
    <div className="mobile-shell relative">
      {/* Top sticky accessibility header */}
      <header ref={headerRef} className="no-print sticky top-0 z-30 bg-white/95 backdrop-blur border-b border-line px-4 py-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <button
            type="button"
            onClick={() => (onBrandClick ? onBrandClick() : resetSession())}
            aria-label="온토리 처음부터 다시 시작"
            className="flex items-center gap-1.5 font-extrabold text-[1rem] tracking-tight text-ink whitespace-nowrap rounded-lg py-0.5 pr-1.5 -ml-1 pl-1 hover:bg-peach/70 active:scale-[0.98] transition"
          >
            <img
              src={ontoriLogo}
              alt=""
              className="w-7 h-7 object-contain shrink-0"
            />
            <span>온토리</span>
          </button>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => toggle(ttsText || "온토리 개인예산 모의계획 서비스입니다.")}
              aria-pressed={speaking}
              className={`inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-full text-xs font-bold border whitespace-nowrap transition ${
                bigFont ? "min-h-[48px] px-3" : ""
              } ${
                speaking
                  ? "bg-pri text-white border-pri"
                  : "bg-peach text-pri border-acc/40 hover:border-acc"
              }`}
            >
              {speaking ? <VolumeX className="w-3.5 h-3.5 shrink-0" /> : <Volume2 className="w-3.5 h-3.5 shrink-0" />}
              <span>{speaking ? "멈추기" : "읽어주기"}</span>
            </button>

            <button
              type="button"
              onClick={toggleBigFont}
              aria-pressed={bigFont}
              className={`inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-full text-xs font-bold border whitespace-nowrap transition ${
                bigFont ? "min-h-[48px] px-3" : ""
              } ${
                bigFont
                  ? "bg-ink text-white border-ink"
                  : "bg-canvas text-ink border-line hover:border-ink/40"
              }`}
            >
              <Type className="w-3.5 h-3.5 shrink-0" />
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
