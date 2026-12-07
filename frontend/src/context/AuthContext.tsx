import React, { createContext, useContext, useEffect, useState } from "react";
import { apiFetch, getStoredToken, setStoredToken } from "../api/client";
import type { PersonaSummary, User } from "../types/ap";

interface AuthContextValue {
  user: User | null;
  loading: boolean;
  personas: PersonaSummary[];
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
  refreshPersonas: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [personas, setPersonas] = useState<PersonaSummary[]>([]);

  const refreshPersonas = async () => {
    try {
      const list = await apiFetch<PersonaSummary[]>("/api/auth/personas");
      setPersonas(list);
    } catch {
      // ignore if backend down
    }
  };

  useEffect(() => {
    const boot = async () => {
      await refreshPersonas();
      const token = getStoredToken();
      if (token) {
        try {
          const me = await apiFetch<User>("/api/auth/me");
          setUser(me);
        } catch {
          setStoredToken(null);
          setUser(null);
        }
      }
      setLoading(false);
    };
    boot();
  }, []);

  const login = async (email: string, password: string) => {
    const res = await apiFetch<{ access_token: string; user: User }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    setStoredToken(res.access_token);
    setUser(res.user);
  };

  const logout = () => {
    setStoredToken(null);
    setUser(null);
  };

  return (
    <AuthContext.Provider value={{ user, loading, personas, login, logout, refreshPersonas }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
