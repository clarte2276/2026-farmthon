import React, { useEffect, useLayoutEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { MobileShell } from "./components/layout/MobileShell";
import { SharedPlanPage } from "./pages/SharedPlanPage";
import { Step01BudgetPage } from "./pages/Step01BudgetPage";
import { Step01ProfilePage } from "./pages/Step01ProfilePage";
import { Step02VisionChatPage } from "./pages/Step02VisionChatPage";
import { Step03CandidatesPage } from "./pages/Step03CandidatesPage";
import { Step04PlansPage } from "./pages/Step04PlansPage";
import { Step05SimulatePage } from "./pages/Step05SimulatePage";
import { Step06FinalPlanPage } from "./pages/Step06FinalPlanPage";
import { usePlanStore } from "./store/usePlanStore";

function parseShareCode(): string | null {
  const m = window.location.pathname.match(/^\/shared\/([A-Za-z0-9]{8}|[A-Za-z2-7]{16})\/?$/);
  return m ? m[1] : null;
}

export const App: React.FC = () => {
  const [shareCode, setShareCode] = useState<string | null>(() => parseShareCode());
  const { step, bootstrapping, session, initSession } = usePlanStore();

  useEffect(() => {
    const title = import.meta.env.VITE_APP_TITLE;
    if (title) document.title = title;
  }, []);

  useEffect(() => {
    const onPopState = () => setShareCode(parseShareCode());
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  useEffect(() => {
    if (!shareCode) {
      initSession();
    }
  }, [shareCode, initSession]);

  useLayoutEffect(() => {
    window.scrollTo({ top: 0, left: 0, behavior: "auto" });
    document.documentElement.scrollTop = 0;
    document.body.scrollTop = 0;
  }, [step, shareCode]);

  if (shareCode) {
    return (
      <SharedPlanPage
        shareCode={shareCode}
        onGoHome={() => {
          window.history.pushState({}, "", "/");
          setShareCode(null);
        }}
      />
    );
  }

  if (bootstrapping) {
    return (
      <MobileShell hideProgress>
        <div className="py-20 flex flex-col items-center justify-center text-center">
          <Loader2 className="w-8 h-8 text-pri animate-spin mb-3" />
          <p className="text-sm font-bold text-ink">온토리를 준비하고 있어요...</p>
          <p className="text-xs text-muted mt-1">개인예산 모의계획</p>
        </div>
      </MobileShell>
    );
  }

  if (!session) {
    return (
      <MobileShell hideProgress>
        <div className="my-12 rounded-2xl border border-danger/30 bg-dangerBg p-5 text-center">
          <p className="text-sm font-extrabold text-danger">서버에 연결하지 못했어요</p>
          <p className="text-xs text-muted mt-1">
            연결 상태를 확인한 뒤 다시 시도해 주세요.
          </p>
          <button
            type="button"
            onClick={() => initSession()}
            className="touch-btn mt-4 px-5 rounded-xl bg-pri text-white text-xs font-extrabold"
          >
            다시 연결하기
          </button>
        </div>
      </MobileShell>
    );
  }

  switch (step) {
    case "1a":
      return <Step01ProfilePage />;
    case "1b":
      return <Step01BudgetPage />;
    case "2":
      return <Step02VisionChatPage />;
    case "3":
      return <Step03CandidatesPage />;
    case "4":
      return <Step04PlansPage />;
    case "5":
      return <Step05SimulatePage />;
    case "6":
      return <Step06FinalPlanPage />;
    default:
      return <Step01ProfilePage />;
  }
};

export default App;
