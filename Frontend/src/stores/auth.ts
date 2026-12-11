import { create } from "zustand";

import type { ActiveContext, ContextOption, LoginResponse, MeResponse, RoleBrief, UserProfile } from "@/api/types";

export type AuthStatus = "loading" | "authenticated" | "anonymous";

interface AuthState {
  /** `loading` tant que la session n'a pas été restaurée via le cookie HttpOnly. */
  status: AuthStatus;
  /** Access token en mémoire uniquement (jamais localStorage/sessionStorage). */
  accessToken: string | null;
  user: UserProfile | null;
  permissions: string[];
  roles: RoleBrief[];
  contexts: ContextOption[];
  context: ActiveContext;
  setSession: (session: LoginResponse) => void;
  setMe: (me: MeResponse) => void;
  setAccessToken: (accessToken: string) => void;
  setContext: (context: ActiveContext) => void;
  setTheme: (theme: "light" | "dark") => void;
  clear: () => void;
}

export const useAuthStore = create<AuthState>()((set) => ({
  status: "loading",
  accessToken: null,
  user: null,
  permissions: [],
  roles: [],
  contexts: [],
  context: { company_id: null, site_id: null },
  setSession: (session) =>
    set({
      status: "authenticated",
      accessToken: session.access_token,
      user: session.user,
      permissions: session.permissions,
      roles: session.roles,
      contexts: session.contexts,
      context: session.context,
    }),
  setMe: (me) =>
    set({
      status: "authenticated",
      user: me.user,
      permissions: me.permissions,
      roles: me.roles,
      contexts: me.contexts,
      context: me.context,
    }),
  setAccessToken: (accessToken) => set({ accessToken }),
  setContext: (context) => set({ context }),
  setTheme: (theme) => set((state) => (state.user ? { user: { ...state.user, theme } } : {})),
  clear: () =>
    set({
      status: "anonymous",
      accessToken: null,
      user: null,
      permissions: [],
      roles: [],
      contexts: [],
      context: { company_id: null, site_id: null },
    }),
}));
