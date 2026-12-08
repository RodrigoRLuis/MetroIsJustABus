export interface ErrorEnvelope {
  error: {
    code: string;
    message: string;
    correlation_id?: string;
  };
}

export class ApiError extends Error {
  readonly code: string;
  readonly correlationId: string;
  readonly status: number;

  constructor(code: string, message: string, correlationId: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.correlationId = correlationId;
    this.status = status;
  }
}

/** Any failure as an `ApiError`: an unexpected one reads as the dependency being unavailable. */
export function toApiError(reason: unknown): ApiError {
  return reason instanceof ApiError
    ? reason
    : new ApiError("DEPENDENCY_UNAVAILABLE", String(reason), "", 0);
}

export function generateCorrelationId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  const bytes = new Uint8Array(16);
  if (typeof crypto !== "undefined" && typeof crypto.getRandomValues === "function") {
    crypto.getRandomValues(bytes);
  } else {
    for (let i = 0; i < bytes.length; i += 1) {
      bytes[i] = Math.floor(Math.random() * 256);
    }
  }
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

export interface BackendClientOptions {
  baseUrl: string;
  timeoutMs?: number;
  retryDelayMs?: number;
  fetchImpl?: typeof fetch;
}

export interface RequestOptions {
  correlationId?: string;
  timeoutMs?: number;
  token?: string;
}

// 0 stands for a timeout or a network failure, where no response arrived.
const RETRYABLE_STATUSES = new Set([0, 502, 503, 504]);

export class BackendClient {
  private readonly baseUrl: string;
  private readonly timeoutMs: number;
  private readonly retryDelayMs: number;
  private readonly fetchImpl: typeof fetch;

  constructor(options: BackendClientOptions) {
    this.baseUrl = options.baseUrl.replace(/\/+$/, "");
    // Default to consultation profile (config.yaml): 200 ms timeout, 1 retry after 50 ms.
    this.timeoutMs = options.timeoutMs ?? 200;
    this.retryDelayMs = options.retryDelayMs ?? 50;
    this.fetchImpl = options.fetchImpl ?? ((input, init) => fetch(input, init));
  }

  async get<T>(path: string, options?: string | RequestOptions): Promise<T> {
    const resolved = typeof options === "string" ? { correlationId: options } : options;
    const cid = resolved?.correlationId ?? generateCorrelationId();
    const timeoutMs = resolved?.timeoutMs ?? this.timeoutMs;
    const attempt = () =>
      this.request<T>("GET", path, cid, timeoutMs, undefined, undefined, resolved?.token);

    try {
      return await attempt();
    } catch (error) {
      // 502 and 504 come from nginx when the backend is down or does not answer; like a 503 or a
      // timeout they may pass, so a GET is tried once more (NFR-COM-05).
      const retryable = error instanceof ApiError && RETRYABLE_STATUSES.has(error.status);
      if (!retryable) {
        throw error;
      }
      if (this.retryDelayMs > 0) {
        await new Promise((resolve) => setTimeout(resolve, this.retryDelayMs));
      }
      return attempt();
    }
  }

  async post<T>(
    path: string,
    body: unknown,
    options?: RequestOptions & { idempotencyKey?: string }
  ): Promise<T> {
    const cid = options?.correlationId ?? generateCorrelationId();
    const timeoutMs = options?.timeoutMs ?? this.timeoutMs;
    const extraHeaders: Record<string, string> = {
      "Content-Type": "application/json",
    };
    if (options?.idempotencyKey) {
      extraHeaders["Idempotency-Key"] = options.idempotencyKey;
    }
    return this.request<T>(
      "POST",
      path,
      cid,
      timeoutMs,
      JSON.stringify(body),
      extraHeaders,
      options?.token
    );
  }

  async patch<T>(path: string, body: unknown, options?: RequestOptions): Promise<T> {
    const cid = options?.correlationId ?? generateCorrelationId();
    const timeoutMs = options?.timeoutMs ?? this.timeoutMs;
    return this.request<T>(
      "PATCH",
      path,
      cid,
      timeoutMs,
      JSON.stringify(body),
      { "Content-Type": "application/json" },
      options?.token
    );
  }

  async put<T>(path: string, body: unknown, options?: RequestOptions): Promise<T> {
    const cid = options?.correlationId ?? generateCorrelationId();
    const timeoutMs = options?.timeoutMs ?? this.timeoutMs;
    return this.request<T>(
      "PUT",
      path,
      cid,
      timeoutMs,
      JSON.stringify(body),
      { "Content-Type": "application/json" },
      options?.token
    );
  }

  async delete<T = void>(path: string, options?: RequestOptions): Promise<T> {
    const cid = options?.correlationId ?? generateCorrelationId();
    const timeoutMs = options?.timeoutMs ?? this.timeoutMs;
    return this.request<T>("DELETE", path, cid, timeoutMs, undefined, undefined, options?.token);
  }

  private async request<T>(
    method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE",
    path: string,
    correlationId: string,
    timeoutMs: number,
    body?: string,
    extraHeaders?: Record<string, string>,
    token?: string
  ): Promise<T> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);

    try {
      const headers: Record<string, string> = {
        "X-Correlation-Id": correlationId,
        ...extraHeaders,
      };
      if (token) {
        headers.Authorization = `Bearer ${token}`;
      }

      const response = await this.fetchImpl(`${this.baseUrl}${path}`, {
        method,
        headers,
        body,
        signal: controller.signal,
      });

      const responseCid = response.headers?.get("X-Correlation-Id") || correlationId;

      if (!response.ok) {
        let code = response.status === 503 ? "DEPENDENCY_UNAVAILABLE" : "HTTP_ERROR";
        let message = `Request failed with status ${response.status}`;
        let envelopeCid = responseCid;

        try {
          const parsed = (await response.json()) as Partial<ErrorEnvelope>;
          if (parsed?.error?.code) {
            code = parsed.error.code;
            message = parsed.error.message || message;
            envelopeCid = parsed.error.correlation_id || responseCid;
          }
        } catch {
          // Non-JSON error body; keep fallback code and correlationId.
        }

        throw new ApiError(code, message, envelopeCid, response.status);
      }

      if (response.status === 204) {
        return undefined as T;
      }

      return (await response.json()) as T;
    } catch (error) {
      if (error instanceof ApiError) {
        throw error;
      }
      const isAbort = error instanceof Error && error.name === "AbortError";
      throw new ApiError(
        isAbort ? "REQUEST_TIMEOUT" : "DEPENDENCY_UNAVAILABLE",
        isAbort ? "Backend request timed out" : "Backend service is unreachable",
        correlationId,
        0
      );
    } finally {
      clearTimeout(timer);
    }
  }
}
