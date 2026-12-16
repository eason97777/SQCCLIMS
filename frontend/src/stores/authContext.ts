import { createContext, useContext } from "react";
import type { AuthRole } from "../types/auth";

export type AuthStatus = "loading" | "ready";

export type AuthState = {
  status: AuthStatus;
  authEnabled: boolean;
  authenticated: boolean;
  role: AuthRole | null;
  /** True only when auth is enabled and the user is not yet authenticated. */
  gated: boolean;
  login: (token: string) => Promise<void>;
  logout: () => void;
};

export class InvalidTokenError extends Error {
  constructor(message = "访问令牌无效，请检查后重试") {
    super(message);
    this.name = "InvalidTokenError";
  }
}

export const AuthContext = createContext<AuthState | null>(null);

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return ctx;
}
