import React, { createContext, useContext } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api, TOKEN_KEY, type User, type Settings } from '../lib/api';

export type AuthUser = User & { settings?: Settings | null };

export const AuthContext = createContext<{ user: AuthUser | null; isLoading: boolean; logout: () => void }>({
  user: null,
  isLoading: false,
  logout: () => undefined,
});

export function AuthProvider({
  children,
  logout,
  enabled = true,
}: {
  children: React.ReactNode;
  logout: () => void;
  enabled?: boolean;
}) {
  const token = typeof localStorage !== 'undefined' ? localStorage.getItem(TOKEN_KEY) : null;
  const query = useQuery<AuthUser>({
    queryKey: ['auth', 'me'],
    queryFn: () => api.auth.me(),
    enabled: enabled && Boolean(token),
    retry: false,
    staleTime: 60_000,
  });
  return <AuthContext.Provider value={{ user: query.data ?? null, isLoading: query.isLoading, logout }}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  return useContext(AuthContext);
}

export function clearSession(): void {
  try {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem('refresh_token');
  } catch {
    /* ignore */
  }
}

