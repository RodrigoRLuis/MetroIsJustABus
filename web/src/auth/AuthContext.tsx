import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { ApiError, toApiError } from "../api/client";
import type {
  Account,
  AccountRole,
  ChangePasswordInput,
  CoreAccountsClient,
  CreateSessionInput,
  RegisterAccountInput,
  UpdateAccountInput,
} from "../api/coreAccounts";

export const SESSION_STORAGE_KEY = "metro_access_token";

export interface JwtClaims {
  sub: string;
  role: AccountRole;
  exp: number;
}

/** Current time in seconds since the epoch. Injected so tests never depend on the real clock. */
export type Clock = () => number;

export const systemClock: Clock = () => Math.floor(Date.now() / 1000);

export function decodeJwtClaims(token: string, nowSeconds = systemClock()): JwtClaims | null {
  try {
    const parts = token.split(".");
    if (parts.length !== 3) {
      return null;
    }
    const base64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    const padded = base64.padEnd(base64.length + ((4 - (base64.length % 4)) % 4), "=");
    const payload = JSON.parse(atob(padded)) as Partial<JwtClaims>;
    if (
      typeof payload.sub !== "string" ||
      (payload.role !== "passenger" && payload.role !== "staff") ||
      typeof payload.exp !== "number"
    ) {
      return null;
    }
    if (payload.exp <= nowSeconds) {
      return null;
    }
    return { sub: payload.sub, role: payload.role, exp: payload.exp };
  } catch {
    return null;
  }
}

function readStoredToken(nowSeconds: number): string | null {
  try {
    const stored = window.sessionStorage.getItem(SESSION_STORAGE_KEY);
    if (!stored) {
      return null;
    }
    if (!decodeJwtClaims(stored, nowSeconds)) {
      window.sessionStorage.removeItem(SESSION_STORAGE_KEY);
      return null;
    }
    return stored;
  } catch {
    return null;
  }
}

interface AuthContextValue {
  token: string | null;
  claims: JwtClaims | null;
  account: Account | null;
  loading: boolean;
  loadError: ApiError | null;
  reloadAccount: () => void;
  sessionExpired: boolean;
  signIn: (input: CreateSessionInput) => Promise<void>;
  register: (input: RegisterAccountInput) => Promise<Account>;
  updateProfile: (input: UpdateAccountInput) => Promise<Account>;
  changePassword: (input: ChangePasswordInput) => Promise<void>;
  deleteAccount: () => Promise<void>;
  signOut: () => void;
  /** Ends a session another service rejected with 401, showing the "session expired" notice. */
  expireSession: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({
  children,
  accountsClient,
  nowSeconds = systemClock,
}: {
  children: ReactNode;
  accountsClient: CoreAccountsClient;
  nowSeconds?: Clock;
}) {
  const [token, setToken] = useState<string | null>(() => readStoredToken(nowSeconds()));
  const [account, setAccount] = useState<Account | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [loadError, setLoadError] = useState<ApiError | null>(null);
  // Bumped by reloadAccount() so the profile effect re-runs without changing the token.
  const [reloadCount, setReloadCount] = useState(0);
  const [sessionExpired, setSessionExpired] = useState<boolean>(false);
  // Bumped whenever the session ends. Another service's 401 can end it while the account read is
  // still running, before React runs that effect's cleanup, so its late answer must be ignored.
  const sessionGeneration = useRef(0);

  const claims = token ? decodeJwtClaims(token, nowSeconds()) : null;

  const clearSession = useCallback((expired = false) => {
    sessionGeneration.current += 1;
    try {
      window.sessionStorage.removeItem(SESSION_STORAGE_KEY);
    } catch {
      // Ignore storage errors in restricted environments.
    }
    setToken(null);
    setAccount(null);
    setLoadError(null);
    setSessionExpired(expired);
  }, []);

  useEffect(() => {
    if (!token) {
      setAccount(null);
      return;
    }
    const generation = sessionGeneration.current;
    let cancelled = false;
    const stale = () => cancelled || generation !== sessionGeneration.current;
    setLoading(true);
    setLoadError(null);
    accountsClient
      .getOwnAccount(token)
      .then((loaded) => {
        if (!stale()) {
          setAccount(loaded);
          setSessionExpired(false);
        }
      })
      .catch((error) => {
        if (stale()) {
          return;
        }
        if (error instanceof ApiError && error.status === 401) {
          clearSession(true);
          return;
        }
        // Keep the still-valid token on outages so the user can retry (TD-004, NFR-AVL-03).
        setLoadError(toApiError(error));
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [token, accountsClient, clearSession, reloadCount]);

  const reloadAccount = useCallback(() => setReloadCount((n) => n + 1), []);

  const signIn = useCallback(
    async (input: CreateSessionInput) => {
      const res = await accountsClient.createSession(input);
      try {
        window.sessionStorage.setItem(SESSION_STORAGE_KEY, res.access_token);
      } catch {
        // Ignore storage errors.
      }
      setSessionExpired(false);
      setToken(res.access_token);
    },
    [accountsClient]
  );

  const register = useCallback(
    (input: RegisterAccountInput) => accountsClient.registerAccount(input),
    [accountsClient]
  );

  const updateProfile = useCallback(
    async (input: UpdateAccountInput) => {
      if (!token) {
        throw new ApiError("AUTHENTICATION_REQUIRED", "Authentication required", "", 401);
      }
      try {
        const updated = await accountsClient.updateOwnAccount(token, input);
        setAccount(updated);
        return updated;
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) {
          clearSession(true);
        }
        throw error;
      }
    },
    [token, accountsClient, clearSession]
  );

  const changePassword = useCallback(
    async (input: ChangePasswordInput) => {
      if (!token) {
        throw new ApiError("AUTHENTICATION_REQUIRED", "Authentication required", "", 401);
      }
      try {
        await accountsClient.changeOwnPassword(token, input);
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) {
          clearSession(true);
        }
        throw error;
      }
    },
    [token, accountsClient, clearSession]
  );

  const deleteAccount = useCallback(async () => {
    if (!token) {
      throw new ApiError("AUTHENTICATION_REQUIRED", "Authentication required", "", 401);
    }
    try {
      await accountsClient.deleteOwnAccount(token);
      clearSession(false);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        clearSession(true);
      }
      throw error;
    }
  }, [token, accountsClient, clearSession]);

  const signOut = useCallback(() => {
    clearSession(false);
  }, [clearSession]);

  const expireSession = useCallback(() => {
    clearSession(true);
  }, [clearSession]);

  return (
    <AuthContext.Provider
      value={{
        token,
        claims,
        account,
        loading,
        loadError,
        reloadAccount,
        sessionExpired,
        signIn,
        register,
        updateProfile,
        changePassword,
        deleteAccount,
        signOut,
        expireSession,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return ctx;
}
