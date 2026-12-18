export const API_BASE = import.meta.env.VITE_API_PREFIX || "/api/v1";

export class ApiError extends Error {
  status: number;
  errorCode: string;
  detail?: unknown;

  constructor(status: number, errorCode: string, message: string, detail?: unknown) {
    super(message);
    this.status = status;
    this.errorCode = errorCode;
    this.detail = detail;
  }
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
  });

  if (!res.ok) {
    let errCode = `HTTP_${res.status}`;
    let message = "요청을 처리하는 중 문제가 생겼어요.";
    let detail: unknown = undefined;
    try {
      const body = await res.json();
      errCode = body.error_code || errCode;
      if (typeof body.message === "string" && body.message) {
        message = body.message;
      } else if (typeof body.detail === "string" && body.detail) {
        message = body.detail;
      } else if (Array.isArray(body.detail) && body.detail[0]?.msg) {
        message = String(body.detail[0].msg);
      }
      detail = body.detail;
    } catch {
      // ignore non-JSON body
    }
    throw new ApiError(res.status, errCode, message, detail);
  }
  return (await res.json()) as T;
}

export async function streamSSE(
  path: string,
  body: unknown | undefined,
  onEvent: (event: string, data: any) => void,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
    signal,
  });

  if (!res.ok || !res.body) {
    let message = "AI 서버 연결이 원활하지 않아요. 잠시 후 다시 시도해 주세요.";
    try {
      const err = await res.json();
      message = err.message || message;
    } catch {
      // ignore
    }
    throw new ApiError(res.status, "SSE_ERROR", message);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  let completed = false;

  const dispatchBlock = (block: string) => {
    let evName = "message";
    const dataLines: string[] = [];
    for (const line of block.split("\n")) {
      if (line.startsWith("event:")) {
        evName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (dataLines.length === 0) return;
    const raw = dataLines.join("\n");
    let parsed: any = raw;
    try {
      parsed = JSON.parse(raw);
    } catch {
      // keep raw string
    }
    if (evName === "error") {
      const msg = typeof parsed === "object" && parsed?.message ? String(parsed.message) : "스트리밍 중 오류가 발생했어요.";
      const code = typeof parsed === "object" && parsed?.error_code ? String(parsed.error_code) : "SSE_ERROR";
      throw new ApiError(500, code, msg, parsed);
    }
    if (evName === "done") completed = true;
    onEvent(evName, parsed);
  };

  try {
    while (true) {
      const { done, value } = await reader.read();
      buffer = (buffer + decoder.decode(value, { stream: !done })).replace(/\r\n/g, "\n");
      const blocks = buffer.split("\n\n");
      buffer = blocks.pop() || "";
      for (const block of blocks) dispatchBlock(block);
      if (done) {
        if (buffer.trim()) dispatchBlock(buffer);
        break;
      }
    }
    if (!completed) throw new ApiError(502, "SSE_INCOMPLETE", "응답이 끝나기 전에 연결이 끊겼어요.");
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

export function formatWon(n: number | null | undefined): string {
  return `${Math.round(n || 0).toLocaleString("ko-KR")}원`;
}
