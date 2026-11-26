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

export function generateCorrelationId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `cid-${Date.now()}-${Math.random().toString(16).slice(2, 10)}`;
}

export interface BackendClientOptions {
  baseUrl: string;
  timeoutMs?: number;
  retryDelayMs?: number;
  fetchImpl?: typeof fetch;
}

export class BackendClient {
  private readonly baseUrl: string;
  private readonly timeoutMs: number;
  private readonly retryDelayMs: number;
  private readonly fetchImpl: typeof fetch;

  constructor(options: BackendClientOptions) {
    this.baseUrl = options.baseUrl.replace(/\/+$/, "");
    this.timeoutMs = options.timeoutMs ?? 2000;
    this.retryDelayMs = options.retryDelayMs ?? 50;
    this.fetchImpl = options.fetchImpl ?? ((input, init) => fetch(input, init));
  }

  async get<T>(path: string, correlationId?: string): Promise<T> {
    const cid = correlationId ?? generateCorrelationId();
    const attempt = () => this.request<T>("GET", path, cid);

    try {
      return await attempt();
    } catch (error) {
      const retryable =
        error instanceof ApiError &&
        (error.status === 503 || error.status === 0);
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
    options?: { correlationId?: string; idempotencyKey?: string }
  ): Promise<T> {
    const cid = options?.correlationId ?? generateCorrelationId();
    const extraHeaders: Record<string, string> = {
      "Content-Type": "application/json",
    };
    if (options?.idempotencyKey) {
      extraHeaders["Idempotency-Key"] = options.idempotencyKey;
    }
    return this.request<T>("POST", path, cid, JSON.stringify(body), extraHeaders);
  }

  private async request<T>(
    method: "GET" | "POST",
    path: string,
    correlationId: string,
    body?: string,
    extraHeaders?: Record<string, string>
  ): Promise<T> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.timeoutMs);

    try {
      const response = await this.fetchImpl(`${this.baseUrl}${path}`, {
        method,
        headers: {
          "X-Correlation-Id": correlationId,
          ...extraHeaders,
        },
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
