import { create } from "zustand";
import { createSession, getSession, type SessionState } from "../api/planable";

export type WizardStep = "1a" | "1b" | "2" | "3" | "4" | "5" | "6";

const SESSION_KEY = "planable_session_id";
const BIG_FONT_KEY = "planable_big_font";

interface PlanStore {
  session: SessionState | null;
  step: WizardStep;
  bootstrapping: boolean;
  bigFont: boolean;
  ttsText: string;
  toast: string | null;
  selectedCandidateIds: string[];
  activePlanIndex: number;
  simCounts: number[];

  initSession: () => Promise<void>;
  resetSession: () => Promise<void>;
  setSession: (s: SessionState) => void;
  setStep: (step: WizardStep) => void;
  toggleBigFont: () => void;
  setTtsText: (txt: string) => void;
  showToast: (msg: string) => void;
  clearToast: () => void;
  setSelectedCandidateIds: (ids: string[]) => void;
  setActivePlanIndex: (idx: number) => void;
  setSimCounts: (counts: number[]) => void;
}

function stepFromSession(s: SessionState): WizardStep {
  if (s.status === "confirmed" || s.current_step >= 6) return "6";
  if (s.current_step === 5 && s.plans.length > 0) return "5";
  if (s.current_step === 4 && s.plans.length > 0) return "4";
  if (s.current_step === 3 && s.candidates.length > 0) return "3";
  if (s.current_step === 2 && (s.budget?.total_limit || 0) > 0) return "2";
  if (s.profile?.primary_disability && s.profile?.sigungu_code) return "1b";
  return "1a";
}

function loadInitialBig(): boolean {
  const saved = localStorage.getItem(BIG_FONT_KEY) === "true";
  document.documentElement.dataset.big = saved ? "true" : "false";
  return saved;
}

export const usePlanStore = create<PlanStore>((set, get) => ({
  session: null,
  step: "1a",
  bootstrapping: true,
  bigFont: loadInitialBig(),
  ttsText: "",
  toast: null,
  selectedCandidateIds: [],
  activePlanIndex: 0,
  simCounts: [],

  initSession: async () => {
    set({ bootstrapping: true });
    const savedId = localStorage.getItem(SESSION_KEY);
    if (savedId) {
      try {
        const s = await getSession(savedId);
        const plan = s.plans[s.active_plan_index || 0];
        set({
          session: s,
          step: stepFromSession(s),
          selectedCandidateIds:
            s.selected_candidate_ids.length > 0
              ? s.selected_candidate_ids
              : s.candidates.slice(0, 3).map((c) => c.id),
          activePlanIndex: s.active_plan_index || 0,
          simCounts: plan ? plan.items.map((it) => it.count) : [],
          bootstrapping: false,
        });
        return;
      } catch {
        localStorage.removeItem(SESSION_KEY);
      }
    }
    try {
      const s = await createSession();
      localStorage.setItem(SESSION_KEY, s.session_id);
      set({
        session: s,
        step: "1a",
        selectedCandidateIds: [],
        activePlanIndex: 0,
        simCounts: [],
        bootstrapping: false,
      });
    } catch {
      set({ bootstrapping: false, toast: "백엔드 서버에 연결할 수 없어요. 서버가 켜져 있는지 확인해 주세요." });
    }
  },

  resetSession: async () => {
    localStorage.removeItem(SESSION_KEY);
    set({ bootstrapping: true });
    const s = await createSession();
    localStorage.setItem(SESSION_KEY, s.session_id);
    set({
      session: s,
      step: "1a",
      selectedCandidateIds: [],
      activePlanIndex: 0,
      simCounts: [],
      bootstrapping: false,
    });
  },

  setSession: (s) => {
    const idx = s.active_plan_index ?? get().activePlanIndex ?? 0;
    const plan = s.plans[idx];
    set({
      session: s,
      activePlanIndex: idx,
      simCounts: plan ? plan.items.map((it) => it.count) : get().simCounts,
    });
  },

  setStep: (step) => {
    window.scrollTo({ top: 0, behavior: "smooth" });
    set({ step });
  },

  toggleBigFont: () => {
    const next = !get().bigFont;
    document.documentElement.dataset.big = next ? "true" : "false";
    localStorage.setItem(BIG_FONT_KEY, String(next));
    set({ bigFont: next });
  },

  setTtsText: (ttsText) => set({ ttsText }),

  showToast: (msg) => {
    set({ toast: msg });
    window.setTimeout(() => {
      if (get().toast === msg) set({ toast: null });
    }, 3500);
  },

  clearToast: () => set({ toast: null }),

  setSelectedCandidateIds: (selectedCandidateIds) => set({ selectedCandidateIds }),

  setActivePlanIndex: (idx) => {
    const s = get().session;
    const plan = s?.plans[idx];
    set({
      activePlanIndex: idx,
      simCounts: plan ? plan.items.map((it) => it.count) : [],
    });
  },

  setSimCounts: (simCounts) => set({ simCounts }),
}));
