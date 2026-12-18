const API_PREFIX = import.meta.env.VITE_API_PREFIX || "/api/v1";

function resolveBaseUrl(): string {
  const explicit = import.meta.env.VITE_API_BASE_URL;
  if (explicit) return explicit.replace(/\/$/, "");
  // In Vite dev server, relative `/api/v1` proxies seamlessly to FastAPI :8000
  if (import.meta.env.DEV) return API_PREFIX;
  const host = import.meta.env.VITE_API_HOST || "localhost";
  const port = import.meta.env.VITE_API_PORT || "8000";
  return `http://${host}:${port}${API_PREFIX}`;
}

export const API_BASE = resolveBaseUrl();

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
      message = body.message || body.detail || message;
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

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() || "";

    for (const block of blocks) {
      let evName = "message";
      const dataLines: string[] = [];
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) {
          evName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }
      if (dataLines.length > 0) {
        const raw = dataLines.join("\n");
        try {
          onEvent(evName, JSON.parse(raw));
        } catch {
          onEvent(evName, raw);
        }
      }
    }
  }
}

export function formatWon(n: number | null | undefined): string {
  return `${Math.round(n || 0).toLocaleString("ko-KR")}원`;
}
