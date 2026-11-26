import { BackendClient } from "./client";

export type ServiceName = "core" | "ticketing" | "notification";

export interface HealthResponse {
  status: string;
  component: string;
}

export interface VersionResponse {
  version: string;
  commit: string;
  component: string;
}

export class ServiceClient {
  readonly name: ServiceName;
  protected readonly client: BackendClient;

  constructor(name: ServiceName, client: BackendClient) {
    this.name = name;
    this.client = client;
  }

  getHealth(correlationId?: string): Promise<HealthResponse> {
    return this.client.get<HealthResponse>("/health", correlationId);
  }

  getVersion(correlationId?: string): Promise<VersionResponse> {
    return this.client.get<VersionResponse>("/version", correlationId);
  }
}

export type ServiceClients = Record<ServiceName, ServiceClient>;

export function createServiceClients(overrides?: {
  coreBaseUrl?: string;
  ticketingBaseUrl?: string;
  notificationBaseUrl?: string;
  fetchImpl?: typeof fetch;
}): ServiceClients {
  const env = (import.meta as unknown as { env?: Record<string, string | undefined> }).env ?? {};
  const fetchImpl = overrides?.fetchImpl;

  return {
    core: new ServiceClient(
      "core",
      new BackendClient({
        baseUrl: overrides?.coreBaseUrl ?? env.VITE_CORE_API_URL ?? "/api/core",
        fetchImpl,
      })
    ),
    ticketing: new ServiceClient(
      "ticketing",
      new BackendClient({
        baseUrl: overrides?.ticketingBaseUrl ?? env.VITE_TICKETING_API_URL ?? "/api/ticketing",
        fetchImpl,
      })
    ),
    notification: new ServiceClient(
      "notification",
      new BackendClient({
        baseUrl:
          overrides?.notificationBaseUrl ?? env.VITE_NOTIFICATION_API_URL ?? "/api/notification",
        fetchImpl,
      })
    ),
  };
}
