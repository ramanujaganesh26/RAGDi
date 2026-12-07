import React from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { BookOpen, FileText, MessageSquare, Search, Upload } from "lucide-react";
import { Button, Card, StatusBadge } from "@/components/ui/Primitives";
import { apiFetch } from "@/services/apiClient";
import { useAppStore } from "@/stores/authStore";
import type { AnalyticsSummary, ConversationItem, DocumentItem } from "@/types/api";
import { formatRelativeDate } from "@/utils/cn";

export const DashboardPage: React.FC = () => {
  const activeOrgId = useAppStore((s) => s.activeOrgId);

  const { data: analytics } = useQuery({
    queryKey: ["analytics", activeOrgId],
    queryFn: () => apiFetch<AnalyticsSummary>("/analytics/summary"),
    enabled: Boolean(activeOrgId),
  });

  const { data: recentDocs = [] } = useQuery({
    queryKey: ["documents", activeOrgId, "recent"],
    queryFn: () => apiFetch<DocumentItem[]>("/documents?limit=5"),
    enabled: Boolean(activeOrgId),
  });

  const { data: recentConvs = [] } = useQuery({
    queryKey: ["conversations", activeOrgId],
    queryFn: () => apiFetch<ConversationItem[]>("/conversations"),
    enabled: Boolean(activeOrgId),
  });

  const stats = [
    { label: "Total Documents", value: analytics?.total_documents ?? 0 },
    { label: "Indexed & Ready", value: analytics?.indexed_documents ?? 0 },
    { label: "Knowledge Bases", value: analytics?.total_knowledge_bases ?? 0 },
    { label: "Questions Answered", value: analytics?.total_questions ?? 0 },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Organization Overview</h1>
          <p className="text-xs text-zinc-500">
            Real-time operational snapshot of your knowledge bases, documents, and AI assistant.
          </p>
        </div>
        <div className="flex gap-2">
          <Link to="/app/documents/upload">
            <Button variant="secondary" size="sm">
              <Upload className="h-3.5 w-3.5" />
              Upload Documents
            </Button>
          </Link>
          <Link to="/app/assistant">
            <Button size="sm">
              <MessageSquare className="h-3.5 w-3.5" />
              Ask Assistant
            </Button>
          </Link>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {stats.map((s) => (
          <Card key={s.label} className="p-4">
            <div className="text-xs font-medium text-zinc-500">{s.label}</div>
            <div className="mt-1.5 text-2xl font-semibold tracking-tight">{s.value}</div>
          </Card>
        ))}
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="p-4">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-semibold">Recent Documents</h2>
            <Link to="/app/documents" className="text-xs text-teal-600 hover:underline">
              View all
            </Link>
          </div>
          {recentDocs.length === 0 ? (
            <p className="py-6 text-center text-xs text-zinc-500">
              No documents uploaded yet. Upload PDFs, DOCX, spreadsheets, or Markdown files to begin.
            </p>
          ) : (
            <div className="divide-y divide-zinc-100 dark:divide-zinc-800">
              {recentDocs.map((doc) => (
                <Link
                  key={doc.id}
                  to={`/app/documents/${doc.id}`}
                  className="flex items-center justify-between py-2.5 text-xs hover:bg-zinc-50 dark:hover:bg-zinc-800/40"
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <FileText className="h-4 w-4 shrink-0 text-zinc-400" />
                    <span className="truncate font-medium">{doc.title}</span>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <StatusBadge status={doc.status} />
                    <span className="text-zinc-400">{formatRelativeDate(doc.updated_at)}</span>
                  </div>
                </Link>
              ))}
            </div>
          )}
        </Card>

        <Card className="p-4">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-semibold">Recent Conversations</h2>
            <Link to="/app/history" className="text-xs text-teal-600 hover:underline">
              View history
            </Link>
          </div>
          {recentConvs.length === 0 ? (
            <p className="py-6 text-center text-xs text-zinc-500">
              Start an AI conversation to query or compare documents with verified citations.
            </p>
          ) : (
            <div className="divide-y divide-zinc-100 dark:divide-zinc-800">
              {recentConvs.slice(0, 5).map((c) => (
                <Link
                  key={c.id}
                  to={`/app/assistant/${c.id}`}
                  className="flex items-center justify-between py-2.5 text-xs hover:bg-zinc-50 dark:hover:bg-zinc-800/40"
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <MessageSquare className="h-4 w-4 shrink-0 text-zinc-400" />
                    <span className="truncate font-medium">{c.title}</span>
                  </div>
                  <span className="shrink-0 text-zinc-400">{formatRelativeDate(c.updated_at)}</span>
                </Link>
              ))}
            </div>
          )}
        </Card>
      </div>

      <Card className="flex flex-wrap items-center justify-between gap-4 p-4">
        <div className="flex items-center gap-3">
          <Search className="h-5 w-5 text-teal-600" />
          <div>
            <div className="text-sm font-medium">Hybrid Search & Retrieval Diagnostics</div>
            <div className="text-xs text-zinc-500">
              Run semantic, keyword, or fused hybrid searches across authorized knowledge bases.
            </div>
          </div>
        </div>
        <div className="flex gap-2">
          <Link to="/app/knowledge-bases">
            <Button variant="secondary" size="sm">
              <BookOpen className="h-3.5 w-3.5" />
              Manage Knowledge Bases
            </Button>
          </Link>
          <Link to="/app/search">
            <Button size="sm">Open Search</Button>
          </Link>
        </div>
      </Card>
    </div>
  );
};
