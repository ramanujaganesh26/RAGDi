import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Download, FlaskConical, Play } from "lucide-react";
import { Badge, Button, Card, StatusBadge } from "@/components/ui/Primitives";
import { apiDownloadBlob, apiFetch } from "@/services/apiClient";
import { useAppStore } from "@/stores/authStore";
import type { AnalyticsSummary, EvalDatasetItem, EvalRunItem, KnowledgeBaseItem } from "@/types/api";

export const AnalyticsPage: React.FC = () => {
  const activeOrgId = useAppStore((s) => s.activeOrgId);
  const [days, setDays] = useState(30);
  const [kbId, setKbId] = useState("");

  const { data: kbs = [] } = useQuery({
    queryKey: ["knowledge-bases", activeOrgId],
    queryFn: () => apiFetch<KnowledgeBaseItem[]>("/knowledge-bases"),
    enabled: Boolean(activeOrgId),
  });

  const { data: summary } = useQuery({
    queryKey: ["analytics", activeOrgId, days, kbId],
    queryFn: () => {
      const p = new URLSearchParams({ days: String(days) });
      if (kbId) p.set("knowledge_base_id", kbId);
      return apiFetch<AnalyticsSummary>(`/analytics/summary?${p.toString()}`);
    },
    enabled: Boolean(activeOrgId),
  });

  const exportData = async (fmt: "csv" | "json") => {
    const blob = await apiDownloadBlob(`/analytics/export?format=${fmt}&days=${days}`);
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `ragdi-analytics.${fmt}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (!summary) return <div className="p-6 text-xs text-zinc-500">Loading analytics...</div>;

  const kpis = [
    { label: "Total Documents", value: summary.total_documents },
    { label: "Indexed Documents", value: summary.indexed_documents },
    { label: "Total Questions", value: summary.total_questions },
    { label: "Active Users", value: summary.active_users },
    { label: "Ingestion Success", value: `${summary.ingestion_success_rate}%` },
    { label: "Avg Retrieval Latency", value: `${summary.avg_retrieval_latency_ms} ms` },
    { label: "Avg Response Duration", value: `${summary.avg_response_duration_ms} ms` },
    { label: "Abstention Rate", value: `${summary.unanswerable_rate_percent}%` },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">AI & Knowledge Analytics</h1>
          <p className="text-xs text-zinc-500">
            Live database-backed usage, ingestion, latency, token consumption, and validation metrics.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Date range"
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            className="h-8 rounded border border-zinc-200 bg-white px-2 text-xs dark:border-zinc-800 dark:bg-zinc-950"
          >
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
            <option value={90}>Last 90 days</option>
          </select>
          <select
            aria-label="Filter analytics by knowledge base"
            value={kbId}
            onChange={(e) => setKbId(e.target.value)}
            className="h-8 rounded border border-zinc-200 bg-white px-2 text-xs dark:border-zinc-800 dark:bg-zinc-950"
          >
            <option value="">All Knowledge Bases</option>
            {kbs.map((kb) => (
              <option key={kb.id} value={kb.id}>{kb.name}</option>
            ))}
          </select>
          <Button size="sm" variant="secondary" onClick={() => void exportData("csv")}>
            <Download className="h-3.5 w-3.5" />
            Export CSV
          </Button>
          <Button size="sm" variant="secondary" onClick={() => void exportData("json")}>
            JSON
          </Button>
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {kpis.map((k) => (
          <Card key={k.label} className="p-4">
            <div className="text-xs text-zinc-500">{k.label}</div>
            <div className="mt-1 text-xl font-semibold">{k.value}</div>
          </Card>
        ))}
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="p-4">
          <h2 className="mb-3 text-sm font-semibold">Daily Questions & Token Volume</h2>
          {summary.daily_usage.length === 0 ? (
            <p className="py-12 text-center text-xs text-zinc-500">
              No query activity recorded in this period yet.
            </p>
          ) : (
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={summary.daily_usage}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e4e4e7" />
                  <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="questions" fill="#0d9488" radius={[3, 3, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>

        <Card className="p-4 space-y-4">
          <h2 className="text-sm font-semibold">Quality, Feedback & Cost Breakdown</h2>
          <div className="grid grid-cols-2 gap-3 text-xs">
            <div className="rounded border border-zinc-200 p-3 dark:border-zinc-800">
              <div className="text-zinc-500">Prompt / Completion Tokens</div>
              <div className="mt-1 font-mono text-sm font-semibold">
                {summary.prompt_tokens} / {summary.completion_tokens}
              </div>
            </div>
            <div className="rounded border border-zinc-200 p-3 dark:border-zinc-800">
              <div className="text-zinc-500">Citation Validation Failures</div>
              <div className="mt-1 font-mono text-sm font-semibold">
                {summary.citation_validation_failures}
              </div>
            </div>
            <div className="rounded border border-zinc-200 p-3 dark:border-zinc-800">
              <div className="text-zinc-500">Helpful / Unhelpful Feedback</div>
              <div className="mt-1 font-mono text-sm font-semibold">
                {summary.feedback.helpful} / {summary.feedback.unhelpful}
              </div>
            </div>
            <div className="rounded border border-zinc-200 p-3 dark:border-zinc-800">
              <div className="text-zinc-500">Failed Ingestion Jobs</div>
              <div className="mt-1 font-mono text-sm font-semibold">
                {summary.failed_ingestion_jobs}
              </div>
            </div>
          </div>

          <div>
            <h3 className="mb-2 text-xs font-semibold text-zinc-500">Usage by Model</h3>
            {summary.by_model.length === 0 ? (
              <p className="text-xs text-zinc-500">No model usage recorded yet.</p>
            ) : (
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-zinc-200 text-zinc-500 dark:border-zinc-800">
                    <th className="py-1.5">Provider</th>
                    <th className="py-1.5">Model</th>
                    <th className="py-1.5">Queries</th>
                    <th className="py-1.5">Avg Latency</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.by_model.map((m) => (
                    <tr key={`${m.provider}-${m.model}`} className="border-b border-zinc-100 dark:border-zinc-800">
                      <td className="py-1.5">{m.provider}</td>
                      <td className="py-1.5 font-mono">{m.model}</td>
                      <td className="py-1.5">{m.questions}</td>
                      <td className="py-1.5">{m.avg_latency_ms} ms</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
};

export const EvaluationDashboardPage: React.FC = () => {
  const activeOrgId = useAppStore((s) => s.activeOrgId);
  const queryClient = useQueryClient();
  const [selectedDatasetId, setSelectedDatasetId] = useState("");
  const [configPreset, setConfigPreset] = useState("hybrid_rerank");

  const { data: datasets = [] } = useQuery({
    queryKey: ["eval-datasets", activeOrgId],
    queryFn: () => apiFetch<EvalDatasetItem[]>("/evaluations/datasets"),
    enabled: Boolean(activeOrgId),
  });

  const { data: runs = [] } = useQuery({
    queryKey: ["eval-runs", activeOrgId],
    queryFn: () => apiFetch<EvalRunItem[]>("/evaluations/runs"),
    enabled: Boolean(activeOrgId),
  });

  const runEval = useMutation({
    mutationFn: () => {
      const dsId = selectedDatasetId || datasets[0]?.id;
      const modeMap: Record<
        string,
        { retrieval_mode: "vector" | "keyword" | "hybrid"; use_reranker: boolean; enable_adaptive: boolean }
      > = {
        vector_only: { retrieval_mode: "vector", use_reranker: false, enable_adaptive: false },
        keyword_only: { retrieval_mode: "keyword", use_reranker: false, enable_adaptive: false },
        hybrid_no_rerank: { retrieval_mode: "hybrid", use_reranker: false, enable_adaptive: false },
        hybrid_rerank: { retrieval_mode: "hybrid", use_reranker: true, enable_adaptive: true },
      };
      const cfg = modeMap[configPreset] ?? modeMap.hybrid_rerank;
      return apiFetch("/evaluations/run", {
        method: "POST",
        body: JSON.stringify({
          dataset_id: dsId,
          configuration_name: configPreset,
          ...cfg,
        }),
      });
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["eval-runs", activeOrgId] });
    },
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">AI Evaluation Benchmarks</h1>
          <p className="text-xs text-zinc-500">
            Reproducible retrieval, grounding, citation correctness, and abstention measurements.
          </p>
        </div>
        {datasets.length > 0 ? (
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={selectedDatasetId || datasets[0]?.id || ""}
              onChange={(e) => setSelectedDatasetId(e.target.value)}
              className="h-8 rounded border border-zinc-200 bg-white px-2 text-xs dark:border-zinc-800 dark:bg-zinc-950"
            >
              {datasets.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name} ({d.split}, {d.question_count} Qs)
                </option>
              ))}
            </select>
            <select
              value={configPreset}
              onChange={(e) => setConfigPreset(e.target.value)}
              className="h-8 rounded border border-zinc-200 bg-white px-2 text-xs dark:border-zinc-800 dark:bg-zinc-950"
            >
              <option value="vector_only">Vector Only</option>
              <option value="keyword_only">Keyword Only</option>
              <option value="hybrid_no_rerank">Hybrid (RRF)</option>
              <option value="hybrid_rerank">Hybrid + Reranker + Adaptive</option>
            </select>
            <Button size="sm" disabled={runEval.isPending} onClick={() => runEval.mutate()}>
              <Play className="h-3.5 w-3.5" />
              {runEval.isPending ? "Running..." : "Run Evaluation"}
            </Button>
          </div>
        ) : null}
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        {datasets.map((d) => (
          <Card key={d.id} className="p-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <FlaskConical className="h-4 w-4 text-teal-600" />
                <span className="text-sm font-semibold">{d.name}</span>
              </div>
              <Badge>{d.split}</Badge>
            </div>
            <p className="mt-1 text-xs text-zinc-500">{d.description}</p>
            <div className="mt-2 flex gap-3 text-[11px] text-zinc-500">
              <span>{d.question_count} questions</span>
              <span>Provenance: {d.provenance}</span>
            </div>
          </Card>
        ))}
      </div>

      <Card className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-zinc-200 bg-zinc-50 text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900/60">
            <tr>
              <th className="px-4 py-2.5">Configuration</th>
              <th className="px-4 py-2.5">Status</th>
              <th className="px-4 py-2.5">Recall@10</th>
              <th className="px-4 py-2.5">MRR</th>
              <th className="px-4 py-2.5">Faithfulness</th>
              <th className="px-4 py-2.5">Citation Correct</th>
              <th className="px-4 py-2.5">Abstention</th>
              <th className="px-4 py-2.5">Avg Latency</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800">
            {runs.length === 0 ? (
              <tr>
                <td colSpan={8} className="px-4 py-6 text-center text-zinc-500">
                  No evaluation runs recorded yet.
                </td>
              </tr>
            ) : (
              runs.map((r) => (
                <tr key={r.id}>
                  <td className="px-4 py-2.5 font-mono font-medium">{r.configuration_name}</td>
                  <td className="px-4 py-2.5"><StatusBadge status={r.status} /></td>
                  <td className="px-4 py-2.5">{String(r.metrics.recall_at_10 ?? "-")}%</td>
                  <td className="px-4 py-2.5">{String(r.metrics.mrr ?? "-")}</td>
                  <td className="px-4 py-2.5">{String(r.metrics.faithfulness_percent ?? "-")}%</td>
                  <td className="px-4 py-2.5">{String(r.metrics.citation_correctness_percent ?? "-")}%</td>
                  <td className="px-4 py-2.5">{String(r.metrics.abstention_accuracy_percent ?? "-")}%</td>
                  <td className="px-4 py-2.5">{String(r.metrics.avg_total_ms ?? "-")} ms</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </Card>
    </div>
  );
};
