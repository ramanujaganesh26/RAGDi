import React, { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router-dom";
import ReactMarkdown from "react-markdown";
import rehypeSanitize from "rehype-sanitize";
import remarkGfm from "remark-gfm";
import {
  Copy,
  Download,
  MessageSquarePlus,
  RefreshCw,
  Send,
  Square,
  ThumbsDown,
  ThumbsUp,
  Trash2,
} from "lucide-react";
import { Badge, Button, Card, EmptyState, Input, StatusBadge } from "@/components/ui/Primitives";
import { apiDownloadBlob, apiFetch, streamAssistantReply } from "@/services/apiClient";
import { useAppStore } from "@/stores/authStore";
import type {
  CitationItem,
  ConversationItem,
  DocumentItem,
  KnowledgeBaseItem,
  MessageItem,
} from "@/types/api";
import { formatRelativeDate } from "@/utils/cn";

const SUGGESTED_QUESTIONS = [
  "What is our company's annual leave policy?",
  "Compare revenue between the FY2025 and FY2026 financial reports.",
  "According to the uploaded reports, which department has the highest expenditure?",
  "What are the obligations mentioned in the Northstar contract?",
];

export const AssistantPage: React.FC = () => {
  const { conversationId } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const activeOrgId = useAppStore((s) => s.activeOrgId);
  const setInspectorCitation = useAppStore((s) => s.setInspectorCitation);

  const [selectedKbId, setSelectedKbId] = useState<string>("");
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);
  const [selectedModel, setSelectedModel] = useState<string>("");
  const [question, setQuestion] = useState("");
  const [streamingText, setStreamingText] = useState("");
  const [streamingStatus, setStreamingStatus] = useState<string | null>(null);
  const [isStreaming, setIsStreaming] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const { data: conversations = [] } = useQuery({
    queryKey: ["conversations", activeOrgId],
    queryFn: () => apiFetch<ConversationItem[]>("/conversations"),
    enabled: Boolean(activeOrgId),
  });

  const { data: knowledgeBases = [] } = useQuery({
    queryKey: ["knowledge-bases", activeOrgId],
    queryFn: () => apiFetch<KnowledgeBaseItem[]>("/knowledge-bases"),
    enabled: Boolean(activeOrgId),
  });

  const { data: ollamaInfo } = useQuery({
    queryKey: ["ollama-models", activeOrgId],
    queryFn: () =>
      apiFetch<{
        default_model: string;
        healthy: boolean;
        models: Array<{ name: string; parameter_size: string }>;
      }>("/providers/ollama/models"),
    enabled: Boolean(activeOrgId),
  });

  const { data: documents = [] } = useQuery({
    queryKey: ["documents", activeOrgId, selectedKbId],
    queryFn: () =>
      apiFetch<DocumentItem[]>(
        selectedKbId ? `/documents?knowledge_base_id=${selectedKbId}` : "/documents"
      ),
    enabled: Boolean(activeOrgId),
  });

  const activeConvId = conversationId ?? conversations[0]?.id;

  const { data: messages = [] } = useQuery({
    queryKey: ["messages", activeOrgId, activeConvId],
    queryFn: () => apiFetch<MessageItem[]>(`/conversations/${activeConvId}/messages`),
    enabled: Boolean(activeOrgId && activeConvId),
  });

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, streamingText]);

  const createConversation = async () => {
    const created = await apiFetch<ConversationItem>("/conversations", {
      method: "POST",
      body: JSON.stringify({
        knowledge_base_id: selectedKbId || null,
        selected_document_ids: selectedDocIds,
      }),
    });
    await queryClient.invalidateQueries({ queryKey: ["conversations", activeOrgId] });
    navigate(`/app/assistant/${created.id}`);
    return created.id;
  };

  const sendQuestion = async (promptText: string) => {
    const trimmed = promptText.trim();
    if (!trimmed || isStreaming) return;
    setErrorMsg(null);
    setQuestion("");

    let targetConvId = activeConvId;
    if (!targetConvId) {
      targetConvId = await createConversation();
    }

    const controller = new AbortController();
    abortRef.current = controller;
    setIsStreaming(true);
    setStreamingText("");
    setStreamingStatus("Retrieving authorized evidence...");

    try {
      await streamAssistantReply(
        targetConvId,
        {
          question: trimmed,
          knowledge_base_id: selectedKbId || null,
          document_ids: selectedDocIds.length > 0 ? selectedDocIds : null,
          ...(selectedModel ? { provider_name: "ollama", model_name: selectedModel } : {}),
          idempotency_key: crypto.randomUUID(),
        },
        {
          signal: controller.signal,
          onRetrieval: (meta) => {
            setStreamingStatus(
              `Provisional stream (${meta.candidate_count} sources, ${meta.retrieval_ms} ms)`
            );
          },
          onToken: (delta) => {
            setStreamingText((prev) => prev + delta);
          },
          onFinal: async (finalMsg) => {
            setStreamingText("");
            setStreamingStatus(null);
            setIsStreaming(false);
            if (finalMsg.citations.length > 0) {
              setInspectorCitation(finalMsg.citations[0] ?? null);
            }
            await queryClient.invalidateQueries({ queryKey: ["messages", activeOrgId, targetConvId] });
            await queryClient.invalidateQueries({ queryKey: ["conversations", activeOrgId] });
          },
          onError: (msg) => {
            setErrorMsg(msg);
            setIsStreaming(false);
            setStreamingStatus(null);
          },
        }
      );
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        setErrorMsg((err as Error).message);
      }
      setIsStreaming(false);
      setStreamingStatus(null);
    }
  };

  const stopGeneration = async () => {
    abortRef.current?.abort();
    if (activeConvId) {
      await apiFetch(`/conversations/${activeConvId}/cancel`, { method: "POST" }).catch(() => {});
    }
    setIsStreaming(false);
    setStreamingStatus(null);
  };

  const handleFeedback = useMutation({
    mutationFn: ({ messageId, rating }: { messageId: string; rating: "helpful" | "unhelpful" }) =>
      apiFetch("/feedback", {
        method: "POST",
        body: JSON.stringify({ message_id: messageId, rating }),
      }),
  });

  const exportConversation = async (format: "markdown" | "json") => {
    if (!activeConvId) return;
    const blob = await apiDownloadBlob(`/conversations/${activeConvId}/export?format=${format}`);
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `ragdi-conversation.${format === "markdown" ? "md" : "json"}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const lastUserQuestion = [...messages].reverse().find((m) => m.role === "user")?.content;

  return (
    <div className="flex h-[calc(100vh-5.5rem)] gap-4">
      {/* Conversation Sidebar */}
      <div className="hidden w-56 shrink-0 flex-col rounded-lg border border-zinc-200 bg-zinc-50/50 p-2 xl:flex dark:border-zinc-800 dark:bg-zinc-900/40">
        <Button size="sm" className="mb-2 w-full" onClick={() => void createConversation()}>
          <MessageSquarePlus className="h-3.5 w-3.5" />
          New Conversation
        </Button>
        <div className="ragdi-scroll flex-1 space-y-1 overflow-y-auto">
          {conversations.map((c) => (
            <button
              key={c.id}
              type="button"
              onClick={() => navigate(`/app/assistant/${c.id}`)}
              className={`w-full truncate rounded-md px-2.5 py-1.5 text-left text-xs ${
                c.id === activeConvId
                  ? "bg-teal-50 font-medium text-teal-700 dark:bg-teal-950/60 dark:text-teal-300"
                  : "text-zinc-600 hover:bg-zinc-100 dark:text-zinc-400 dark:hover:bg-zinc-800"
              }`}
            >
              {c.title}
            </button>
          ))}
        </div>
      </div>

      {/* Main Conversation Column */}
      <div className="flex min-w-0 flex-1 flex-col rounded-lg border border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900/40">
        {/* Scope Toolbar */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-200 px-4 py-2.5 dark:border-zinc-800">
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Scope knowledge base"
              value={selectedKbId}
              onChange={(e) => {
                setSelectedKbId(e.target.value);
                setSelectedDocIds([]);
              }}
              className="h-8 rounded border border-zinc-200 bg-white px-2 text-xs dark:border-zinc-800 dark:bg-zinc-950"
            >
              <option value="">All Authorized Knowledge Bases</option>
              {knowledgeBases.map((kb) => (
                <option key={kb.id} value={kb.id}>{kb.name}</option>
              ))}
            </select>

            <select
              aria-label="Optional document scope"
              value={selectedDocIds[0] ?? ""}
              onChange={(e) => setSelectedDocIds(e.target.value ? [e.target.value] : [])}
              className="h-8 max-w-xs rounded border border-zinc-200 bg-white px-2 text-xs dark:border-zinc-800 dark:bg-zinc-950"
            >
              <option value="">All Documents ({documents.length})</option>
              {documents.map((doc) => (
                <option key={doc.id} value={doc.id}>{doc.title}</option>
              ))}
            </select>

            {ollamaInfo && ollamaInfo.models.length > 0 ? (
              <select
                aria-label="Local Ollama model"
                value={selectedModel || ollamaInfo.default_model}
                onChange={(e) => setSelectedModel(e.target.value)}
                className="h-8 rounded border border-zinc-200 bg-white px-2 text-xs font-mono dark:border-zinc-800 dark:bg-zinc-950"
              >
                {ollamaInfo.models.map((m) => (
                  <option key={m.name} value={m.name}>
                    Ollama: {m.name}
                  </option>
                ))}
              </select>
            ) : null}
          </div>

          <div className="flex items-center gap-1.5">
            {activeConvId ? (
              <>
                <Button size="sm" variant="ghost" onClick={() => void exportConversation("markdown")}>
                  <Download className="h-3.5 w-3.5" />
                  Export MD
                </Button>
                <Button size="sm" variant="ghost" onClick={() => void createConversation()}>
                  <MessageSquarePlus className="h-3.5 w-3.5" />
                  New
                </Button>
              </>
            ) : null}
          </div>
        </div>

        {/* Message List */}
        <div className="ragdi-scroll flex-1 space-y-4 overflow-y-auto p-4">
          {messages.length === 0 && !isStreaming ? (
            <div className="mx-auto max-w-xl py-10">
              <EmptyState
                icon={<MessageSquarePlus className="h-6 w-6" />}
                title="Ask a grounded question"
                description="RAGDi retrieves authorized passages, validates inline citations against retrieved chunks, and abstains if evidence is missing."
              />
              <div className="mt-4 grid gap-2 sm:grid-cols-2">
                {SUGGESTED_QUESTIONS.map((sq) => (
                  <button
                    key={sq}
                    type="button"
                    onClick={() => void sendQuestion(sq)}
                    className="rounded-md border border-zinc-200 p-2.5 text-left text-xs text-zinc-700 hover:border-teal-500 hover:bg-zinc-50 dark:border-zinc-800 dark:text-zinc-300 dark:hover:bg-zinc-800/50"
                  >
                    {sq}
                  </button>
                ))}
              </div>
            </div>
          ) : null}

          {messages.map((msg) => (
            <div
              key={msg.id}
              className={`flex flex-col ${msg.role === "user" ? "items-end" : "items-start"}`}
            >
              <div
                className={`max-w-3xl rounded-lg px-4 py-3 text-sm ${
                  msg.role === "user"
                    ? "bg-teal-600 text-white"
                    : "border border-zinc-200 bg-zinc-50/80 text-zinc-900 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-100"
                }`}
              >
                {msg.role === "user" ? (
                  <p className="whitespace-pre-wrap">{msg.content}</p>
                ) : (
                  <div className="prose prose-sm max-w-none dark:prose-invert">
                    <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeSanitize]}>
                      {msg.content}
                    </ReactMarkdown>
                  </div>
                )}

                {msg.role === "assistant" ? (
                  <div className="mt-3 space-y-2 border-t border-zinc-200 pt-2.5 dark:border-zinc-800">
                    {msg.citations.length > 0 ? (
                      <div className="flex flex-wrap gap-1.5">
                        {msg.citations.map((cit: CitationItem) => (
                          <button
                            key={cit.id}
                            type="button"
                            onClick={() => setInspectorCitation(cit)}
                            className="inline-flex items-center gap-1 rounded border border-teal-200 bg-teal-50 px-2 py-0.5 text-[11px] font-medium text-teal-800 hover:bg-teal-100 dark:border-teal-800 dark:bg-teal-950/60 dark:text-teal-300"
                          >
                            <span>[{cit.citation_index}]</span>
                            <span className="max-w-[160px] truncate">
                              {cit.document_title ?? "Source"}
                            </span>
                            {cit.page_number ? <span>p.{cit.page_number}</span> : null}
                          </button>
                        ))}
                      </div>
                    ) : null}

                    <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-zinc-500">
                      <div className="flex items-center gap-2">
                        {msg.evidence_status ? <StatusBadge status={msg.evidence_status} /> : null}
                        {msg.model_identifier ? (
                          <span className="font-mono">{msg.model_identifier}</span>
                        ) : null}
                        {msg.latency_ms ? <span>{msg.latency_ms} ms</span> : null}
                      </div>
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          aria-label="Copy answer"
                          onClick={() => void navigator.clipboard.writeText(msg.content)}
                          className="rounded p-1 hover:bg-zinc-200 dark:hover:bg-zinc-800"
                        >
                          <Copy className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          aria-label="Mark helpful"
                          onClick={() =>
                            handleFeedback.mutate({ messageId: msg.id, rating: "helpful" })
                          }
                          className="rounded p-1 hover:bg-zinc-200 dark:hover:bg-zinc-800"
                        >
                          <ThumbsUp className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          aria-label="Mark unhelpful"
                          onClick={() =>
                            handleFeedback.mutate({ messageId: msg.id, rating: "unhelpful" })
                          }
                          className="rounded p-1 hover:bg-zinc-200 dark:hover:bg-zinc-800"
                        >
                          <ThumbsDown className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  </div>
                ) : null}
              </div>
            </div>
          ))}

          {isStreaming ? (
            <div className="flex flex-col items-start">
              <div className="max-w-3xl rounded-lg border border-teal-200 bg-teal-50/40 px-4 py-3 text-sm dark:border-teal-900 dark:bg-teal-950/20">
                <div className="mb-1.5 flex items-center gap-2 text-[11px] text-teal-700 dark:text-teal-300">
                  <Badge tone="teal">Provisional Stream</Badge>
                  <span>{streamingStatus}</span>
                </div>
                <p className="whitespace-pre-wrap">{streamingText || "Generating grounded response..."}</p>
              </div>
            </div>
          ) : null}

          {errorMsg ? (
            <div className="rounded border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700 dark:border-red-900 dark:bg-red-950/40 dark:text-red-300">
              {errorMsg}
            </div>
          ) : null}
          <div ref={bottomRef} />
        </div>

        {/* Message Composer */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void sendQuestion(question);
          }}
          className="border-t border-zinc-200 p-3 dark:border-zinc-800"
        >
          <div className="flex gap-2">
            <Input
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Ask about policies, compare reports, or verify contract clauses..."
              disabled={isStreaming}
            />
            {isStreaming ? (
              <Button type="button" variant="danger" onClick={() => void stopGeneration()}>
                <Square className="h-3.5 w-3.5" />
                Stop
              </Button>
            ) : (
              <>
                {lastUserQuestion ? (
                  <Button
                    type="button"
                    variant="secondary"
                    title="Regenerate last answer"
                    onClick={() => void sendQuestion(lastUserQuestion)}
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                  </Button>
                ) : null}
                <Button type="submit" disabled={!question.trim()}>
                  <Send className="h-3.5 w-3.5" />
                  Ask
                </Button>
              </>
            )}
          </div>
        </form>
      </div>
    </div>
  );
};

export const HistoryPage: React.FC = () => {
  const activeOrgId = useAppStore((s) => s.activeOrgId);
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [newTitle, setNewTitle] = useState("");

  const { data: conversations = [] } = useQuery({
    queryKey: ["conversations", activeOrgId, search],
    queryFn: () =>
      apiFetch<ConversationItem[]>(
        search.trim() ? `/conversations?q=${encodeURIComponent(search.trim())}` : "/conversations"
      ),
    enabled: Boolean(activeOrgId),
  });

  const renameMut = useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) =>
      apiFetch(`/conversations/${id}`, { method: "PATCH", body: JSON.stringify({ title }) }),
    onSuccess: async () => {
      setEditingId(null);
      await queryClient.invalidateQueries({ queryKey: ["conversations", activeOrgId] });
    },
  });

  const deleteMut = useMutation({
    mutationFn: (id: string) => apiFetch(`/conversations/${id}`, { method: "DELETE" }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["conversations", activeOrgId] });
    },
  });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-xl font-semibold">Conversation History</h1>
        <div className="w-64">
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter conversations..."
          />
        </div>
      </div>

      <Card className="divide-y divide-zinc-200 dark:divide-zinc-800">
        {conversations.length === 0 ? (
          <p className="p-6 text-center text-xs text-zinc-500">No conversations found.</p>
        ) : (
          conversations.map((c) => (
            <div key={c.id} className="flex items-center justify-between gap-3 px-4 py-3 text-sm">
              {editingId === c.id ? (
                <div className="flex flex-1 gap-2">
                  <Input value={newTitle} onChange={(e) => setNewTitle(e.target.value)} />
                  <Button
                    size="sm"
                    onClick={() => renameMut.mutate({ id: c.id, title: newTitle })}
                  >
                    Save
                  </Button>
                </div>
              ) : (
                <Link
                  to={`/app/assistant/${c.id}`}
                  className="min-w-0 flex-1 truncate font-medium hover:text-teal-600"
                >
                  {c.title}
                </Link>
              )}
              <div className="flex items-center gap-2 text-xs text-zinc-500">
                <span>{formatRelativeDate(c.updated_at)}</span>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => {
                    setEditingId(c.id);
                    setNewTitle(c.title);
                  }}
                >
                  Rename
                </Button>
                <Button size="sm" variant="ghost" onClick={() => deleteMut.mutate(c.id)}>
                  <Trash2 className="h-3.5 w-3.5 text-red-500" />
                </Button>
              </div>
            </div>
          ))
        )}
      </Card>
    </div>
  );
};
