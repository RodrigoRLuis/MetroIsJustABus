import { useCallback, useEffect, useState } from "react";
import { ApiError } from "./client";

export interface Resource<T> {
  data: T | null;
  error: ApiError | null;
  loading: boolean;
  reload: () => void;
}

/**
 * Loads data for a screen and exposes a manual reload. No automatic polling: the BackendClient
 * already retries a GET once, and further retries are the passenger's choice (NFR-AVL-03).
 * `load` must be memoized by the caller; a new function starts a new load.
 */
export function useResource<T>(load: (() => Promise<T>) | null): Resource<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(load !== null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!load) {
      setData(null);
      setError(null);
      setLoading(false);
      return;
    }
    // Responses of an earlier load (another line, date or filter) must not overwrite the current one.
    let current = true;
    setLoading(true);
    setError(null);
    load()
      .then((value) => {
        if (current) {
          setData(value);
        }
      })
      .catch((reason: unknown) => {
        if (current) {
          setData(null);
          setError(
            reason instanceof ApiError
              ? reason
              : new ApiError("DEPENDENCY_UNAVAILABLE", String(reason), "", 0)
          );
        }
      })
      .finally(() => {
        if (current) {
          setLoading(false);
        }
      });
    return () => {
      current = false;
    };
  }, [load, attempt]);

  const reload = useCallback(() => setAttempt((n) => n + 1), []);
  return { data, error, loading, reload };
}
