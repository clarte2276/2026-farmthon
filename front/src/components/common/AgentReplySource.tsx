import type { AgentResponseSource } from "../../api/planable";

export function AgentReplySource({ source }: { source?: AgentResponseSource }) {
  if (!source) return null;
  return (
    <span className="mt-1 inline-block rounded border border-line bg-white px-1.5 py-0.5 text-[11px] font-semibold text-muted">
      {source === "openrouter" ? "OpenRouter 모델 사용" : "로컬 규칙 사용"}
    </span>
  );
}
