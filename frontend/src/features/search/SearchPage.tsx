import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { ExternalLink, Search as SearchIcon } from "lucide-react";
import { Badge, Button, Card, Input } from "@/components/ui/Primitives";
import { apiFetch } from "@/services/apiClient";
import { useAppStore } from "@/stores/authStore";
import type { KnowledgeBaseItem, SearchResponse } from "@/types/api";

function highlightTerms(text: string, query: string): React.ReactNode {
  const terms = query
    .trim()
    .split(/\s+/)
    .filter((t) => t.length >= 3)
    .slice(0, 6);
  if (terms.length === 0) return text;
  const escaped = terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const regex = new RegExp(`(${escaped.join("|")})`, "gi");
  const parts = text.split(regex);
  return parts.map((part, idx) =>
    regex.test(part) ? (
      <mark key={idx} className="rounded bg-teal-100 px-0.5 text-teal-900 dark:bg-teal-900/60 dark:text-teal-200">
        {part}
      </mark>
    ) : (
      part
    )
  );
}

export const SearchPage: React.FC = () => {
  const [params] = useSearchParams();
  const activeOrgId = useAppStore((s) => s.activeOrgId);
  const organizations = useAppStore((s) => s.organizations);
  const role = organizations.find((o) => o.id === activeOrgId)?.role;
  const isAdmin = role === "owner" || role === "admin";

  const [query, setQuery] = useState(params.get("q") ?? "");
  const [mode, setMode] = useState<"hybrid" | "vector" | "keyword">("hybrid");
  const [kbId, setKbId] = useState("");
  const [fileType, setFileType] = useState("");
  const [showDiagnostics, setShowDiagnostics] = useState(false);
  const [results, setResults] = useState<SearchResponse | null>(null);
  const [searching, setSearching] = useState(false);

  const { data: kbs = [] } = useQuery({
    queryKey: ["knowledge-bases", activeOrgId],
    queryFn: () => apiFetch<KnowledgeBaseItem[]>("/knowledge-bases"),
    enabled: Boolean(activeOrgId),
  });

  const runSearch = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (!query.trim()) return;
    setSearching(true);
    try {
      const resp = await apiFetch<SearchResponse>("/search", {
        method: "POST",
        body: JSON.stringify({
          query: query.trim(),
          mode,
          knowledge_base_ids: kbId ? [kbId] : null,
          file_types: fileType ? [fileType] : null,
          include_diagnostics: isAdmin && showDiagnostics,
        }),
      });
      setResults(resp);
    } finally {
      setSearching(false);
    }
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold">Intelligent Search</h1>
        <p className="text-xs text-zinc-500">
          Natural language hybrid search combining pgvector cosine similarity, PostgreSQL FTS, RRF, and reranking.
        </p>
      </div>

      <Card className="p-4">
        <form onSubmit={(e) => void runSearch(e)} className="space-y-3">
          <div className="flex gap-2">
            <Input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search policies, financial figures, contract obligations..."
            />
            <Button type="submit" disabled={searching}>
              <SearchIcon className="h-3.5 w-3.5" />
              {searching ? "Searching..." : "Search"}
            </Button>
          </div>
          <div className="flex flex-wrap items-center gap-3 text-xs">
            <select
              aria-label="Retrieval mode"
              value={mode}
              onChange={(e) => setMode(e.target.value as "hybrid" | "vector" | "keyword")}
              className="h-8 rounded border border-zinc-200 bg-white px-2 dark:border-zinc-800 dark:bg-zinc-950"
            >
              <option value="hybrid">Hybrid (RRF + Rerank)</option>
              <option value="vector">Semantic Vector</option>
              <option value="keyword">Keyword Full-Text</option>
            </select>
            <select
              aria-label="Knowledge base filter"
              value={kbId}
              onChange={(e) => setKbId(e.target.value)}
              className="h-8 rounded border border-zinc-200 bg-white px-2 dark:border-zinc-800 dark:bg-zinc-950"
            >
              <option value="">All Knowledge Bases</option>
              {kbs.map((kb) => (
                <option key={kb.id} value={kb.id}>{kb.name}</option>
              ))}
            </select>
            <select
              aria-label="Document type filter"
              value={fileType}
              onChange={(e) => setFileType(e.target.value)}
              className="h-8 rounded border border-zinc-200 bg-white px-2 dark:border-zinc-800 dark:bg-zinc-950"
            >
              <option value="">All Formats</option>
              {["pdf", "docx", "pptx", "xlsx", "csv", "md", "txt", "html"].map((ext) => (
                <option key={ext} value={ext}>{ext.toUpperCase()}</option>
              ))}
            </select>
            {isAdmin ? (
              <label className="flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={showDiagnostics}
                  onChange={(e) => setShowDiagnostics(e.target.checked)}
                />
                Include Retrieval Diagnostics (Admin)
              </label>
            ) : null}
          </div>
        </form>
      </Card>

      {results ? (
        <div className="space-y-3">
          <div className="text-xs text-zinc-500">
            Found <span className="font-semibold text-zinc-800 dark:text-zinc-200">{results.total_hits}</span>{" "}
            results in {results.retrieval_ms} ms ({results.mode})
          </div>

          {results.hits.map((hit) => (
            <Card key={hit.chunk_id} className="p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="text-sm font-semibold">{hit.document_title}</span>
                  <Badge>{hit.file_extension.toUpperCase()}</Badge>
                  <Badge>v{hit.version_number}</Badge>
                  {hit.page_number ? <Badge tone="teal">Page {hit.page_number}</Badge> : null}
                  {hit.section_ref ? <span className="text-xs text-zinc-500">{hit.section_ref}</span> : null}
                </div>
                <Link
                  to={`/app/documents/${hit.document_id}/view${hit.page_number ? `?page=${hit.page_number}` : ""}`}
                >
                  <Button size="sm" variant="ghost">
                    <ExternalLink className="h-3.5 w-3.5" />
                    Open
                  </Button>
                </Link>
              </div>
              <p className="mt-2 text-xs leading-relaxed text-zinc-700 dark:text-zinc-300">
                {highlightTerms(hit.excerpt, results.query)}
              </p>
              <div className="mt-2 flex gap-3 font-mono text-[11px] text-zinc-400">
                <span>RRF: {hit.rrf_score.toFixed(4)}</span>
                {hit.rerank_score !== null ? <span>Rerank: {hit.rerank_score.toFixed(4)}</span> : null}
                {hit.vector_score !== null ? <span>Cosine: {hit.vector_score.toFixed(3)}</span> : null}
              </div>
            </Card>
          ))}

          {results.diagnostics ? (
            <Card className="p-4">
              <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-zinc-500">
                Administrator Retrieval Diagnostics
              </h2>
              <pre className="max-h-72 overflow-auto rounded bg-zinc-50 p-3 font-mono text-[11px] dark:bg-zinc-950">
                {JSON.stringify(results.diagnostics, null, 2)}
              </pre>
            </Card>
          ) : null}
        </div>
      ) : null}
    </div>
  );
};
