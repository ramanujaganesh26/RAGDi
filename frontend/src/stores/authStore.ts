import { create } from "zustand";
import { createJSONStorage, persist, type StateStorage } from "zustand/middleware";
import type { AuthTokenResponse, CitationItem, OrganizationSummary, UserSummary } from "@/types/api";

const safeStorage: StateStorage = {
  getItem: (name) => {
    try {
      return typeof window !== "undefined" && window.localStorage
        ? window.localStorage.getItem(name)
        : null;
    } catch {
      return null;
    }
  },
  setItem: (name, value) => {
    try {
      if (typeof window !== "undefined" && window.localStorage) {
        window.localStorage.setItem(name, value);
      }
    } catch {
      // ignore storage errors in restricted environments
    }
  },
  removeItem: (name) => {
    try {
      if (typeof window !== "undefined" && window.localStorage) {
        window.localStorage.removeItem(name);
      }
    } catch {
      // ignore
    }
  },
};

interface AppState {
  accessToken: string | null;
  csrfToken: string | null;
  user: UserSummary | null;
  organizations: OrganizationSummary[];
  activeOrgId: string | null;
  theme: "light" | "dark";
  sidebarCollapsed: boolean;
  inspectorCitation: CitationItem | null;
  commandPaletteOpen: boolean;

  setAuth: (payload: AuthTokenResponse) => void;
  setOrganizations: (orgs: OrganizationSummary[]) => void;
  setActiveOrgId: (orgId: string) => void;
  clearAuth: () => void;
  toggleTheme: () => void;
  toggleSidebar: () => void;
  setInspectorCitation: (citation: CitationItem | null) => void;
  setCommandPaletteOpen: (open: boolean) => void;
}

export const useAppStore = create<AppState>()(
  persist(
    (set, get) => ({
      accessToken: null,
      csrfToken: null,
      user: null,
      organizations: [],
      activeOrgId: null,
      theme: "light",
      sidebarCollapsed: false,
      inspectorCitation: null,
      commandPaletteOpen: false,

      setAuth: (payload) => {
        const currentOrg = get().activeOrgId;
        const stillValid = payload.organizations.some((o) => o.id === currentOrg);
        const nextOrg = stillValid ? currentOrg : (payload.organizations[0]?.id ?? null);
        set({
          accessToken: payload.access_token,
          csrfToken: payload.csrf_token,
          user: payload.user,
          organizations: payload.organizations,
          activeOrgId: nextOrg,
        });
      },

      setOrganizations: (orgs) => {
        const currentOrg = get().activeOrgId;
        const valid = orgs.some((o) => o.id === currentOrg);
        set({
          organizations: orgs,
          activeOrgId: valid ? currentOrg : (orgs[0]?.id ?? null),
        });
      },

      setActiveOrgId: (orgId) => set({ activeOrgId: orgId, inspectorCitation: null }),

      clearAuth: () =>
        set({
          accessToken: null,
          csrfToken: null,
          user: null,
          organizations: [],
          activeOrgId: null,
          inspectorCitation: null,
        }),

      toggleTheme: () => {
        const next = get().theme === "light" ? "dark" : "light";
        document.documentElement.classList.toggle("dark", next === "dark");
        set({ theme: next });
      },

      toggleSidebar: () => set({ sidebarCollapsed: !get().sidebarCollapsed }),

      setInspectorCitation: (citation) => set({ inspectorCitation: citation }),

      setCommandPaletteOpen: (open) => set({ commandPaletteOpen: open }),
    }),
    {
      name: "ragdi-app-state",
      storage: createJSONStorage(() => safeStorage),
      partialize: (state) => ({
        accessToken: state.accessToken,
        csrfToken: state.csrfToken,
        user: state.user,
        organizations: state.organizations,
        activeOrgId: state.activeOrgId,
        theme: state.theme,
        sidebarCollapsed: state.sidebarCollapsed,
      }),
    }
  )
);
