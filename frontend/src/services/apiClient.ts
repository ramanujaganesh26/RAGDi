import { useAppStore } from "@/stores/authStore";
import type { AuthTokenResponse, MessageItem } from "@/types/api";

const API_PREFIX = "/api/v1";

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(message: string, status: number, code = "api_error") {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function tryRefreshSession(): Promise<string | null> {
  const { csrfToken, setAuth, clearAuth } = useAppStore.getState();
  const res = await fetch(`${API_PREFIX}/auth/refresh`, {
    method: "POST",
    credentials: "include",
    headers: {
      "X-CSRF-Token": csrfToken ?? "",
    },
  });
  if (!res.ok) {
    clearAuth();
    return null;
  }
  const data = (await res.json()) as AuthTokenResponse;
  setAuth(data);
  return data.access_token;
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit & { skipAuth?: boolean } = {}
): Promise<T> {
  const { skipAuth, headers, ...rest } = options;
  const state = useAppStore.getState();

  const buildHeaders = (token: string | null) => {
    const h = new Headers(headers);
    if (!skipAuth && token) {
      h.set("Authorization", `Bearer ${token}`);
    }
    if (state.activeOrgId) {
      h.set("X-Organization-ID", state.activeOrgId);
    }
    if (!(rest.body instanceof FormData) && !h.has("Content-Type") && rest.body) {
      h.set("Content-Type", "application/json");
    }
    return h;
  };

  let response = await fetch(`${API_PREFIX}${path}`, {
    ...rest,
    credentials: "include",
    headers: buildHeaders(state.accessToken),
  });

  if (response.status === 401 && !skipAuth && state.accessToken) {
    const refreshed = await tryRefreshSession();
    if (refreshed) {
      response = await fetch(`${API_PREFIX}${path}`, {
        ...rest,
        credentials: "include",
        headers: buildHeaders(refreshed),
      });
    }
  }

  if (!response.ok) {
    let msg = `Request failed (${response.status})`;
    let code = "http_error";
    try {
      const errBody = (await response.json()) as {
        error?: { message?: string; code?: string };
        detail?: string;
      };
      msg = errBody.error?.message ?? errBody.detail ?? msg;
      code = errBody.error?.code ?? code;
    } catch {
      // ignore non-json body
    }
    throw new ApiError(msg, response.status, code);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export async function apiDownloadBlob(path: string): Promise<Blob> {
  const state = useAppStore.getState();
  const h = new Headers();
  if (state.accessToken) h.set("Authorization", `Bearer ${state.accessToken}`);
  if (state.activeOrgId) h.set("X-Organization-ID", state.activeOrgId);
  const res = await fetch(`${API_PREFIX}${path}`, { credentials: "include", headers: h });
  if (!res.ok) {
    throw new ApiError(`Failed to fetch content (${res.status})`, res.status);
  }
  return await res.blob();
}

export async function streamAssistantReply(
  conversationId: string,
  payload: {
    question: string;
    knowledge_base_id?: string | null;
    document_ids?: string[] | null;
    retrieval_mode?: "hybrid" | "vector" | "keyword";
    provider_name?: string | null;
    model_name?: string | null;
    idempotency_key?: string;
  },
  callbacks: {
    signal: AbortSignal;
    onRetrieval?: (meta: { candidate_count: number; retrieval_ms: number; strategy: string }) => void;
    onToken: (delta: string) => void;
    onFinal: (message: MessageItem) => void;
    onError: (msg: string) => void;
  }
): Promise<void> {
  const state = useAppStore.getState();
  const h = new Headers({ "Content-Type": "application/json" });
  if (state.accessToken) h.set("Authorization", `Bearer ${state.accessToken}`);
  if (state.activeOrgId) h.set("X-Organization-ID", state.activeOrgId);

  const response = await fetch(`${API_PREFIX}/conversations/${conversationId}/messages/stream`, {
    method: "POST",
    credentials: "include",
    headers: h,
    body: JSON.stringify(payload),
    signal: callbacks.signal,
  });

  if (!response.ok || !response.body) {
    callbacks.onError(`Streaming failed with status ${response.status}`);
    return;
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let currentEvent = "message";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";

    for (const rawLine of lines) {
      const line = rawLine.trimEnd();
      if (line.startsWith("event:")) {
        currentEvent = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        const dataStr = line.slice(5).trim();
        if (!dataStr) continue;
        try {
          const parsed = JSON.parse(dataStr) as Record<string, unknown>;
          if (currentEvent === "retrieval" && callbacks.onRetrieval) {
            callbacks.onRetrieval(
              parsed as { candidate_count: number; retrieval_ms: number; strategy: string }
            );
          } else if (currentEvent === "token") {
            callbacks.onToken(String(parsed.delta ?? ""));
          } else if (currentEvent === "final") {
            callbacks.onFinal(parsed as unknown as MessageItem);
          } else if (currentEvent === "error") {
            callbacks.onError(String(parsed.message ?? "Streaming error"));
          }
        } catch {
          // ignore partial JSON
        }
      }
    }
  }
}
