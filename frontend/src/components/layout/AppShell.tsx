import React, { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  Activity,
  BarChart3,
  BookOpen,
  Cpu,
  FileText,
  FlaskConical,
  FolderTree,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquare,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  Search,
  Settings,
  ShieldAlert,
  ShieldCheck,
  Sun,
  User,
  Users,
} from "lucide-react";
import { CommandPalette } from "@/components/shared/CommandPalette";
import { SourceInspector } from "@/components/shared/SourceInspector";
import { apiFetch } from "@/services/apiClient";
import { useAppStore } from "@/stores/authStore";
import { cn } from "@/utils/cn";

const NAV_ITEMS = [
  { to: "/app", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/app/assistant", label: "AI Assistant", icon: MessageSquare },
  { to: "/app/history", label: "History", icon: History },
  { to: "/app/documents", label: "Documents", icon: FileText },
  { to: "/app/knowledge-bases", label: "Knowledge Bases", icon: BookOpen },
  { to: "/app/collections", label: "Collections", icon: FolderTree },
  { to: "/app/search", label: "Search", icon: Search },
  { to: "/app/analytics", label: "Analytics", icon: BarChart3 },
  { to: "/app/evaluations", label: "Evaluations", icon: FlaskConical },
  { to: "/app/ingestion", label: "Ingestion Jobs", icon: Activity },
  { to: "/app/team", label: "Team", icon: Users },
  { to: "/app/roles", label: "Roles & RBAC", icon: ShieldCheck },
  { to: "/app/settings/models", label: "AI Models", icon: Cpu },
  { to: "/app/settings/organization", label: "Org Settings", icon: Settings },
  { to: "/app/audit-logs", label: "Audit Logs", icon: ShieldAlert },
  { to: "/app/health", label: "System Health", icon: Activity },
];

export const AppShell: React.FC = () => {
  const {
    user,
    organizations,
    activeOrgId,
    setActiveOrgId,
    clearAuth,
    theme,
    toggleTheme,
    sidebarCollapsed,
    toggleSidebar,
    inspectorCitation,
    setInspectorCitation,
    setCommandPaletteOpen,
  } = useAppStore();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [inspectorWidth, setInspectorWidth] = useState(340);
  const navigate = useNavigate();

  const handleLogout = async () => {
    try {
      await apiFetch("/auth/logout", { method: "POST" });
    } catch {
      // clear local state even if backend unreachable
    }
    clearAuth();
    navigate("/login");
  };

  return (
    <div className="flex h-screen flex-col bg-white text-zinc-900 dark:bg-zinc-950 dark:text-zinc-100">
      <CommandPalette />

      {/* Top Navigation Bar */}
      <header className="flex h-12 shrink-0 items-center justify-between border-b border-zinc-200 px-3 dark:border-zinc-800">
        <div className="flex items-center gap-2">
          <button
            type="button"
            className="rounded p-1.5 text-zinc-500 hover:bg-zinc-100 md:hidden dark:hover:bg-zinc-800"
            onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
            aria-label="Toggle navigation"
          >
            <Menu className="h-4 w-4" />
          </button>
          <button
            type="button"
            className="hidden rounded p-1.5 text-zinc-500 hover:bg-zinc-100 md:inline-flex dark:hover:bg-zinc-800"
            onClick={toggleSidebar}
            aria-label="Collapse sidebar"
          >
            {sidebarCollapsed ? <PanelLeftOpen className="h-4 w-4" /> : <PanelLeftClose className="h-4 w-4" />}
          </button>

          <div className="flex items-center gap-2 font-semibold tracking-tight">
            <span className="flex h-6 w-6 items-center justify-center rounded bg-teal-600 text-xs font-bold text-white">
              R
            </span>
            <span className="text-sm">RAGDi</span>
          </div>

          {organizations.length > 0 ? (
            <select
              aria-label="Active workspace"
              value={activeOrgId ?? ""}
              onChange={(e) => setActiveOrgId(e.target.value)}
              className="ml-2 h-7 rounded border border-zinc-200 bg-zinc-50 px-2 text-xs font-medium dark:border-zinc-800 dark:bg-zinc-900"
            >
              {organizations.map((org) => (
                <option key={org.id} value={org.id}>
                  {org.name} ({org.role})
                </option>
              ))}
            </select>
          ) : null}
        </div>

        <button
          type="button"
          onClick={() => setCommandPaletteOpen(true)}
          className="hidden h-7 w-72 items-center justify-between rounded-md border border-zinc-200 bg-zinc-50 px-2.5 text-xs text-zinc-500 hover:border-zinc-300 sm:flex dark:border-zinc-800 dark:bg-zinc-900"
        >
          <span className="flex items-center gap-1.5">
            <Search className="h-3.5 w-3.5" />
            Search or jump to...
          </span>
          <kbd className="rounded border border-zinc-200 px-1 text-[10px] dark:border-zinc-700">
            Ctrl K
          </kbd>
        </button>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={toggleTheme}
            aria-label="Toggle color theme"
            className="rounded p-1.5 text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"
          >
            {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
          <button
            type="button"
            onClick={() => navigate("/app/profile")}
            className="flex items-center gap-1.5 rounded px-2 py-1 text-xs font-medium hover:bg-zinc-100 dark:hover:bg-zinc-800"
          >
            <User className="h-3.5 w-3.5 text-zinc-500" />
            <span className="hidden sm:inline">{user?.full_name ?? "Account"}</span>
          </button>
          <button
            type="button"
            onClick={handleLogout}
            aria-label="Log out"
            className="rounded p-1.5 text-zinc-500 hover:bg-zinc-100 hover:text-red-600 dark:hover:bg-zinc-800"
          >
            <LogOut className="h-4 w-4" />
          </button>
        </div>
      </header>

      {/* Three-Panel Body */}
      <div className="flex min-h-0 flex-1 overflow-hidden">
        {/* Left Navigation Sidebar */}
        <aside
          className={cn(
            "ragdi-scroll shrink-0 overflow-y-auto border-r border-zinc-200 bg-zinc-50/70 p-2 dark:border-zinc-800 dark:bg-zinc-900/40",
            sidebarCollapsed ? "hidden md:block md:w-14" : "hidden md:block md:w-56",
            mobileMenuOpen && "fixed inset-y-12 left-0 z-40 block w-56 bg-white dark:bg-zinc-950"
          )}
        >
          <nav className="space-y-0.5" aria-label="Primary workspace navigation">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  onClick={() => setMobileMenuOpen(false)}
                  className={({ isActive }) =>
                    cn(
                      "flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors",
                      isActive
                        ? "bg-teal-50 text-teal-700 dark:bg-teal-950/60 dark:text-teal-300"
                        : "text-zinc-600 hover:bg-zinc-100 hover:text-zinc-900 dark:text-zinc-400 dark:hover:bg-zinc-800/60 dark:hover:text-zinc-100"
                    )
                  }
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  {!sidebarCollapsed ? <span className="truncate">{item.label}</span> : null}
                </NavLink>
              );
            })}
          </nav>
        </aside>

        {/* Center Main Workspace */}
        <main className="ragdi-scroll min-w-0 flex-1 overflow-y-auto p-4 md:p-6">
          <Outlet />
        </main>

        {/* Right Source Inspector Panel */}
        {inspectorCitation ? (
          <aside
            style={{ width: inspectorWidth }}
            className="hidden shrink-0 flex-col border-l border-zinc-200 bg-white lg:flex dark:border-zinc-800 dark:bg-zinc-900/40"
          >
            <div className="flex items-center justify-between border-b border-zinc-200 px-3 py-1.5 text-[11px] text-zinc-500 dark:border-zinc-800">
              <span>Inspector</span>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => setInspectorWidth((w) => (w === 340 ? 440 : 340))}
                  className="rounded px-1.5 py-0.5 hover:bg-zinc-100 dark:hover:bg-zinc-800"
                >
                  {inspectorWidth === 340 ? "Widen" : "Narrow"}
                </button>
                <button
                  type="button"
                  onClick={() => setInspectorCitation(null)}
                  className="rounded p-1 hover:bg-zinc-100 dark:hover:bg-zinc-800"
                >
                  <PanelRightClose className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
            <SourceInspector />
          </aside>
        ) : null}
      </div>
    </div>
  );
};
