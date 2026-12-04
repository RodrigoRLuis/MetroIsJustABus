import { useCallback, useEffect, useState } from "react";
import { ApiError } from "./client";
import type { ServiceClients, ServiceName } from "./services";

export type ServiceStatus = "checking" | "ready" | "degraded";

export interface ServiceHealthState {
  status: ServiceStatus;
  errorCode?: string;
  correlationId?: string;
}

export type AllServicesHealth = Record<ServiceName, ServiceHealthState>;

const INITIAL_HEALTH: AllServicesHealth = {
  core: { status: "checking" },
  ticketing: { status: "checking" },
  notification: { status: "checking" },
};

const SERVICE_NAMES: ServiceName[] = ["core", "ticketing", "notification"];

export function useServiceHealth(clients: ServiceClients) {
  const [health, setHealth] = useState<AllServicesHealth>(INITIAL_HEALTH);

  const refresh = useCallback(async () => {
    const results = await Promise.allSettled(
      SERVICE_NAMES.map((name) => clients[name].getHealth())
    );

    setHealth(() => {
      const next = { ...INITIAL_HEALTH };
      SERVICE_NAMES.forEach((name, idx) => {
        const result = results[idx];
        if (result.status === "fulfilled" && result.value.status === "ready") {
          next[name] = { status: "ready" };
        } else if (result.status === "rejected" && result.reason instanceof ApiError) {
          next[name] = {
            status: "degraded",
            errorCode: result.reason.code,
            correlationId: result.reason.correlationId,
          };
        } else {
          next[name] = {
            status: "degraded",
            errorCode: "DEPENDENCY_UNAVAILABLE",
          };
        }
      });
      return next;
    });
  }, [clients]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return { health, refresh };
}
