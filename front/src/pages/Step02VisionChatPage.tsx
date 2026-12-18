import React, { useEffect, useRef, useState } from "react";
import { Send, Sparkles, Volume2 } from "lucide-react";
import { formatWon } from "../api/client";
import { getSession, streamVisionChat, type AgentResponseSource, type ChatMessageItem } from "../api/planable";
import { AgentReplySource } from "../components/common/AgentReplySource";
import { Ontori } from "../components/common/Ontori";
import { MobileShell } from "../components/layout/MobileShell";
import { StepHeader } from "../components/layout/StepHeader";
import { useSpeechTTS } from "../hooks/useSpeechTTS";
import { usePlanStore } from "../store/usePlanStore";

const QUICK_CHIPS = [
  "자격증",
  "운동·건강",
  "친구 모임",
  "보조기기 알아보기",
  "이동 지원",
];

export const Step02VisionChatPage: React.FC = () => {
  const { session, setSession, setStep, setTtsText, showToast } = usePlanStore();
  const { speak } = useSpeechTTS();
  const [messages, setMessages] = useState<ChatMessageItem[]>(() =>
    (session?.chat_messages || []).filter((m) => m.step === "vision"),
  );
  const [input, setInput] = useState("");
  const [streamingReply, setStreamingReply] = useState("");
  const [sending, setSending] = useState(false);
  const [turnCount, setTurnCount] = useState<number>(session?.vision_summary?.turn_count || 0);
  const [ready, setReady] = useState<boolean>(
    Boolean(session?.vision_summary?.ready_for_candidates || (session?.vision_summary?.turn_count || 0) >= 3),
  );
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }, [messages, streamingReply]);

  useEffect(() => {
    const lastAi = [...messages].reverse().find((m) => m.role === "assistant")?.content || "";
    setTtsText(`2단계 비전 이야기. 어떤 모습을 꿈꾸고 계세요? ${lastAi}`);
  }, [messages, setTtsText]);

  const sendMessage = async (textOverride?: string) => {
    if (!session || sending) return;
    const msg = (textOverride ?? input).trim();
    if (!msg) return;

    setInput("");
    setSending(true);
    setStreamingReply("");
    setMessages((prev) => [...prev, { step: "vision", role: "user", content: msg }]);

    let accumulated = "";
    let responseSource: AgentResponseSource | undefined;
    try {
      await streamVisionChat(session.session_id, msg, (event, data) => {
        if (event === "token" && data?.token) {
          accumulated += data.token;
          setStreamingReply(accumulated);
        } else if (event === "state" && data) {
          responseSource = data.response_source;
          setTurnCount((prev) => data.turn_count ?? prev + 1);
          setReady(Boolean(data.ready_for_candidates || (data.turn_count ?? 0) >= 3));
        }
      });

      setMessages((prev) => [
        ...prev,
        {
          step: "vision", role: "assistant", content: accumulated || "이야기를 잘 들었어요!",
          metadata: { response_source: responseSource },
        },
      ]);

      const refreshed = await getSession(session.session_id).catch(() => null);
      if (refreshed) setSession(refreshed);
    } catch (err: any) {
      // A lost stream can still have a complete turn saved on the server.
      const refreshed = await getSession(session.session_id).catch(() => null);
      const savedTurn = refreshed?.vision_summary.turn_count ?? 0;
      if (refreshed && savedTurn > turnCount) {
        setSession(refreshed);
        setMessages(refreshed.chat_messages.filter((m) => m.step === "vision"));
        setTurnCount(savedTurn);
        setReady(Boolean(refreshed.vision_summary.ready_for_candidates));
      } else {
        setMessages((prev) => prev.slice(0, -1));
        setInput(msg);
        setTurnCount(turnCount);
        setReady(ready);
      }
      showToast(err?.message || "대화 중 연결이 끊겼어요. 다시 시도해 주세요.");
    } finally {
      setStreamingReply("");
      setSending(false);
    }
  };

  const budget = session?.budget || {};

  return (
    <MobileShell
      stepNum={2}
      footer={
        <div className="space-y-2.5">
          {/* Quick reply chips */}
          <div className="flex gap-1.5 overflow-x-auto no-scrollbar pb-0.5">
            {QUICK_CHIPS.map((chip) => (
              <button
                key={chip}
                type="button"
                disabled={sending}
                onClick={() => sendMessage(`${chip}에 관심이 있어요.`)}
                className="shrink-0 px-3 py-1.5 rounded-full bg-canvas border border-line text-xs font-bold text-ink hover:border-acc hover:text-pri transition"
              >
                + {chip}
              </button>
            ))}
          </div>

          {/* Message input */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              sendMessage();
            }}
            className="flex gap-2"
          >
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              disabled={sending}
              placeholder="하고 싶은 일을 편하게 적어 주세요..."
              className="touch-btn flex-1 px-3.5 py-2.5 rounded-xl border border-line bg-white text-sm text-ink placeholder:text-muted/70"
            />
            <button
              type="submit"
              disabled={sending || !input.trim()}
              aria-label="보내기"
              className="touch-btn px-4 rounded-xl bg-acc text-white font-bold disabled:opacity-40"
            >
              <Send className="w-4 h-4" />
            </button>
          </form>

          {/* Proceed CTA */}
          <button
            type="button"
            disabled={sending || turnCount < 1}
            onClick={() => setStep("3")}
            className={`touch-btn w-full rounded-xl font-extrabold text-sm flex items-center justify-center gap-1.5 transition ${
              ready
                ? "bg-pri text-white shadow-md"
                : "bg-peach text-pri border border-acc/40 disabled:opacity-40"
            }`}
          >
            <Sparkles className="w-4 h-4" />
            <span>
              {ready
                ? "맞춤 활동·기기 후보 찾기 →"
                : turnCount >= 1
                  ? `지금 바로 후보 찾기 (${turnCount}턴 대화 완료) →`
                  : "먼저 이야기를 1번 이상 나눠 주세요"}
            </span>
          </button>
        </div>
      }
    >
      <StepHeader
        stepCode="02"
        stepLabel="비전 이야기"
        title="어떤 모습을 꿈꾸고 계세요?"
        subtitle="대화 내용이 외부 AI로 전송될 수 있으므로 예시 이야기만 들려주세요."
        onBack={sending ? undefined : () => setStep("1b")}
      />

      {/* Compact budget sticky summary */}
      <div className="mb-4 rounded-xl bg-peach/80 border border-acc/25 px-3.5 py-2.5 flex items-center justify-between text-xs">
        <div>
          <span className="text-muted">{budget.months || 6}개월 희망 예산</span>
          <span className="ml-1.5 font-extrabold text-pri">
            {formatWon(budget.target_budget ?? budget.total_limit ?? 0)}
          </span>
        </div>
        <div className="text-muted">
          한 달 한도 <strong className="text-ink">{formatWon(budget.monthly_limit || 0)}</strong>
        </div>
      </div>

      {/* Chat bubbles */}
      <div className="space-y-3 pb-2">
        {messages.map((m, idx) => (
          <div
            key={m.id ?? idx}
            className={`flex items-end gap-2 ${m.role === "user" ? "justify-end" : "justify-start"}`}
          >
            {m.role === "assistant" && <Ontori pose={idx === 0 ? "hi" : "guide"} className="h-11 w-8 shrink-0" />}
            <div
              className={`max-w-[84%] rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed ${
                m.role === "user"
                  ? "bg-pri text-white rounded-br-sm font-medium"
                  : "bg-peach text-ink rounded-bl-sm border border-acc/20"
              }`}
            >
              <p className="whitespace-pre-wrap">{m.content}</p>
              {m.role === "assistant" && (
                <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1">
                  <AgentReplySource source={m.metadata?.response_source} />
                  <button
                    type="button"
                    onClick={() => speak(m.content)}
                    className="inline-flex items-center gap-1 text-[11px] font-bold text-pri/80 hover:text-pri"
                  >
                    <Volume2 className="w-3 h-3" /> 이 말 읽어주기
                  </button>
                </div>
              )}
            </div>
          </div>
        ))}

        {sending && !streamingReply && (
          <div className="flex items-end gap-2">
            <Ontori pose="think" className="h-11 w-8 shrink-0" />
            <p role="status" className="rounded-xl bg-peach px-3 py-2 text-xs text-muted">답변을 기다리고 있어요…</p>
          </div>
        )}
        {streamingReply && (
          <div className="flex items-end gap-2">
            <Ontori pose="guide" className="h-11 w-8 shrink-0" />
            <div className="max-w-[84%] rounded-2xl rounded-bl-sm px-3.5 py-2.5 text-sm leading-relaxed bg-peach text-ink border border-acc/30">
              <p className="whitespace-pre-wrap">
                {streamingReply}
                <span className="inline-block w-1.5 h-4 ml-0.5 bg-pri animate-pulse motion-reduce:animate-none align-middle" />
              </p>
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>
    </MobileShell>
  );
};
