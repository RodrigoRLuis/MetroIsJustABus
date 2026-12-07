import type { BackendClient } from "./client";

export type AccountRole = "passenger" | "staff";

export interface Account {
  account_id: string;
  email: string;
  display_name: string;
  role: AccountRole;
  created_at: string;
}

export interface AccessTokenResponse {
  access_token: string;
  token_type: "Bearer";
  expires_in: number;
}

export interface RegisterAccountInput {
  email: string;
  password: string;
  display_name: string;
}

export interface CreateSessionInput {
  email: string;
  password: string;
}

export interface UpdateAccountInput {
  display_name: string;
}

const MUTATION_TIMEOUT_MS = 1000;

export class CoreAccountsClient {
  constructor(private readonly client: BackendClient) {}

  registerAccount(input: RegisterAccountInput): Promise<Account> {
    return this.client.post<Account>("/api/v1/accounts", input, {
      timeoutMs: MUTATION_TIMEOUT_MS,
    });
  }

  createSession(input: CreateSessionInput): Promise<AccessTokenResponse> {
    return this.client.post<AccessTokenResponse>("/api/v1/sessions", input, {
      timeoutMs: MUTATION_TIMEOUT_MS,
    });
  }

  getOwnAccount(token: string): Promise<Account> {
    return this.client.get<Account>("/api/v1/accounts/me", { token });
  }

  updateOwnAccount(token: string, input: UpdateAccountInput): Promise<Account> {
    return this.client.patch<Account>("/api/v1/accounts/me", input, {
      token,
      timeoutMs: MUTATION_TIMEOUT_MS,
    });
  }

  deleteOwnAccount(token: string): Promise<void> {
    return this.client.delete<void>("/api/v1/accounts/me", {
      token,
      timeoutMs: MUTATION_TIMEOUT_MS,
    });
  }
}
