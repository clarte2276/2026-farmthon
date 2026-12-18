import React, { useEffect, useRef, useState } from "react";
import { Send, Sparkles, Volume2 } from "lucide-react";
import { formatWon } from "../api/client";
import { getSession, streamVisionChat, type ChatMessageItem } from "../api/planable";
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

type BubbleStatus = "waiting" | "streaming" | "done";

interface VisionBubble extends ChatMessageItem {
  clientKey: string;
  status: BubbleStatus;
}

function toBubbles(items: ChatMessageItem[]): VisionBubble[] {
  return items
    .filter((m) => m.step === "vision")
    .map((m, idx) => ({
      ...m,
      clientKey: m.id != null ? `srv-${m.id}` : `init-${idx}`,
      status: "done" as const,
    }));
}

export const Step02VisionChatPage: React.FC = () => {
  const { session, setSession, setStep, setTtsText, showToast } = usePlanStore();
  const { speak } = useSpeechTTS();
  const [messages, setMessages] = useState<VisionBubble[]>(() =>
    toBubbles(session?.chat_messages || []),
  );
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [announcedReply, setAnnouncedReply] = useState("");
  const [turnCount, setTurnCount] = useState<number>(session?.vision_summary?.turn_count || 0);
  const [ready, setReady] = useState<boolean>(
    Boolean(session?.vision_summary?.ready_for_candidates || (session?.vision_summary?.turn_count || 0) >= 3),
  );
  const bottomRef = useRef<HTMLDivElement>(null);
  const seqRef = useRef(1);
  const drainTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (drainTimerRef.current !== null) {
        window.clearInterval(drainTimerRef.current);
      }
    };
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({
      behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
    });
  }, [messages]);

  useEffect(() => {
    const lastAi = [...messages]
      .reverse()
      .find((m) => m.role === "assistant" && m.status === "done")?.content || "";
    setTtsText(`2단계 비전 이야기. 앞으로 어떤 활동을 해 보고 싶으세요? ${lastAi}`);
  }, [messages, setTtsText]);

  const sendMessage = async (textOverride?: string) => {
    if (!session || sending) return;
    const msg = (textOverride ?? input).trim();
    if (!msg) return;

    const seq = seqRef.current++;
    const userKey = `local-u-${seq}`;
    const assistantKey = `local-a-${seq}`;
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    setInput("");
    setSending(true);
    setMessages((prev) => [
      ...prev,
      { clientKey: userKey, step: "vision", role: "user", content: msg, status: "done" },
      { clientKey: assistantKey, step: "vision", role: "assistant", content: "", status: "waiting" },
    ]);

    let fullText = "";
    let shownLen = 0;
    let streamDone = false;
    let resolveDrain: (() => void) | null = null;

    const finishBubble = (finalText: string) => {
      setMessages((prev) =>
        prev.map((m) =>
          m.clientKey === assistantKey
            ? { ...m, content: finalText, status: "done" }
            : m,
        ),
      );
      setAnnouncedReply(finalText);
    };

    const startDrain = () => {
      if (drainTimerRef.current !== null) return;
      drainTimerRef.current = window.setInterval(() => {
        if (shownLen < fullText.length) {
          const stepChars = reduceMotion ? fullText.length - shownLen : Math.min(2, fullText.length - shownLen);
          shownLen += stepChars;
          const slice = fullText.slice(0, shownLen);
          setMessages((prev) =>
            prev.map((m) =>
              m.clientKey === assistantKey
                ? { ...m, content: slice, status: "streaming" }
                : m,
            ),
          );
          return;
        }
        if (streamDone) {
          if (drainTimerRef.current !== null) {
            window.clearInterval(drainTimerRef.current);
            drainTimerRef.current = null;
          }
          resolveDrain?.();
        }
      }, 26);
    };

    try {
      await streamVisionChat(session.session_id, msg, (event, data) => {
        if (event === "token" && data?.token) {
          fullText += String(data.token);
          if (reduceMotion) {
            shownLen = fullText.length;
            setMessages((prev) =>
              prev.map((m) =>
                m.clientKey === assistantKey
                  ? { ...m, content: fullText, status: "streaming" }
                  : m,
              ),
            );
          } else {
            startDrain();
          }
        } else if (event === "state" && data) {
          if (!fullText && typeof data.reply === "string") {
            fullText = data.reply;
          }
          setTurnCount((prev) => data.turn_count ?? prev + 1);
          setReady(Boolean(data.ready_for_candidates || (data.turn_count ?? 0) >= 3));
        }
      });

      const finalText = fullText || "이야기를 잘 들었어요.";
      fullText = finalText;
      streamDone = true;

      if (!reduceMotion && shownLen < fullText.length) {
        startDrain();
        await new Promise<void>((resolve) => {
          resolveDrain = resolve;
        });
      }

      finishBubble(finalText);

      const refreshed = await getSession(session.session_id).catch(() => null);
      if (refreshed) setSession(refreshed);
    } catch (err: any) {
      if (drainTimerRef.current !== null) {
        window.clearInterval(drainTimerRef.current);
        drainTimerRef.current = null;
      }
      // A lost stream can still have a complete turn saved on the server.
      const refreshed = await getSession(session.session_id).catch(() => null);
      const savedTurn = refreshed?.vision_summary.turn_count ?? 0;
      if (refreshed && savedTurn > turnCount) {
        setSession(refreshed);
        const restored = toBubbles(refreshed.chat_messages);
        setMessages(restored);
        const lastSaved = [...restored].reverse().find((m) => m.role === "assistant")?.content || "";
        if (lastSaved) setAnnouncedReply(lastSaved);
        setTurnCount(savedTurn);
        setReady(Boolean(refreshed.vision_summary.ready_for_candidates));
      } else {
        setMessages((prev) =>
          prev.filter((m) => m.clientKey !== userKey && m.clientKey !== assistantKey),
        );
        setInput(msg);
      }
      showToast(err?.message || "대화 중 연결이 끊겼어요. 다시 시도해 주세요.");
    } finally {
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
        title="앞으로 어떤 활동을 해 보고 싶으세요?"
        subtitle="해 보고 싶은 일이나 관심사를 편하게 들려주세요."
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

      {/* Screen-reader live region: announces completed reply once */}
      <div className="sr-only" aria-live="polite" aria-atomic="true">
        {announcedReply}
      </div>

      {/* Chat bubbles */}
      <div className="space-y-3 pb-2">
        {messages.map((m, idx) => {
          const isAssistant = m.role === "assistant";
          const isWaiting = isAssistant && m.status === "waiting";
          const isStreaming = isAssistant && m.status === "streaming";
          const isDone = m.status === "done";

          return (
            <div
              key={m.clientKey}
              className={`flex items-end gap-2 ${isAssistant ? "justify-start" : "justify-end"}`}
            >
              {isAssistant && (
                <Ontori
                  pose={isWaiting ? "think" : idx === 0 ? "hi" : "guide"}
                  className="h-11 w-8 shrink-0"
                />
              )}
              <div
                className={`max-w-[84%] rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed transition-colors ${
                  isAssistant
                    ? "bg-peach text-ink rounded-bl-sm border border-acc/20"
                    : "bg-pri text-white rounded-br-sm font-medium"
                }`}
              >
                <p
                  aria-hidden={isAssistant && !isDone ? true : undefined}
                  className={`whitespace-pre-wrap min-h-[1.45em] ${isWaiting ? "text-muted text-xs" : ""}`}
                >
                  {isWaiting ? "답변을 기다리고 있어요…" : m.content}
                  {isStreaming && (
                    <span className="inline-block w-1.5 h-4 ml-0.5 bg-pri animate-pulse motion-reduce:animate-none align-middle" />
                  )}
                </p>

                {/* Reserved action row prevents layout height jump when streaming completes */}
                {isAssistant && (
                  <div
                    className={`mt-1.5 min-h-[20px] flex items-center transition-opacity duration-200 ${
                      isDone ? "opacity-100" : "opacity-0 pointer-events-none select-none"
                    }`}
                  >
                    <button
                      type="button"
                      tabIndex={isDone ? 0 : -1}
                      aria-hidden={!isDone}
                      onClick={() => speak(m.content)}
                      className="inline-flex items-center gap-1 text-[11px] font-bold text-pri/80 hover:text-pri"
                    >
                      <Volume2 className="w-3 h-3" /> 이 말 읽어주기
                    </button>
                  </div>
                )}
              </div>
            </div>
          );
        })}
        <div ref={bottomRef} />
      </div>
    </MobileShell>
  );
};
