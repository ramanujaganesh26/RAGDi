import React from "react";
import { useNavigate } from "react-router-dom";
import { ExternalLink, FileText, X } from "lucide-react";
import { Badge, Button, StatusBadge } from "@/components/ui/Primitives";
import { useAppStore } from "@/stores/authStore";

export const SourceInspector: React.FC = () => {
  const citation = useAppStore((s) => s.inspectorCitation);
  const setCitation = useAppStore((s) => s.setInspectorCitation);
  const navigate = useNavigate();

  if (!citation) {
    return (
      <div className="flex h-full flex-col items-center justify-center p-6 text-center text-xs text-zinc-500">
        <FileText className="mb-2 h-6 w-6 text-zinc-400" />
        <p className="font-medium text-zinc-700 dark:text-zinc-300">Source Inspector</p>
        <p className="mt-1">
          Click any inline citation badge like <span className="font-mono">[1]</span> to verify
          its supporting excerpt and open the source document.
        </p>
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between border-b border-zinc-200 px-4 py-3 dark:border-zinc-800">
        <div className="flex items-center gap-2">
          <Badge tone="teal">Source [{citation.citation_index}]</Badge>
          <StatusBadge status={citation.is_validated ? "grounded" : "partial"} />
        </div>
        <button
          type="button"
          aria-label="Close source inspector"
          onClick={() => setCitation(null)}
          className="rounded p-1 text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="ragdi-scroll flex-1 space-y-4 overflow-y-auto p-4">
        <div>
          <h3 className="text-sm font-semibold text-zinc-900 dark:text-zinc-100">
            {citation.document_title ?? "Source Document"}
          </h3>
          <div className="mt-1.5 flex flex-wrap gap-1.5 text-xs text-zinc-500">
            {citation.file_extension ? (
              <Badge>{citation.file_extension.toUpperCase()}</Badge>
            ) : null}
            {citation.version_number ? <Badge>v{citation.version_number}</Badge> : null}
            {citation.page_number ? <Badge>Page {citation.page_number}</Badge> : null}
          </div>
          {citation.section_ref ? (
            <p className="mt-2 text-xs text-zinc-500">
              Section: <span className="font-medium text-zinc-700 dark:text-zinc-300">{citation.section_ref}</span>
            </p>
          ) : null}
        </div>

        <div className="rounded-md border border-zinc-200 bg-zinc-50 p-3 dark:border-zinc-800 dark:bg-zinc-950">
          <div className="mb-1.5 text-[11px] font-medium uppercase tracking-wide text-zinc-500">
            Supporting Excerpt
          </div>
          <p className="whitespace-pre-wrap text-xs leading-relaxed text-zinc-800 dark:text-zinc-200">
            {citation.excerpt}
          </p>
        </div>

        <div className="text-[11px] text-zinc-500">
          <div>Chunk ID: <span className="font-mono">{citation.chunk_id.slice(0, 8)}</span></div>
          {citation.rerank_score !== null ? (
            <div>Rerank score: <span className="font-mono">{citation.rerank_score.toFixed(3)}</span></div>
          ) : null}
        </div>
      </div>

      <div className="border-t border-zinc-200 p-3 dark:border-zinc-800">
        <Button
          className="w-full"
          size="sm"
          onClick={() => {
            const pageParam = citation.page_number ? `?page=${citation.page_number}` : "";
            navigate(`/app/documents/${citation.document_id}/view${pageParam}`);
          }}
        >
          <ExternalLink className="h-3.5 w-3.5" />
          Open Original Document
        </Button>
      </div>
    </div>
  );
};
