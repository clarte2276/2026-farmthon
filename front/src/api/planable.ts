import { apiFetch, streamSSE } from "./client";

export interface PolicyCitation {
  chunk_id?: string;
  program_name?: string;
  page_num?: string | null;
  summary?: string;
}

export interface CandidateItem {
  id: string;
  title: string;
  category: string;
  source_type: "activity" | "assistive_device" | "welfare_service";
  description: string;
  unit_price: number | null;
  unit_label: string;
  schedule_hint?: string;
  expected_gain?: string;
  related_to_vision?: boolean;
  ontology_badges: string[];
  device_id?: string | null;
  service_id?: string | null;
  policy_citation?: PolicyCitation | null;
}

export interface PlanItem {
  candidate_id: string;
  title: string;
  source_type: "activity" | "assistive_device" | "welfare_service";
  unit_price: number | null;
  count: number;
  unit_label: string;
  ontology_badges: string[];
  max_count?: number;
  count_kind?: "regular" | "experience" | "mobility" | "single";
}

export interface PlanOption {
  name: string;
  strategy: "balanced" | "focused" | "light";
  description: string;
  tags: string[];
  items: PlanItem[];
  expected_changes: string[];
  total_cost: number;
  remaining_budget: number;
  usage_pct: number;
  last_changed_indices?: number[];
}

export interface WarningItem {
  code: string;
  level: string;
  title: string;
  message: string;
}

export interface ChecklistItem {
  rule_id: string;
  severity: "success" | "info" | "warning" | "error";
  title: string;
  detail: string;
}

export type AgentResponseSource = "openrouter" | "local_rules";

export interface ChatMessageItem {
  id?: number;
  step: "vision" | "simulation";
  role: "user" | "assistant";
  content: string;
  metadata?: { response_source?: AgentResponseSource };
  created_at?: string | null;
}

export interface SessionState {
  session_id: string;
  status: string;
  current_step: number;
  profile: {
    writer_role: string;
    birth_date: string;
    age: number | null;
    sido: string;
    sigungu: string;
    sigungu_code: string;
    welfare_center: string;
    primary_disability: string;
    secondary_disabilities: string[];
    severity: "중증" | "경증";
    income_bracket: "basic_livelihood" | "near_poverty" | "general";
  };
  budget: {
    vouchers?: {
      id: "activity" | "day" | "after" | "rehab";
      selected: boolean;
      option: string;
      mode: string;
      manual_amount?: number | null;
      resolved_monthly_krw?: number | null;
    }[];
    eligibility?: Record<string, { eligible: boolean; reason: string }>;
    monthly_voucher_total?: number;
    unknown_voucher_count?: number;
    conversion_ratio?: number;
    months?: number;
    monthly_limit?: number;
    total_limit?: number;
    target_budget?: number;
    target_pct?: number;
  };
  ontology_context: Record<string, any>;
  warnings: WarningItem[];
  vision_summary: {
    keywords?: string[];
    goals?: string[];
    needs?: string[];
    ready_for_candidates?: boolean;
    turn_count?: number;
  };
  chat_messages: ChatMessageItem[];
  candidates: CandidateItem[];
  selected_candidate_ids: string[];
  plans: PlanOption[];
  active_plan_index: number;
  policy_checklist: ChecklistItem[];
  policy_citations: PolicyCitation[];
  share_code?: string | null;
}

export const createSession = () => apiFetch<SessionState>("/sessions", { method: "POST" });

export const getCurrentSession = () => apiFetch<SessionState>("/sessions/current");

export const getSession = (sessionId: string) => apiFetch<SessionState>(`/sessions/${sessionId}`);

export const saveProfile = (sessionId: string, payload: Record<string, any>) =>
  apiFetch<SessionState>(`/sessions/${sessionId}/profile`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });

export const saveBudget = (sessionId: string, payload: Record<string, any>) =>
  apiFetch<SessionState>(`/sessions/${sessionId}/budget`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });

export const streamVisionChat = (
  sessionId: string,
  message: string,
  onEvent: (event: string, data: any) => void,
) => streamSSE(`/agent/${sessionId}/vision/chat?stream=true`, { message }, onEvent);

export const streamRecommendCandidates = (
  sessionId: string,
  onEvent: (event: string, data: any) => void,
) => streamSSE(`/agent/${sessionId}/candidates/recommend?stream=true`, undefined, onEvent);

export const composePlans = (sessionId: string, selectedCandidateIds: string[]) =>
  apiFetch<{
    session_id: string;
    plans: PlanOption[];
    active_plan_index: number;
    budget_valid: boolean;
    budget_overflow_amount: number;
    assistant_reply: string;
    response_source?: AgentResponseSource;
  }>(`/agent/${sessionId}/plans/compose`, {
    method: "POST",
    body: JSON.stringify({ selected_candidate_ids: selectedCandidateIds }),
  });

export const modifyPlan = (
  sessionId: string,
  activePlanIndex: number,
  request: string,
  currentCounts: number[],
) =>
  apiFetch<{
    session_id: string;
    active_plan_index: number;
    session: SessionState;
    plan: PlanOption;
    plans: PlanOption[];
    budget_valid: boolean;
    budget_overflow_amount: number;
    warnings: WarningItem[];
    assistant_reply: string;
    response_source?: AgentResponseSource;
  }>(`/agent/${sessionId}/plans/modify`, {
    method: "POST",
    body: JSON.stringify({
      active_plan_index: activePlanIndex,
      request,
      current_counts: currentCounts,
    }),
  });

export const finalizePlan = (
  sessionId: string,
  activePlanIndex: number,
  finalCounts: number[],
) =>
  apiFetch<{
    session: SessionState;
    share_code: string;
    policy_checklist: ChecklistItem[];
    policy_citations: PolicyCitation[];
  }>(`/agent/${sessionId}/plans/finalize`, {
    method: "POST",
    body: JSON.stringify({
      active_plan_index: activePlanIndex,
      final_counts: finalCounts,
    }),
  });

export const fetchExportText = (sessionId: string) =>
  apiFetch<{ session_id: string; share_code: string | null; text: string }>(`/plans/${sessionId}/export-text`);

export const fetchSharedPlan = (shareCode: string) =>
  apiFetch<{
    share_code: string;
    created_at: string | null;
    expires_at: string | null;
    snapshot: {
      budget: Pick<SessionState["budget"], "months" | "target_budget" | "total_limit">;
      plan: (Pick<PlanOption, "name" | "total_cost" | "remaining_budget"> & {
        items: Pick<PlanItem, "title" | "count" | "unit_label" | "unit_price">[];
      }) | null;
    };
  }>(`/plans/shared/${encodeURIComponent(shareCode)}`);
