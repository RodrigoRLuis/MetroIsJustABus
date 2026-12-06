import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { ApiError } from "../api/client";
import type {
  Account,
  AccountRole,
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

export function decodeJwtClaims(token: string, nowSeconds = Math.floor(Date.now() / 1000)): JwtClaims | null {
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

function readStoredToken(): string | null {
  try {
    const stored = window.sessionStorage.getItem(SESSION_STORAGE_KEY);
    if (!stored) {
      return null;
    }
    if (!decodeJwtClaims(stored)) {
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
  sessionExpired: boolean;
  signIn: (input: CreateSessionInput) => Promise<void>;
  register: (input: RegisterAccountInput) => Promise<Account>;
  updateProfile: (input: UpdateAccountInput) => Promise<Account>;
  deleteAccount: () => Promise<void>;
  signOut: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({
  children,
  accountsClient,
}: {
  children: ReactNode;
  accountsClient: CoreAccountsClient;
}) {
  const [token, setToken] = useState<string | null>(() => readStoredToken());
  const [account, setAccount] = useState<Account | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [sessionExpired, setSessionExpired] = useState<boolean>(false);

  const claims = token ? decodeJwtClaims(token) : null;

  const clearSession = useCallback((expired = false) => {
    try {
      window.sessionStorage.removeItem(SESSION_STORAGE_KEY);
    } catch {
      // Ignore storage errors in restricted environments.
    }
    setToken(null);
    setAccount(null);
    setSessionExpired(expired);
  }, []);

  useEffect(() => {
    if (!token) {
      setAccount(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    accountsClient
      .getOwnAccount(token)
      .then((loaded) => {
        if (!cancelled) {
          setAccount(loaded);
          setSessionExpired(false);
        }
      })
      .catch((error) => {
        if (!cancelled && error instanceof ApiError && error.status === 401) {
          clearSession(true);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [token, accountsClient, clearSession]);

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

  return (
    <AuthContext.Provider
      value={{
        token,
        claims,
        account,
        loading,
        sessionExpired,
        signIn,
        register,
        updateProfile,
        deleteAccount,
        signOut,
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
