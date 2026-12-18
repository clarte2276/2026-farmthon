import type { AgentResponseSource } from "../../api/planable";

export function AgentReplySource({ source }: { source?: AgentResponseSource }) {
  if (source !== "openrouter") return null;
  return (
    <span className="inline-flex shrink-0 items-center rounded-full border border-line bg-white px-2 py-0.5 text-[11px] font-semibold text-muted">
      AI 추천
    </span>
  );
}
