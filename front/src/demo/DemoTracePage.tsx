import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  Activity, ArrowRight, BrainCircuit, Check, CircleAlert,
  Database, GitBranch, Loader2, Radio, RotateCcw, ShieldCheck, Workflow,
} from "lucide-react";
import { apiFetch } from "../api/client";
import "../styles/demoTrace.css";

type OntologyRule = { code: string; condition: string; label: string; count?: number };
type OntologyFact = { label: string; value: string };
type OntologyItem = { id: string; name: string; meta: string; tags?: string[]; linked?: string[] };
type OntologyStep = {
  id: string; title: string; source_class: string; predicate: string; target_class: string;
  filter: string; scanned: number; matched: number; returned?: number;
  subclass_counts?: { nhis?: number; kead?: number; mohw?: number };
  inferred_rules?: OntologyRule[]; facts?: OntologyFact[]; items?: OntologyItem[]; effect?: string;
};
type OntologyTrace = {
  source_node: string;
  query: { region?: string; disability?: string; income?: string; keywords?: string[]; rag_query?: string };
  steps: OntologyStep[];
  triggered_rules: OntologyRule[];
  active_layers: string[];
};
type TraceEvent = {
  seq: number; timestamp: number; kind: string; stage: string; run_id: string;
  node?: string; node_run_id?: string; duration_ms?: number; decision?: string;
  handoff_to?: string; rules?: string[]; details?: Record<string, unknown>;
  ontology?: OntologyTrace; error?: string;
};
type OntologyStats = {
  regions: number; pilot_regions_r1: number; high_livability_regions_r2: number; moderate_gap_regions_r3: number;
  disabilities: number; coverage_gap_types_r7: number;
  devices: number; inspection_devices_r4: number; low_income_zero_devices_r5: number; high_cost_preapproval_r6: number;
  nhis_devices?: number; kead_devices?: number; mohw_devices?: number;
  services: number; rules: number; poi_clusters: number; personas: number; pilot_beneficiaries_r8: number;
  policy_chunks: number; total_individuals: number; total_edges: number;
};
type Graph = {
  nodes: string[];
  edges: { source: string; target: string; conditional: boolean }[];
  ontology_stats?: OntologyStats;
};
type Feed = { scope: string; cursor: number; events: TraceEvent[]; langsmith_enabled: boolean; project: string };
type NodeStatus = "active" | "done" | "error";
type OntologyRun = {
  run_id: string;
  stage: string;
  timestamp: number;
  nodes: string[];
  query: OntologyTrace["query"];
  steps: (OntologyStep & { source_node: string })[];
  triggered_rules: OntologyRule[];
  active_layers: string[];
};
type MeasuredEdge = { key: string; d: string; conditional?: boolean; refEdge?: boolean };

const STAGES = [
  ["validate_profile", "이용자·예산"], ["vision_chat", "희망 상담"],
  ["recommend_candidates", "후보 추천"], ["compose_plans", "조합 생성"],
  ["modify_plan", "계획 조정"], ["finalize_plan", "정책 확인"],
  ["counselor_report", "상담 보고서"],
] as const;

const NODES: Record<string, { name: string; description: string; group: string }> = {
  supervisor: { name: "단계 조율", description: "요청 분배", group: "dispatch" },
  profile_validator: { name: "이용 조건 확인", description: "지역·장애·자격", group: "intake" },
  vision_interviewer: { name: "희망 활동 상담", description: "목표·관심사", group: "intake" },
  policy_grounder: { name: "최종 정책 확인", description: "절차·출처 정리", group: "intake" },
  counselor_analyst: { name: "상담 보고서", description: "상담사용 요약", group: "intake" },
  ontology_enricher: { name: "온톨로지 탐색", description: "내부 지식·문서", group: "knowledge" },
  candidate_recommender: { name: "맞춤 후보 고르기", description: "활동·기기·서비스", group: "knowledge" },
  candidate_reviewer: { name: "빠진 내용 점검", description: "누락·근거 확인", group: "knowledge" },
  recommendation_supervisor: { name: "추천 마무리", description: "보완 또는 완료", group: "knowledge" },
  candidate_policy_retriever: { name: "정책 근거 보완", description: "부족한 출처 검색", group: "knowledge" },
  plan_composer: { name: "예산 조합 만들기", description: "3가지 계획 구성", group: "planning" },
  plan_modifier: { name: "계획 내용 바꾸기", description: "수정 요청 반영", group: "planning" },
  budget_guard: { name: "예산 한도 확인", description: "금액·횟수 검사", group: "planning" },
};

const LEFT_NODES = ["profile_validator", "vision_interviewer", "policy_grounder", "counselor_analyst"] as const;
const REC_CHAIN = ["candidate_recommender", "candidate_reviewer", "recommendation_supervisor", "candidate_policy_retriever"] as const;
const RIGHT_NODES = ["plan_composer", "plan_modifier", "budget_guard"] as const;
const ONTO_REF_EDGES: [string, string][] = [
  ["profile_validator", "ontology_enricher"],
  ["policy_grounder", "ontology_enricher"],
  ["counselor_analyst", "ontology_enricher"],
  ["candidate_policy_retriever", "ontology_enricher"],
];

// Radial Ontology Graph (OntoGraf-style radial node-link layout in dark theme)
type RadialNodeDef = {
  id: string; name: string; x: number; y: number; r: number;
  tone: "hub" | "core" | "teal" | "rule" | "alert" | "sub";
  statKey?: keyof OntologyStats;
  stepId?: string;
  ruleCode?: string;
  hint: string;
};

const RADIAL_NODES: RadialNodeDef[] = [
  { id: "hub", name: "온톨로지", x: 380, y: 205, r: 25, tone: "hub", statKey: "total_individuals", hint: "장애인 복지·보조기기·정책 통합 지식 그래프" },
  { id: "region", name: "시군구", x: 380, y: 118, r: 15, tone: "core", statKey: "regions", stepId: "region", hint: "전국 시군구 시범지역·인프라 정보" },
  { id: "r1", name: "시범지역", x: 394, y: 34, r: 10.5, tone: "rule", statKey: "pilot_regions_r1", stepId: "region", ruleCode: "R1", hint: "2026 개인예산제 시범사업 대상 지역" },
  { id: "r2", name: "인프라 우수", x: 530, y: 68, r: 10.5, tone: "rule", statKey: "high_livability_regions_r2", stepId: "region", ruleCode: "R2", hint: "장애인 편의시설 A등급 지역" },
  { id: "r3", name: "인프라 보완", x: 636, y: 148, r: 10.5, tone: "rule", statKey: "moderate_gap_regions_r3", stepId: "region", ruleCode: "R3", hint: "이동 지원 우선 고려가 필요한 C등급 지역" },
  { id: "poi", name: "무장애 시설", x: 484, y: 148, r: 14.5, tone: "teal", statKey: "poi_clusters", stepId: "poi", hint: "장애인 화장실·주차·승강기·무장애 관광지" },
  { id: "disability", name: "장애유형", x: 512, y: 222, r: 14.5, tone: "rule", statKey: "disabilities", stepId: "disability", hint: "장애유형별 보조기기·서비스 지원 현황" },
  { id: "r7", name: "건보 사각지대", x: 642, y: 254, r: 11.5, tone: "alert", statKey: "coverage_gap_types_r7", stepId: "disability", ruleCode: "R7", hint: "건강보험 기기 지원이 없어 타기관 안내가 필요한 유형" },
  { id: "device", name: "보조기기", x: 436, y: 290, r: 15.5, tone: "core", statKey: "devices", stepId: "device", hint: "장애유형·소득 기준 맞춤 보조기기" },
  { id: "dev_mohw", name: "복지부 교부", x: 570, y: 336, r: 10.5, tone: "sub", statKey: "mohw_devices", stepId: "device", hint: "보건복지부 저소득층 무료 교부 보조기기" },
  { id: "dev_kead", name: "고용공단", x: 432, y: 368, r: 10.5, tone: "sub", statKey: "kead_devices", stepId: "device", hint: "한국장애인고용공단 보조공학기기 지원" },
  { id: "dev_nhis", name: "건보 급여", x: 296, y: 364, r: 10.5, tone: "sub", statKey: "nhis_devices", stepId: "device", hint: "국민건강보험공단 장애인보조기기 급여" },
  { id: "r4", name: "검수 필수", x: 152, y: 326, r: 10.5, tone: "rule", statKey: "inspection_devices_r4", stepId: "device", ruleCode: "R4", hint: "구입 후 전문의 확인(검수)이 필요한 기기" },
  { id: "r5", name: "저소득 0원", x: 102, y: 204, r: 10.5, tone: "teal", statKey: "low_income_zero_devices_r5", stepId: "device", ruleCode: "R5", hint: "기초수급·차상위 본인부담 0원 지원 기기" },
  { id: "r6", name: "고가 사전승인", x: 142, y: 114, r: 10.5, tone: "teal", statKey: "high_cost_preapproval_r6", stepId: "device", ruleCode: "R6", hint: "100만원 이상 건보 기기 구입 전 승인 필요" },
  { id: "service", name: "복지서비스", x: 324, y: 286, r: 14.5, tone: "core", statKey: "services", stepId: "service", hint: "중앙부처·지자체 장애인 공적 복지서비스" },
  { id: "rag", name: "정책 원문", x: 200, y: 258, r: 13.5, tone: "teal", statKey: "policy_chunks", stepId: "rag", hint: "개인예산제·보조기기 공식 사업안내 근거 문서" },
  { id: "rule", name: "건보 규칙", x: 266, y: 198, r: 14.5, tone: "core", statKey: "rules", stepId: "rule", hint: "건강보험 보조기기 처방·승인·검수 절차 규칙" },
  { id: "persona", name: "이용자", x: 276, y: 128, r: 14.5, tone: "core", statKey: "personas", stepId: "region", hint: "이용자 거주지·장애·소득 조건 연결" },
  { id: "r8", name: "시범 대상자", x: 242, y: 46, r: 10.5, tone: "rule", statKey: "pilot_beneficiaries_r8", stepId: "region", ruleCode: "R8", hint: "시범지역 거주 개인예산제 참여 대상자" },
];

const RADIAL_MAP = Object.fromEntries(RADIAL_NODES.map(n => [n.id, n])) as Record<string, RadialNodeDef>;

const RADIAL_EDGES: [string, string][] = [
  ["hub", "region"], ["hub", "poi"], ["hub", "disability"], ["hub", "device"],
  ["hub", "service"], ["hub", "rule"], ["hub", "persona"], ["hub", "rag"],
  ["region", "r1"], ["region", "r2"], ["region", "r3"], ["region", "poi"],
  ["persona", "r8"],
  ["disability", "r7"], ["disability", "device"],
  ["device", "dev_mohw"], ["device", "dev_kead"], ["device", "dev_nhis"],
  ["device", "r4"], ["device", "r5"], ["device", "r6"], ["device", "rule"],
];

const LIVE_RADIAL_BY_NODE: Record<string, string[]> = {
  profile_validator: ["hub", "region", "poi", "disability", "persona"],
  ontology_enricher: ["hub", "device", "service", "rule", "rag"],
  candidate_recommender: ["hub", "device", "service"],
  candidate_policy_retriever: ["hub", "rag"],
  policy_grounder: ["hub", "device", "rule", "rag"],
  counselor_analyst: ["hub", "region", "disability", "rule", "rag"],
};

const DETAIL_LABELS: Record<string, string> = {
  is_pilot_2026_r1: "2026 시범지역", infra_gap_grade: "지역 인프라", coverage_gap_count: "건보 미지원",
  warning_codes: "확인 안내", turn: "상담 차례", keywords: "핵심 관심사", response_source: "응답 방식",
  source: "점검 방식", disability_code: "장애유형", devices_found: "찾은 기기", services_found: "찾은 서비스",
  policy_chunks: "정책 문서", candidate_titles: "추천 후보", selected_count: "선택 활동",
  plan_count: "만든 조합", target_budget: "희망 예산", max_overflow: "예산 초과",
  checklist_count: "필수 확인", citation_count: "정책 출처", assistive_devices: "조회 기기", welfare_services: "조회 서비스",
};

const PRIORITY = ["devices_found", "services_found", "policy_chunks", "plan_count", "target_budget", "max_overflow", "checklist_count", "citation_count", "keywords", "response_source"];
const label = (node?: string) => node === "END" ? "앱에 결과 전달" : node ? NODES[node]?.name ?? node : "대기 중";
const stageLabel = (stage?: string) => STAGES.find(s => s[0] === stage)?.[1] ?? stage ?? "실행";
const duration = (ms?: number) => ms === undefined ? "" : ms >= 1000 ? `${(ms / 1000).toFixed(2)}초` : `${ms}ms`;

type View = {
  current?: TraceEvent;
  result?: TraceEvent;
  nodeResults: Record<string, TraceEvent>;
  statuses: Record<string, NodeStatus>;
  visited: string[];
  active?: string;
  edge?: string;
  model?: string;
  ontologyRuns: OntologyRun[];
  sessionRules: Record<string, OntologyRule>;
  runState: "idle" | "running" | "done" | "error";
  runTime?: number;
};

const emptyView = (): View => ({
  nodeResults: {}, statuses: {}, visited: [], ontologyRuns: [], sessionRules: {}, runState: "idle",
});

function mergeRules(existing: OntologyRule[], incoming: OntologyRule[]): OntologyRule[] {
  const map = new Map(existing.map(r => [r.code, r]));
  for (const r of incoming) map.set(r.code, r);
  return Array.from(map.values());
}

function advance(view: View, event: TraceEvent): View {
  const e = event, node = e.node;
  const next: View = { ...view, current: e };
  if (e.kind === "run_start") {
    return { ...next, nodeResults: {}, statuses: {}, visited: [], active: undefined, model: undefined, edge: undefined, result: undefined, runState: "running", runTime: undefined };
  }
  if (e.kind === "node_start" && node) {
    const previous = view.visited[view.visited.length - 1];
    return { ...next, statuses: { ...view.statuses, [node]: "active" }, active: node, visited: [...view.visited, node], edge: previous ? `${previous}:${node}` : undefined, model: undefined, runState: "running" };
  }
  if (e.kind === "node_end" && node) {
    let ontologyRuns = view.ontologyRuns;
    let sessionRules = view.sessionRules;
    if (e.ontology) {
      const onto = e.ontology;
      const taggedSteps = onto.steps.map(step => ({ ...step, source_node: onto.source_node }));
      const idx = ontologyRuns.findIndex(r => r.run_id === e.run_id);
      if (idx >= 0) {
        const prev = ontologyRuns[idx];
        const updated: OntologyRun = {
          ...prev,
          timestamp: e.timestamp,
          nodes: prev.nodes.includes(onto.source_node) ? prev.nodes : [...prev.nodes, onto.source_node],
          query: { ...prev.query, ...onto.query },
          steps: [...prev.steps, ...taggedSteps],
          triggered_rules: mergeRules(prev.triggered_rules, onto.triggered_rules),
          active_layers: Array.from(new Set([...prev.active_layers, ...onto.active_layers])),
        };
        ontologyRuns = [...ontologyRuns.slice(0, idx), updated, ...ontologyRuns.slice(idx + 1)];
      } else {
        ontologyRuns = [
          ...ontologyRuns,
          {
            run_id: e.run_id, stage: e.stage, timestamp: e.timestamp,
            nodes: [onto.source_node], query: onto.query, steps: taggedSteps,
            triggered_rules: onto.triggered_rules, active_layers: onto.active_layers,
          },
        ].slice(-8);
      }
      const nextRules = { ...sessionRules };
      if (onto.source_node === "profile_validator") {
        for (const k of ["R1", "R2", "R3", "R7", "R8"]) delete nextRules[k];
      } else if (onto.source_node === "ontology_enricher") {
        for (const k of ["R4", "R5", "R6"]) delete nextRules[k];
      }
      for (const r of onto.triggered_rules) nextRules[r.code] = r;
      sessionRules = nextRules;
    }
    return {
      ...next,
      statuses: { ...view.statuses, [node]: "done" },
      nodeResults: { ...view.nodeResults, [node]: e },
      result: e, active: node, model: undefined, ontologyRuns, sessionRules,
    };
  }
  if (e.kind === "model_start") return { ...next, model: node };
  if (e.kind === "model_end" || e.kind === "model_error") return { ...next, model: undefined };
  if (e.kind === "node_error" && node) return { ...next, statuses: { ...view.statuses, [node]: "error" }, model: undefined, runState: "error", result: e };
  if (e.kind === "run_end") return { ...next, runState: "done", active: undefined, model: undefined, runTime: e.duration_ms, edge: undefined };
  if (e.kind === "run_error") return { ...next, runState: "error", active: undefined, model: undefined };
  return next;
}

function formatDetail(key: string, value: unknown): string {
  if (typeof value === "boolean") return value ? "예" : "아니오";
  if (typeof value === "number") return key === "target_budget" || key === "max_overflow" ? `${value.toLocaleString("ko-KR")}원` : value.toLocaleString("ko-KR");
  if (Array.isArray(value)) return value.length ? value.join(" · ") : "없음";
  if (value && typeof value === "object") return Object.entries(value).map(([k, v]) => `${k} → ${v}`).join(" · ") || "없음";
  if (value === "openrouter") return "AI 생성";
  if (value === "local_rules") return "내부 규칙";
  return String(value ?? "없음");
}

function buildRadialSequence(run?: OntologyRun): string[] {
  if (!run) return [];
  const seq: string[] = [];
  const add = (id: string) => { if (RADIAL_MAP[id] && !seq.includes(id)) seq.push(id); };
  add("hub");
  for (const step of run.steps) {
    if (step.id === "region") {
      add("region");
      for (const r of step.inferred_rules ?? []) {
        if (r.code === "R1") add("r1");
        if (r.code === "R2") add("r2");
        if (r.code === "R3") add("r3");
        if (r.code === "R8") { add("persona"); add("r8"); }
      }
    } else if (step.id === "poi") {
      add("poi");
    } else if (step.id === "disability") {
      add("disability");
      if (step.inferred_rules?.some(r => r.code === "R7")) add("r7");
    } else if (step.id === "device") {
      add("disability");
      add("device");
      const sc = step.subclass_counts;
      if (sc?.nhis) add("dev_nhis");
      if (sc?.kead) add("dev_kead");
      if (sc?.mohw) add("dev_mohw");
      for (const r of step.inferred_rules ?? []) {
        if (r.code === "R4") add("r4");
        if (r.code === "R5") add("r5");
        if (r.code === "R6") add("r6");
      }
    } else if (step.id === "service") {
      add("service");
    } else if (step.id === "rule") {
      add("rule");
      for (const r of step.inferred_rules ?? []) {
        const rid = r.code.toLowerCase();
        if (rid === "r8") add("persona");
        add(rid);
      }
    } else if (step.id === "rag") {
      add("rag");
    }
  }
  return seq;
}

type Box = { left: number; right: number; top: number; bottom: number; cx: number; cy: number };

function buildEdgePath(source: string, target: string, boxes: Record<string, Box>, width: number, refEdge?: boolean): string | undefined {
  const a = boxes[source], b = boxes[target];
  if (!a || !b) return;
  const r = (n: number) => Math.round(n * 10) / 10;

  if (refEdge) {
    if (source === "candidate_policy_retriever" && target === "ontology_enricher") {
      return `M${r(a.cx)} ${r(a.top)} V${r(b.bottom + 8)} H${r(b.right - 28)} V${r(b.bottom)}`;
    }
    const targetY = Math.max(b.top + 32, Math.min(b.bottom - 26, a.cy));
    return `M${r(a.right)} ${r(a.cy)} C${r((a.right + b.left) / 2)} ${r(a.cy)} ${r((a.right + b.left) / 2)} ${r(targetY)} ${r(b.left)} ${r(targetY)}`;
  }

  if (source === "supervisor") {
    if (target === "ontology_enricher") return `M${r(a.cx)} ${r(a.bottom)} V${r(b.top)}`;
    if ((LEFT_NODES as readonly string[]).includes(target)) {
      const rail = Math.max(8, b.left - 12);
      return `M${r(a.left)} ${r(a.cy)} H${r(rail)} V${r(b.cy)} H${r(b.left)}`;
    }
    if ((RIGHT_NODES as readonly string[]).includes(target)) {
      const rail = Math.min(width - 8, b.right + 12);
      return `M${r(a.right)} ${r(a.cy)} H${r(rail)} V${r(b.cy)} H${r(b.right)}`;
    }
  }
  if (source === "ontology_enricher" && target === "candidate_recommender") {
    const midY = (a.bottom + b.top) / 2;
    return `M${r(a.cx)} ${r(a.bottom)} V${r(midY)} H${r(b.cx)} V${r(b.top)}`;
  }
  if (
    (source === "candidate_recommender" && target === "candidate_reviewer") ||
    (source === "candidate_reviewer" && target === "recommendation_supervisor") ||
    (source === "recommendation_supervisor" && target === "candidate_policy_retriever")
  ) {
    if (Math.abs(a.cy - b.cy) < 20) return `M${r(a.right)} ${r(a.cy)} H${r(b.left)}`;
    const midY = (a.bottom + b.top) / 2;
    return `M${r(a.cx)} ${r(a.bottom)} V${r(midY)} H${r(b.cx)} V${r(b.top)}`;
  }
  if (source === "recommendation_supervisor" && target === "candidate_recommender") {
    const rail = Math.max(a.bottom, b.bottom) + 11;
    return `M${r(a.cx)} ${r(a.bottom)} V${r(rail)} H${r(b.cx + 10)} V${r(b.bottom)}`;
  }
  if (source === "candidate_policy_retriever" && target === "candidate_recommender") {
    const rail = Math.max(a.bottom, b.bottom) + 19;
    return `M${r(a.cx)} ${r(a.bottom)} V${r(rail)} H${r(b.cx - 10)} V${r(b.bottom)}`;
  }
  if (source === "plan_composer" && target === "budget_guard") {
    const rail = a.left - 11;
    return `M${r(a.left)} ${r(a.cy)} H${r(rail)} V${r(b.cy)} H${r(b.left)}`;
  }
  if (source === "budget_guard" && target === "plan_composer") {
    const rail = Math.min(width - 8, a.right + 10);
    return `M${r(a.right)} ${r(a.cy)} H${r(rail)} V${r(b.cy)} H${r(b.right)}`;
  }
  if (source === "plan_modifier" && target === "budget_guard") {
    return `M${r(a.cx)} ${r(a.bottom)} V${r(b.top)}`;
  }
  return `M${r(a.cx)} ${r(a.bottom)} L${r(b.cx)} ${r(b.top)}`;
}

export function DemoTracePage() {
  const [graph, setGraph] = useState<Graph>();
  const [connected, setConnected] = useState(false);
  const [hasSession, setHasSession] = useState(false);
  const [view, setView] = useState<View>(emptyView);
  const [backlog, setBacklog] = useState(0);
  const [selectedNode, setSelectedNode] = useState<string>();
  const [selectedOntoRunId, setSelectedOntoRunId] = useState<string>();
  const [selectedRadialId, setSelectedRadialId] = useState<string>();
  const [parseIndex, setParseIndex] = useState(0);
  const [replayNonce, setReplayNonce] = useState(0);
  const [svgSize, setSvgSize] = useState({ w: 1000, h: 600 });
  const [measuredEdges, setMeasuredEdges] = useState<MeasuredEdge[]>([]);
  const graphRef = useRef<HTMLDivElement>(null);
  const queue = useRef<TraceEvent[]>([]);
  const scope = useRef("");
  const cursor = useRef(0);
  const playback = useRef<number | undefined>(undefined);
  const prevRunKey = useRef("");

  useEffect(() => {
    document.title = "온토리 에이전트 흐름도";
    let cancelled = false;
    let timer: number | undefined;
    let graphLoaded = false;
    scope.current = ""; cursor.current = 0; queue.current = [];
    const abort = new AbortController();
    const tick = () => {
      if (cancelled) return;
      const event = queue.current.shift();
      setBacklog(queue.current.length);
      if (!event) { playback.current = undefined; return; }
      if (event.kind === "run_start") setSelectedNode(undefined);
      if (event.kind === "node_end" && event.ontology) {
        setSelectedOntoRunId(undefined);
        setSelectedRadialId(undefined);
      }
      setView(v => advance(v, event));
      const fast = queue.current.length > 10;
      const delay = fast ? 55 : event.kind === "node_start" ? 400 : event.kind === "node_end" ? 340 : event.kind === "model_start" ? 400 : 110;
      playback.current = window.setTimeout(tick, delay);
    };
    const poll = async () => {
      try {
        const feed = await apiFetch<Feed>(`/demo/trace?after=${cursor.current}&scope=${encodeURIComponent(scope.current)}`, { signal: abort.signal });
        if (cancelled) return;
        setConnected(true); setHasSession(!!feed.scope);
        if (feed.scope !== scope.current || feed.cursor < cursor.current) {
          scope.current = feed.scope;
          queue.current = [];
          window.clearTimeout(playback.current); playback.current = undefined;
          setSelectedNode(undefined); setSelectedOntoRunId(undefined); setSelectedRadialId(undefined);
          setParseIndex(0); prevRunKey.current = "";
          setView(emptyView());
        }
        cursor.current = feed.cursor;
        if (feed.events.length) {
          queue.current.push(...feed.events);
          if (playback.current === undefined) tick();
          else setBacklog(queue.current.length);
        } else if (queue.current.length === 0) setBacklog(0);
        if (!graphLoaded) {
          const topology = await apiFetch<Graph>("/demo/graph", { signal: abort.signal });
          if (!cancelled) { setGraph(topology); graphLoaded = true; }
        }
      } catch { if (!cancelled) setConnected(false); }
      if (!cancelled) timer = window.setTimeout(poll, 250);
    };
    void poll();
    return () => { cancelled = true; abort.abort(); window.clearTimeout(timer); window.clearTimeout(playback.current); playback.current = undefined; queue.current = []; };
  // The graph topology is immutable for the lifetime of a local backend process.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const latestOntoRun = view.ontologyRuns[view.ontologyRuns.length - 1];
  const ontoRun = (selectedOntoRunId && view.ontologyRuns.find(r => r.run_id === selectedOntoRunId)) || latestOntoRun;
  const radialSeq = buildRadialSequence(ontoRun);
  const runKey = ontoRun ? `${ontoRun.run_id}:${replayNonce}` : "";

  useEffect(() => {
    if (!ontoRun || radialSeq.length === 0) {
      setParseIndex(0);
      prevRunKey.current = "";
      return;
    }
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduced) {
      prevRunKey.current = runKey;
      setParseIndex(radialSeq.length);
      return;
    }
    if (prevRunKey.current !== runKey) {
      prevRunKey.current = runKey;
      setParseIndex(1);
    }
  }, [ontoRun, runKey, radialSeq.length]);

  useEffect(() => {
    if (!ontoRun || parseIndex <= 0 || parseIndex >= radialSeq.length) return;
    const timer = window.setTimeout(() => setParseIndex(i => Math.min(i + 1, radialSeq.length)), 320);
    return () => window.clearTimeout(timer);
  }, [ontoRun, parseIndex, radialSeq.length]);

  useLayoutEffect(() => {
    const el = graphRef.current;
    if (!el) return;
    const measure = () => {
      const root = el.getBoundingClientRect();
      if (!root.width || !root.height) return;
      const boxes: Record<string, Box> = {};
      el.querySelectorAll<HTMLElement>("[data-node-id]").forEach(node => {
        const id = node.dataset.nodeId;
        if (!id) return;
        const r = node.getBoundingClientRect();
        boxes[id] = {
          left: r.left - root.left, right: r.right - root.left,
          top: r.top - root.top, bottom: r.bottom - root.top,
          cx: r.left - root.left + r.width / 2, cy: r.top - root.top + r.height / 2,
        };
      });
      const edges: MeasuredEdge[] = [];
      for (const edge of graph?.edges ?? []) {
        const d = buildEdgePath(edge.source, edge.target, boxes, root.width);
        if (d) edges.push({ key: `${edge.source}:${edge.target}`, d, conditional: edge.conditional });
      }
      for (const [src, dst] of ONTO_REF_EDGES) {
        const d = buildEdgePath(src, dst, boxes, root.width, true);
        if (d) edges.push({ key: `ref:${src}:${dst}`, d, refEdge: true });
      }
      setSvgSize({ w: root.width, h: root.height });
      setMeasuredEdges(edges);
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [graph, runKey, parseIndex, selectedRadialId, view.ontologyRuns.length]);

  const result = (selectedNode && view.nodeResults[selectedNode]) || view.result;
  const stage = view.current?.stage;
  const stageIndex = STAGES.findIndex(s => s[0] === stage);
  const details = Object.entries(result?.details ?? {}).sort(([a], [b]) => {
    const rank = (k: string) => PRIORITY.includes(k) ? PRIORITY.indexOf(k) : 99;
    return rank(a) - rank(b);
  });
  const activeInfo = view.active ? NODES[view.active] : undefined;
  const walked = new Set(view.visited.slice(1).map((n, i) => `${view.visited[i]}:${n}`));

  const stats = graph?.ontology_stats;
  const isWatchingLiveOnto = !selectedOntoRunId && view.runState === "running" && !!view.active && !!LIVE_RADIAL_BY_NODE[view.active];
  const liveRadialSet = new Set(isWatchingLiveOnto && view.active ? LIVE_RADIAL_BY_NODE[view.active] : []);
  const isParsing = !!ontoRun && parseIndex > 0 && parseIndex < radialSeq.length;
  const revealedSet = new Set(radialSeq.slice(0, parseIndex));
  const parsingRadialId = isParsing ? radialSeq[parseIndex - 1] : undefined;
  const ontoBoxActive = view.statuses.ontology_enricher === "active" || isWatchingLiveOnto || isParsing;
  const ontoBoxDone = !ontoBoxActive && (view.statuses.ontology_enricher === "done" || !!ontoRun);

  const stepById = new Map<string, OntologyStep & { source_node: string }>();
  for (const s of ontoRun?.steps ?? []) {
    if (!stepById.has(s.id) || s.id === "rag") stepById.set(s.id, s);
  }
  const devStep = stepById.get("device");
  const ruleMap = new Map((ontoRun?.triggered_rules ?? []).map(r => [r.code, r]));

  // Focused radial node for the inline parsed-items readout bar
  const focusedRadialId = selectedRadialId || parsingRadialId || (radialSeq.length > 1 ? radialSeq[radialSeq.length - 1] : undefined);
  const focusedRadial = focusedRadialId ? RADIAL_MAP[focusedRadialId] : undefined;
  const focusedStep = focusedRadial?.stepId ? stepById.get(focusedRadial.stepId) : undefined;
  const focusedRule = focusedRadial?.ruleCode ? (ruleMap.get(focusedRadial.ruleCode) || view.sessionRules[focusedRadial.ruleCode]) : undefined;
  const focusedItems = (() => {
    const raw = focusedStep?.items ?? [];
    if (focusedRadialId === "dev_nhis") return raw.filter(i => i.id.includes("건보"));
    if (focusedRadialId === "dev_kead") return raw.filter(i => i.id.includes("고용"));
    if (focusedRadialId === "dev_mohw") return raw.filter(i => i.id.includes("복지부"));
    if (focusedRadialId === "r4") return raw.filter(i => i.tags?.some(t => t.includes("검수")));
    if (focusedRadialId === "r5") return raw.filter(i => i.tags?.some(t => t.includes("0원")));
    if (focusedRadialId === "r6") return raw.filter(i => i.tags?.some(t => t.includes("승인")));
    return raw;
  })();

  const radialBadgeCount = (node: RadialNodeDef): string => {
    const total = node.statKey && stats ? stats[node.statKey] : undefined;
    if (revealedSet.has(node.id)) {
      if (node.id === "dev_nhis" && devStep?.subclass_counts?.nhis) return `${devStep.subclass_counts.nhis}건`;
      if (node.id === "dev_kead" && devStep?.subclass_counts?.kead) return `${devStep.subclass_counts.kead}건`;
      if (node.id === "dev_mohw" && devStep?.subclass_counts?.mohw) return `${devStep.subclass_counts.mohw}건`;
      if (node.ruleCode) {
        const r = ruleMap.get(node.ruleCode);
        if (r?.count !== undefined) return `${r.count}건`;
        return "해당";
      }
      if (node.stepId && stepById.has(node.stepId)) {
        return `${stepById.get(node.stepId)!.matched.toLocaleString("ko-KR")}`;
      }
    }
    return total !== undefined ? total.toLocaleString("ko-KR") : "";
  };

  const renderAgentNode = (key: string) => {
    const node = NODES[key];
    if (!node || (graph && !graph.nodes.includes(key))) return null;
    const status = view.statuses[key];
    const clickable = !!view.nodeResults[key];
    const isSelected = selectedNode === key;
    const Icon = key === "candidate_policy_retriever" ? Database : key.includes("guard") || key.includes("reviewer") || key === "policy_grounder" ? ShieldCheck : key === "supervisor" || key === "recommendation_supervisor" ? GitBranch : BrainCircuit;
    return <button
      key={key}
      type="button"
      data-node-id={key}
      disabled={!clickable}
      onClick={() => setSelectedNode(prev => prev === key ? undefined : key)}
      className={`u-node ${node.group} ${status ?? ""} ${key === view.active ? "focused" : ""} ${isSelected ? "selected" : ""} ${clickable ? "clickable" : ""}`}
      title={clickable ? `${node.name} 처리 결과 보기` : node.name}
    >
      <div className="u-node-icon"><Icon size={14} /></div>
      <div className="u-node-text">
        <strong>{node.name}</strong>
        <small>{node.description}</small>
      </div>
      <i className="u-node-status">{status === "done" ? <Check size={11} /> : status === "error" ? <CircleAlert size={11} /> : status === "active" ? <span /> : null}</i>
    </button>;
  };

  return <main className="trace-console">
    <header className="trace-header">
      <div className="trace-brand">
        <div className="trace-brand-icon"><Workflow size={20} /></div>
        <h1>온토리 에이전트 흐름도</h1>
      </div>
      <div className="trace-header-right">
        <span className={`trace-run-badge ${view.runState}`}>
          {view.runState === "running"
            ? <><Loader2 size={12} className="trace-spin" /> 실행 중</>
            : view.runState === "done"
              ? <><Check size={12} /> 완료 {duration(view.runTime)}</>
              : view.runState === "error"
                ? <><CircleAlert size={12} /> 오류</>
                : "요청 대기"}
        </span>
        <span className={`trace-connection ${connected ? "online" : "offline"}`}><Radio size={13} /> {connected ? "연결됨" : "연결 대기"}</span>
      </div>
    </header>

    <div className="trace-stages">{STAGES.map(([key, name], i) => <div key={key} className={`trace-stage ${i === stageIndex ? "selected" : ""}`}><span>{i + 1}</span>{name}</div>)}</div>

    {/* ONE UNIFIED GRAPH: Agent Flow + Radial Ontology Graph directly inside */}
    <section className="trace-graph-card">
      <div ref={graphRef} className="unified-graph" aria-label="온토리 에이전트 흐름도">
        <svg className="u-edges" viewBox={`0 0 ${svgSize.w} ${svgSize.h}`} aria-hidden="true">
          <defs>
            <marker id="trace-arrow" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto"><path d="M0,0 L5,3 L0,6" fill="#50647c" /></marker>
            <marker id="trace-arrow-live" markerWidth="7" markerHeight="7" refX="6" refY="3" orient="auto"><path d="M0,0 L6,3 L0,6" fill="#44e4ca" /></marker>
            <marker id="trace-arrow-hot" markerWidth="7" markerHeight="7" refX="6" refY="3" orient="auto"><path d="M0,0 L6,3 L0,6" fill="#ffbc68" /></marker>
          </defs>
          {measuredEdges.map(e => {
            if (e.refEdge) {
              const src = e.key.split(":")[1];
              const isHot = view.active === src && (view.runState === "running" || isParsing);
              const isUsed = !!ontoRun?.nodes.includes(src);
              return <path
                key={e.key}
                d={e.d}
                className={`trace-edge ref-edge ${isHot ? "ref-hot" : isUsed ? "visited" : ""}`}
                markerEnd={isHot ? "url(#trace-arrow-hot)" : isUsed ? "url(#trace-arrow-live)" : "url(#trace-arrow)"}
              />;
            }
            const isFlowing = view.edge === e.key;
            const isVisited = walked.has(e.key);
            return <path
              key={e.key}
              d={e.d}
              className={`trace-edge ${e.conditional ? "conditional" : ""} ${isFlowing ? "flowing" : isVisited ? "visited" : ""}`}
              markerEnd={isFlowing || isVisited ? "url(#trace-arrow-live)" : "url(#trace-arrow)"}
            />;
          })}
        </svg>

        <div className="u-top-row">{renderAgentNode("supervisor")}</div>

        <div className="u-body">
          <div className="u-col u-col-left">{LEFT_NODES.map(renderAgentNode)}</div>

          <div className="u-col u-col-center">
            <div
              data-node-id="ontology_enricher"
              className={`u-onto-box ${ontoBoxActive ? "active" : ontoBoxDone ? "done" : ""}`}
            >
              <div className="u-onto-head">
                <div className="u-onto-title">
                  <Database size={14} />
                  <strong>온톨로지 탐색 흐름도</strong>
                  {ontoRun && <span className="u-onto-stage">{stageLabel(ontoRun.stage)}</span>}
                </div>
                <div className="u-onto-controls">
                  {view.ontologyRuns.length > 1 && (
                    <div className="u-onto-tabs">
                      {view.ontologyRuns.map(run => (
                        <button
                          key={run.run_id}
                          type="button"
                          className={`u-onto-tab ${run.run_id === ontoRun?.run_id ? "active" : ""}`}
                          onClick={() => {
                            setSelectedOntoRunId(run.run_id === latestOntoRun?.run_id ? undefined : run.run_id);
                            setSelectedRadialId(undefined);
                          }}
                        >
                          {stageLabel(run.stage)}
                        </button>
                      ))}
                    </div>
                  )}
                  {ontoRun && (
                    <button type="button" className="trace-chip-btn" onClick={() => { setSelectedRadialId(undefined); setReplayNonce(n => n + 1); }}>
                      <RotateCcw size={10} /> 다시 보기
                    </button>
                  )}
                  <span className={`u-onto-badge ${isParsing || isWatchingLiveOnto ? "live" : ontoRun ? "done" : ""}`}>
                    {isParsing || isWatchingLiveOnto
                      ? <><Loader2 size={10} className="trace-spin" /> 파싱 중</>
                      : ontoRun
                        ? <><Check size={10} /> {radialSeq.length - 1}개 연결</>
                        : stats ? `${stats.total_individuals.toLocaleString("ko-KR")}개` : "대기"}
                  </span>
                </div>
              </div>

              {ontoRun && (
                <div className="u-onto-meta">
                  {ontoRun.query.region && <span className="u-qchip"><b>지역</b> {ontoRun.query.region}</span>}
                  {ontoRun.query.disability && <span className="u-qchip"><b>장애</b> {ontoRun.query.disability}</span>}
                  {ontoRun.query.income && <span className="u-qchip"><b>소득</b> {ontoRun.query.income}</span>}
                  {!!ontoRun.query.keywords?.length && <span className="u-qchip"><b>관심사</b> {ontoRun.query.keywords.slice(0, 4).join("·")}</span>}
                </div>
              )}

              {/* Radial Node-Link Ontology Graph */}
              <div className="radial-stage">
                <svg className="radial-svg" viewBox="0 0 760 422" role="img" aria-label="온톨로지 탐색 흐름도">
                  {RADIAL_EDGES.map(([aId, bId]) => {
                    const a = RADIAL_MAP[aId], b = RADIAL_MAP[bId];
                    const bothRevealed = revealedSet.has(aId) && revealedSet.has(bId);
                    const isHot = (parsingRadialId === aId && revealedSet.has(bId)) || (parsingRadialId === bId && revealedSet.has(aId));
                    const isAlert = bothRevealed && (aId === "r7" || bId === "r7");
                    const isLive = !bothRevealed && (liveRadialSet.has(aId) && liveRadialSet.has(bId));
                    return <line
                      key={`${aId}-${bId}`}
                      x1={a.x} y1={a.y} x2={b.x} y2={b.y}
                      className={`rad-edge ${isHot ? "hot" : isAlert ? "alert" : bothRevealed ? "active" : isLive ? "live" : ""}`}
                    />;
                  })}

                  {RADIAL_NODES.map(node => {
                    const isRevealed = revealedSet.has(node.id);
                    const isParsingNow = parsingRadialId === node.id;
                    const isLiveNow = !isRevealed && liveRadialSet.has(node.id);
                    const isSessionRule = !!(node.ruleCode && view.sessionRules[node.ruleCode]);
                    const isSelected = focusedRadialId === node.id;
                    const countStr = radialBadgeCount(node);
                    const labelText = countStr ? `${node.name} (${countStr})` : node.name;
                    const pillW = Math.max(66, labelText.length * 9.8 + 18);
                    const pillY = node.y + node.r + 6;

                    return <g
                      key={node.id}
                      className={`rad-node tone-${node.tone} ${isParsingNow ? "parsing" : isRevealed ? "active" : isSessionRule ? "session" : isLiveNow ? "live" : "idle"} ${isSelected ? "selected" : ""}`}
                      onClick={() => setSelectedRadialId(prev => prev === node.id ? undefined : node.id)}
                    >
                      <title>{`${node.name}: ${node.hint}`}</title>
                      {(isParsingNow || isSelected) && (
                        <circle cx={node.x} cy={node.y} r={node.r + 5} className="rad-halo" />
                      )}
                      <circle cx={node.x} cy={node.y} r={node.r} className="rad-circle" />
                      <rect
                        x={node.x - pillW / 2}
                        y={pillY}
                        width={pillW}
                        height={22}
                        rx={7}
                        className="rad-pill"
                      />
                      <text x={node.x} y={pillY + 15} textAnchor="middle" className="rad-label">
                        {labelText}
                      </text>
                    </g>;
                  })}
                </svg>
              </div>

              {/* Compact Inline Parsed Readout Strip for the currently parsing / clicked radial node */}
              <div className="radial-readout">
                {focusedRadial ? (
                  <>
                    <div className="radial-readout-head">
                      <span className={`radial-dot tone-${focusedRadial.tone}`} />
                      <strong>{focusedRadial.name}</strong>
                      {focusedRule ? (
                        <span className="radial-readout-meta">{focusedRule.condition}{focusedRule.count !== undefined ? ` · ${focusedRule.count.toLocaleString("ko-KR")}건` : ""}</span>
                      ) : focusedStep ? (
                        <span className="radial-readout-meta">{focusedStep.filter} · {focusedStep.matched.toLocaleString("ko-KR")}건 찾음</span>
                      ) : (
                        <span className="radial-readout-meta">{focusedRadial.hint}</span>
                      )}
                    </div>
                    {focusedItems.length > 0 ? (
                      <div className="radial-items">
                        {focusedItems.slice(0, 3).map((item, i) => (
                          <div key={`${item.id}-${i}`} className="radial-item">
                            <span>{item.id}</span>
                            <strong>{item.name}</strong>
                            {item.meta && <small>{item.meta}</small>}
                          </div>
                        ))}
                      </div>
                    ) : focusedStep?.effect ? (
                      <div className="radial-effect"><ArrowRight size={11} /> {focusedStep.effect}</div>
                    ) : null}
                  </>
                ) : (
                  <div className="radial-placeholder">
                    앱에서 이용자 정보를 입력하거나 후보를 추천받으면, 온톨로지 그래프의 참고 노드가 하나씩 켜지며 실제 가져온 정보가 여기에 표시됩니다. (각 노드 클릭 가능)
                  </div>
                )}
              </div>
            </div>

            <div className="u-rec-row">{REC_CHAIN.map(renderAgentNode)}</div>
          </div>

          <div className="u-col u-col-right">{RIGHT_NODES.map(renderAgentNode)}</div>
        </div>
      </div>

      <div className="trace-legend">
        <span><i className="trace-legend-dot live" /> 진행 중</span>
        <span><i className="trace-legend-dot done" /> 완료</span>
        <span><i className="trace-legend-dot alert" /> 사각지대 주의</span>
        <strong className="trace-live-note">
          {view.model
            ? <><Loader2 size={12} className="trace-spin" /> {label(view.model)} · AI 답변 생성 중</>
            : isParsing && parsingRadialId
              ? <><Loader2 size={12} className="trace-spin" /> 온톨로지 파싱 중 · {RADIAL_MAP[parsingRadialId]?.name}</>
              : activeInfo
                ? <><Activity size={12} /> {activeInfo.name} {view.statuses[view.active!] === "done" ? "완료" : "진행 중"}</>
                : view.runState === "done"
                  ? <><Check size={12} /> 완료 · 온톨로지 노드나 단계를 누르면 상세 내용을 볼 수 있어요</>
                  : <><Activity size={12} /> {hasSession ? "단계를 실행하면 흐름이 표시됩니다." : "왼쪽 앱에서 시작하기를 기다리고 있어요."}</>}
        </strong>
        {backlog > 0 && <small>남은 단계 {backlog}개 순차 표시 중</small>}
      </div>
    </section>

    {result && (
      <section className="trace-summary-bar">
        <div className="trace-summary-main">
          <strong>{label(result.node)}</strong>
          <span>{result.decision || (result.error ? `오류: ${result.error}` : "완료")}</span>
          {result.handoff_to && <em className="trace-summary-next"><ArrowRight size={11} /> {label(result.handoff_to)}</em>}
          {selectedNode && <button type="button" className="trace-chip-btn" onClick={() => setSelectedNode(undefined)}>최신 보기</button>}
        </div>
        {details.length > 0 && (
          <div className="trace-summary-facts">
            {details.slice(0, 5).map(([key, value]) => (
              <span key={key} className="trace-sfact">
                <small>{DETAIL_LABELS[key] ?? key}</small>
                <b>{formatDetail(key, value)}</b>
              </span>
            ))}
          </div>
        )}
      </section>
    )}
  </main>;
}
