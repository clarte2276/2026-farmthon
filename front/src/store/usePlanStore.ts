import { create } from "zustand";
import { ApiError } from "../api/client";
import { createSession, getSession, type SessionState } from "../api/planable";

export type WizardStep = "1a" | "1b" | "2" | "3" | "4" | "5" | "6";

const SESSION_KEY = "planable_session_id";
const BIG_FONT_KEY = "planable_big_font";
let initializing = false;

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
    if (initializing) return;
    initializing = true;
    set({ bootstrapping: true });
    try {
      const savedId = localStorage.getItem(SESSION_KEY);
      const saved = savedId ? await getSession(savedId).catch((err) => {
        if (err instanceof ApiError && err.errorCode === "SESSION_NOT_FOUND") return null;
        throw err;
      }) : null;
      const s = saved ?? await createSession();
      localStorage.setItem(SESSION_KEY, s.session_id);
      get().setSession(s);
      set({
        step: stepFromSession(s),
        selectedCandidateIds: s.selected_candidate_ids.length > 0
          ? s.selected_candidate_ids
          : s.candidates.slice(0, 3).map((c) => c.id),
      });
    } catch {
      get().showToast("백엔드 서버에 연결할 수 없어요. 서버가 켜져 있는지 확인해 주세요.");
    } finally {
      initializing = false;
      set({ bootstrapping: false });
    }
  },

  resetSession: async () => {
    set({ bootstrapping: true });
    try {
      const s = await createSession();
      localStorage.setItem(SESSION_KEY, s.session_id);
      get().setSession(s);
      set({ step: "1a" });
    } catch {
      get().showToast("새 계획을 시작하지 못했어요. 기존 계획은 그대로 남아 있어요.");
    } finally {
      set({ bootstrapping: false });
    }
  },

  setSession: (s) => {
    const idx = s.active_plan_index;
    const plan = s.plans[idx];
    const candidateIds = new Set(s.candidates.map((c) => c.id));
    set({
      session: s,
      selectedCandidateIds: get().selectedCandidateIds.filter((id) => candidateIds.has(id)),
      activePlanIndex: idx,
      simCounts: plan?.items.map((it) => it.count) ?? [],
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
