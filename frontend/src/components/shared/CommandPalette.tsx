import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Activity,
  BarChart3,
  BookOpen,
  FileText,
  FlaskConical,
  LayoutDashboard,
  MessageSquare,
  Search,
  Settings,
  ShieldCheck,
  Upload,
  Users,
} from "lucide-react";
import { useAppStore } from "@/stores/authStore";

const COMMANDS = [
  { label: "Organization Dashboard", path: "/app", icon: LayoutDashboard },
  { label: "AI Assistant", path: "/app/assistant", icon: MessageSquare },
  { label: "Document Library", path: "/app/documents", icon: FileText },
  { label: "Upload Documents", path: "/app/documents/upload", icon: Upload },
  { label: "Knowledge Bases", path: "/app/knowledge-bases", icon: BookOpen },
  { label: "Intelligent Search", path: "/app/search", icon: Search },
  { label: "AI Analytics", path: "/app/analytics", icon: BarChart3 },
  { label: "Evaluation Dashboard", path: "/app/evaluations", icon: FlaskConical },
  { label: "Team Management", path: "/app/team", icon: Users },
  { label: "AI Model Settings", path: "/app/settings/models", icon: Settings },
  { label: "Audit Logs", path: "/app/audit-logs", icon: ShieldCheck },
  { label: "System Health", path: "/app/health", icon: Activity },
];

export const CommandPalette: React.FC = () => {
  const open = useAppStore((s) => s.commandPaletteOpen);
  const setOpen = useAppStore((s) => s.setCommandPaletteOpen);
  const [query, setQuery] = useState("");
  const navigate = useNavigate();

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen(!useAppStore.getState().commandPaletteOpen);
      } else if (e.key === "Escape" && useAppStore.getState().commandPaletteOpen) {
        setOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [setOpen]);

  if (!open) return null;

  const filtered = COMMANDS.filter((c) =>
    c.label.toLowerCase().includes(query.trim().toLowerCase())
  );

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/40 pt-24 px-4"
      onClick={() => setOpen(false)}
      role="dialog"
      aria-modal="true"
      aria-label="Command palette"
    >
      <div
        className="w-full max-w-lg rounded-lg border border-zinc-200 bg-white shadow-xl dark:border-zinc-800 dark:bg-zinc-900"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center border-b border-zinc-200 px-3 dark:border-zinc-800">
          <Search className="h-4 w-4 text-zinc-400" />
          <input
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Jump to workspace view or search..."
            className="h-11 w-full bg-transparent px-2.5 text-sm outline-none"
          />
          <kbd className="rounded border border-zinc-200 px-1.5 py-0.5 text-[10px] text-zinc-500 dark:border-zinc-700">
            ESC
          </kbd>
        </div>
        <div className="max-h-72 overflow-y-auto p-1.5">
          {filtered.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.path}
                type="button"
                onClick={() => {
                  navigate(item.path);
                  setOpen(false);
                  setQuery("");
                }}
                className="flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-sm text-zinc-700 hover:bg-zinc-100 dark:text-zinc-200 dark:hover:bg-zinc-800"
              >
                <Icon className="h-4 w-4 text-zinc-400" />
                <span>{item.label}</span>
              </button>
            );
          })}
          {query.trim() ? (
            <button
              type="button"
              onClick={() => {
                navigate(`/app/search?q=${encodeURIComponent(query.trim())}`);
                setOpen(false);
                setQuery("");
              }}
              className="mt-1 flex w-full items-center gap-2.5 rounded-md border-t border-zinc-100 px-2.5 py-2 text-left text-sm font-medium text-teal-600 hover:bg-zinc-100 dark:border-zinc-800 dark:hover:bg-zinc-800"
            >
              <Search className="h-4 w-4" />
              <span>Search documents for &ldquo;{query.trim()}&rdquo;</span>
            </button>
          ) : null}
        </div>
      </div>
    </div>
  );
};
