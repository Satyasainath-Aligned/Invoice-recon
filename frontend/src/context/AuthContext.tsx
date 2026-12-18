import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { authApi } from "../api/authApi";
import {
  getStoredToken,
  registerUnauthorizedHandler,
  setStoredToken,
} from "../api/client";
import { LoginPayload, RegisterPayload, User, UserRole } from "../types/auth";

const ROLE_RANK: Record<UserRole, number> = {
  viewer: 1,
  clerk: 2,
  admin: 3,
};

interface AuthContextValue {
  user: User | null;
  loading: boolean;
  hasRole: (minimum: UserRole) => boolean;
  login: (payload: LoginPayload) => Promise<User>;
  register: (payload: RegisterPayload) => Promise<User>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  const logout = useCallback(() => {
    setStoredToken(null);
    setUser(null);
  }, []);

  useEffect(() => {
    registerUnauthorizedHandler(logout);
  }, [logout]);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setLoading(false);
      return;
    }
    authApi
      .me()
      .then((profile) => setUser(profile))
      .catch(() => {
        setStoredToken(null);
        setUser(null);
      })
      .finally(() => setLoading(false));
  }, []);

  const login = useCallback(async (payload: LoginPayload) => {
    const res = await authApi.login(payload);
    setStoredToken(res.access_token);
    setUser(res.user);
    return res.user;
  }, []);

  const register = useCallback(async (payload: RegisterPayload) => {
    return authApi.register(payload);
  }, []);

  const hasRole = useCallback(
    (minimum: UserRole) => {
      if (!user) return false;
      return ROLE_RANK[user.role] >= ROLE_RANK[minimum];
    },
    [user]
  );

  return (
    <AuthContext.Provider value={{ user, loading, hasRole, login, register, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
