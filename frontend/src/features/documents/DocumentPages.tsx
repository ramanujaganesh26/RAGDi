import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  Download,
  Eye,
  FileText,
  RefreshCw,
  Trash2,
  Upload,
} from "lucide-react";
import { PdfViewer } from "@/components/shared/PdfViewer";
import { Badge, Button, Card, EmptyState, Input, StatusBadge } from "@/components/ui/Primitives";
import { apiDownloadBlob, apiFetch, ApiError } from "@/services/apiClient";
import { useAppStore } from "@/stores/authStore";
import type {
  CollectionItem,
  DocumentChunkItem,
  DocumentItem,
  DocumentVersionItem,
  KnowledgeBaseItem,
} from "@/types/api";
import { formatBytes, formatRelativeDate } from "@/utils/cn";

export const DocumentLibraryPage: React.FC = () => {
  const activeOrgId = useAppStore((s) => s.activeOrgId);
  const [search, setSearch] = useState("");
  const [kbFilter, setKbFilter] = useState("");
  const [extFilter, setExtFilter] = useState("");

  const { data: kbs = [] } = useQuery({
    queryKey: ["knowledge-bases", activeOrgId],
    queryFn: () => apiFetch<KnowledgeBaseItem[]>("/knowledge-bases"),
    enabled: Boolean(activeOrgId),
  });

  const { data: docs = [], isLoading } = useQuery({
    queryKey: ["documents", activeOrgId, search, kbFilter, extFilter],
    queryFn: () => {
      const params = new URLSearchParams();
      if (kbFilter) params.set("knowledge_base_id", kbFilter);
      if (extFilter) params.set("file_extension", extFilter);
      if (search.trim()) params.set("q", search.trim());
      return apiFetch<DocumentItem[]>(`/documents?${params.toString()}`);
    },
    enabled: Boolean(activeOrgId),
  });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">Document Library</h1>
          <p className="text-xs text-zinc-500">
            Manage multi-format enterprise documents, versions, and indexing status.
          </p>
        </div>
        <Link to="/app/documents/upload">
          <Button size="sm">
            <Upload className="h-3.5 w-3.5" />
            Upload Documents
          </Button>
        </Link>
      </div>

      <div className="flex flex-wrap gap-2">
        <div className="w-64">
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter by title..."
          />
        </div>
        <select
          aria-label="Filter by knowledge base"
          value={kbFilter}
          onChange={(e) => setKbFilter(e.target.value)}
          className="h-9 rounded-md border border-zinc-200 bg-white px-2.5 text-xs dark:border-zinc-800 dark:bg-zinc-950"
        >
          <option value="">All Knowledge Bases</option>
          {kbs.map((kb) => (
            <option key={kb.id} value={kb.id}>{kb.name}</option>
          ))}
        </select>
        <select
          aria-label="Filter by format"
          value={extFilter}
          onChange={(e) => setExtFilter(e.target.value)}
          className="h-9 rounded-md border border-zinc-200 bg-white px-2.5 text-xs dark:border-zinc-800 dark:bg-zinc-950"
        >
          <option value="">All Formats</option>
          {["pdf", "docx", "pptx", "xlsx", "csv", "md", "txt", "html", "png", "jpeg"].map((ext) => (
            <option key={ext} value={ext}>{ext.toUpperCase()}</option>
          ))}
        </select>
      </div>

      {isLoading ? (
        <Card className="p-6 text-xs text-zinc-500">Loading documents...</Card>
      ) : docs.length === 0 ? (
        <EmptyState
          icon={<FileText className="h-6 w-6" />}
          title="No documents found"
          description="Upload PDF, DOCX, PPTX, XLSX, CSV, Markdown, HTML, or image files into a knowledge base."
          action={
            <Link to="/app/documents/upload">
              <Button size="sm">Upload First Document</Button>
            </Link>
          }
        />
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-zinc-200 bg-zinc-50 text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900/60">
              <tr>
                <th className="px-4 py-2.5 font-medium">Title</th>
                <th className="px-4 py-2.5 font-medium">Format</th>
                <th className="px-4 py-2.5 font-medium">Version</th>
                <th className="px-4 py-2.5 font-medium">Size</th>
                <th className="px-4 py-2.5 font-medium">Status</th>
                <th className="px-4 py-2.5 font-medium">Updated</th>
                <th className="px-4 py-2.5 text-right font-medium">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800">
              {docs.map((doc) => (
                <tr key={doc.id} className="hover:bg-zinc-50/70 dark:hover:bg-zinc-900/30">
                  <td className="px-4 py-2.5 font-medium">
                    <Link to={`/app/documents/${doc.id}`} className="hover:text-teal-600">
                      {doc.title}
                    </Link>
                  </td>
                  <td className="px-4 py-2.5">
                    <Badge>{doc.file_extension.toUpperCase()}</Badge>
                  </td>
                  <td className="px-4 py-2.5 font-mono">v{doc.current_version_number}</td>
                  <td className="px-4 py-2.5">{formatBytes(doc.file_size_bytes)}</td>
                  <td className="px-4 py-2.5"><StatusBadge status={doc.status} /></td>
                  <td className="px-4 py-2.5 text-zinc-500">{formatRelativeDate(doc.updated_at)}</td>
                  <td className="px-4 py-2.5 text-right">
                    <Link to={`/app/documents/${doc.id}/view`}>
                      <Button size="sm" variant="ghost">
                        <Eye className="h-3.5 w-3.5" />
                      </Button>
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  );
};

export const DocumentUploadPage: React.FC = () => {
  const activeOrgId = useAppStore((s) => s.activeOrgId);
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [kbId, setKbId] = useState("");
  const [collectionId, setCollectionId] = useState("");
  const [tags, setTags] = useState("");
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dragActive, setDragActive] = useState(false);

  const { data: kbs = [] } = useQuery({
    queryKey: ["knowledge-bases", activeOrgId],
    queryFn: () => apiFetch<KnowledgeBaseItem[]>("/knowledge-bases"),
    enabled: Boolean(activeOrgId),
  });

  useEffect(() => {
    if (!kbId && kbs.length > 0 && kbs[0]) {
      setKbId(kbs[0].id);
    }
  }, [kbs, kbId]);

  const { data: collections = [] } = useQuery({
    queryKey: ["collections", activeOrgId, kbId],
    queryFn: () => apiFetch<CollectionItem[]>(`/collections?knowledge_base_id=${kbId}`),
    enabled: Boolean(activeOrgId && kbId),
  });

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!kbId || selectedFiles.length === 0) return;
    setUploading(true);
    setError(null);
    try {
      const form = new FormData();
      form.append("knowledge_base_id", kbId);
      if (collectionId) form.append("collection_id", collectionId);
      if (tags.trim()) form.append("tags", tags.trim());
      for (const f of selectedFiles) {
        form.append("files", f);
      }
      await apiFetch<DocumentItem[]>("/documents/upload", {
        method: "POST",
        body: form,
      });
      await queryClient.invalidateQueries({ queryKey: ["documents", activeOrgId] });
      navigate("/app/ingestion");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="mx-auto max-w-2xl space-y-5">
      <div>
        <h1 className="text-xl font-semibold">Upload Documents</h1>
        <p className="text-xs text-zinc-500">
          Supported formats: PDF, DOCX, PPTX, XLSX, CSV, Markdown, TXT, HTML, PNG, JPEG (max 50 MB).
        </p>
      </div>

      {error ? (
        <div className="rounded border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700 dark:border-red-900 dark:bg-red-950/40 dark:text-red-300">
          {error}
        </div>
      ) : null}

      <Card className="p-5">
        <form onSubmit={handleUpload} className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium">Knowledge Base</label>
              <select
                required
                value={kbId}
                onChange={(e) => setKbId(e.target.value)}
                className="h-9 w-full rounded-md border border-zinc-200 bg-white px-2.5 text-xs dark:border-zinc-800 dark:bg-zinc-950"
              >
                {kbs.map((kb) => (
                  <option key={kb.id} value={kb.id}>{kb.name}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Collection (optional)</label>
              <select
                value={collectionId}
                onChange={(e) => setCollectionId(e.target.value)}
                className="h-9 w-full rounded-md border border-zinc-200 bg-white px-2.5 text-xs dark:border-zinc-800 dark:bg-zinc-950"
              >
                <option value="">None</option>
                {collections.map((c) => (
                  <option key={c.id} value={c.id}>{c.name}</option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium">Tags (comma-separated)</label>
            <Input
              value={tags}
              onChange={(e) => setTags(e.target.value)}
              placeholder="policy, fy2026, legal"
            />
          </div>

          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragActive(true);
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragActive(false);
              const dropped = Array.from(e.dataTransfer.files);
              setSelectedFiles((prev) => [...prev, ...dropped]);
            }}
            className={`flex flex-col items-center justify-center rounded-lg border-2 border-dashed p-8 text-center ${
              dragActive
                ? "border-teal-500 bg-teal-50/40 dark:bg-teal-950/20"
                : "border-zinc-200 dark:border-zinc-800"
            }`}
          >
            <Upload className="mb-2 h-6 w-6 text-zinc-400" />
            <p className="text-xs font-medium">Drag and drop files here, or browse</p>
            <input
              type="file"
              multiple
              onChange={(e) =>
                setSelectedFiles(e.target.files ? Array.from(e.target.files) : [])
              }
              className="mt-3 text-xs"
            />
          </div>

          {selectedFiles.length > 0 ? (
            <div className="space-y-1.5 rounded border border-zinc-200 p-3 text-xs dark:border-zinc-800">
              {selectedFiles.map((f, idx) => (
                <div key={`${f.name}-${idx}`} className="flex items-center justify-between">
                  <span className="truncate font-medium">{f.name}</span>
                  <span className="text-zinc-500">{formatBytes(f.size)}</span>
                </div>
              ))}
            </div>
          ) : null}

          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => navigate("/app/documents")}>
              Cancel
            </Button>
            <Button type="submit" disabled={uploading || selectedFiles.length === 0}>
              {uploading ? "Uploading & Queuing..." : `Upload ${selectedFiles.length || ""} File(s)`}
            </Button>
          </div>
        </form>
      </Card>
    </div>
  );
};

export const DocumentDetailsPage: React.FC = () => {
  const { documentId } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const activeOrgId = useAppStore((s) => s.activeOrgId);
  const organizations = useAppStore((s) => s.organizations);
  const activeRole = organizations.find((o) => o.id === activeOrgId)?.role;

  const { data: doc } = useQuery({
    queryKey: ["document", activeOrgId, documentId],
    queryFn: () => apiFetch<DocumentItem>(`/documents/${documentId}`),
    enabled: Boolean(activeOrgId && documentId),
  });

  const { data: versions = [] } = useQuery({
    queryKey: ["document-versions", activeOrgId, documentId],
    queryFn: () => apiFetch<DocumentVersionItem[]>(`/documents/${documentId}/versions`),
    enabled: Boolean(activeOrgId && documentId),
  });

  const canInspectChunks = activeRole === "owner" || activeRole === "admin";
  const { data: chunks = [] } = useQuery({
    queryKey: ["document-chunks", activeOrgId, documentId],
    queryFn: () => apiFetch<DocumentChunkItem[]>(`/documents/${documentId}/chunks`),
    enabled: Boolean(activeOrgId && documentId && canInspectChunks),
  });

  const [renameTitle, setRenameTitle] = useState("");
  useEffect(() => {
    if (doc) setRenameTitle(doc.title);
  }, [doc]);

  const updateMut = useMutation({
    mutationFn: () =>
      apiFetch(`/documents/${documentId}`, {
        method: "PATCH",
        body: JSON.stringify({ title: renameTitle }),
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["document", activeOrgId, documentId] });
    },
  });

  const reprocessMut = useMutation({
    mutationFn: () => apiFetch(`/documents/${documentId}/reprocess`, { method: "POST" }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["document", activeOrgId, documentId] });
    },
  });

  const deleteMut = useMutation({
    mutationFn: () => apiFetch(`/documents/${documentId}`, { method: "DELETE" }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["documents", activeOrgId] });
      navigate("/app/documents");
    },
  });

  const downloadOriginal = async () => {
    if (!doc) return;
    const blob = await apiDownloadBlob(`/documents/${doc.id}/content?download=true`);
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = doc.filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (!doc) {
    return <div className="p-6 text-xs text-zinc-500">Loading document details...</div>;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-semibold">{doc.title}</h1>
            <StatusBadge status={doc.status} />
          </div>
          <p className="mt-1 text-xs text-zinc-500">
            SHA-256: <span className="font-mono">{doc.content_sha256.slice(0, 16)}</span> &middot;{" "}
            {formatBytes(doc.file_size_bytes)} &middot; v{doc.current_version_number}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link to={`/app/documents/${doc.id}/view`}>
            <Button size="sm" variant="secondary">
              <Eye className="h-3.5 w-3.5" />
              Open Viewer
            </Button>
          </Link>
          <Button size="sm" variant="secondary" onClick={() => void downloadOriginal()}>
            <Download className="h-3.5 w-3.5" />
            Download
          </Button>
          <Button size="sm" variant="secondary" onClick={() => reprocessMut.mutate()}>
            <RefreshCw className="h-3.5 w-3.5" />
            Reprocess
          </Button>
          <Button size="sm" variant="danger" onClick={() => deleteMut.mutate()}>
            <Trash2 className="h-3.5 w-3.5" />
            Delete
          </Button>
        </div>
      </div>

      <Card className="p-4">
        <h2 className="mb-3 text-sm font-semibold">Metadata & Rename</h2>
        <div className="flex max-w-lg gap-2">
          <Input value={renameTitle} onChange={(e) => setRenameTitle(e.target.value)} />
          <Button size="sm" onClick={() => updateMut.mutate()}>Save Title</Button>
        </div>
      </Card>

      <Card className="p-4">
        <h2 className="mb-3 text-sm font-semibold">Document Versions ({versions.length})</h2>
        <table className="w-full text-left text-xs">
          <thead className="border-b border-zinc-200 text-zinc-500 dark:border-zinc-800">
            <tr>
              <th className="py-2">Version</th>
              <th className="py-2">Status</th>
              <th className="py-2">Active Index</th>
              <th className="py-2">Parser</th>
              <th className="py-2">Chunks</th>
              <th className="py-2">Pages</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800">
            {versions.map((v) => (
              <tr key={v.id}>
                <td className="py-2 font-mono">v{v.version_number}</td>
                <td className="py-2"><StatusBadge status={v.status} /></td>
                <td className="py-2">{v.is_active_index ? "Yes" : "No"}</td>
                <td className="py-2">{v.parser_name ?? "-"}</td>
                <td className="py-2">{v.chunk_count}</td>
                <td className="py-2">{v.page_count ?? "-"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      {canInspectChunks ? (
        <Card className="p-4">
          <h2 className="mb-3 text-sm font-semibold">Chunk Inspector ({chunks.length})</h2>
          <div className="max-h-96 space-y-2 overflow-y-auto">
            {chunks.map((ch) => (
              <div
                key={ch.id}
                className="rounded border border-zinc-200 p-3 text-xs dark:border-zinc-800"
              >
                <div className="mb-1 flex flex-wrap gap-2 text-[11px] text-zinc-500">
                  <span className="font-mono">#{ch.chunk_index}</span>
                  <span>{ch.token_count} tokens</span>
                  {ch.page_number ? <span>Page {ch.page_number}</span> : null}
                  {ch.section_ref ? <span>{ch.section_ref}</span> : null}
                </div>
                <p className="whitespace-pre-wrap text-zinc-800 dark:text-zinc-200">{ch.content}</p>
              </div>
            ))}
          </div>
        </Card>
      ) : null}
    </div>
  );
};

export const DocumentViewerPage: React.FC = () => {
  const { documentId } = useParams();
  const [searchParams] = useSearchParams();
  const initialPage = Number(searchParams.get("page") ?? "1") || 1;
  const activeOrgId = useAppStore((s) => s.activeOrgId);

  const [blob, setBlob] = useState<Blob | null>(null);
  const [textPreview, setTextPreview] = useState<string | null>(null);
  const [imgUrl, setImgUrl] = useState<string | null>(null);

  const { data: doc } = useQuery({
    queryKey: ["document", activeOrgId, documentId],
    queryFn: () => apiFetch<DocumentItem>(`/documents/${documentId}`),
    enabled: Boolean(activeOrgId && documentId),
  });

  useEffect(() => {
    if (!doc) return;
    let revokedUrl: string | null = null;
    apiDownloadBlob(`/documents/${doc.id}/content`)
      .then(async (fetched) => {
        setBlob(fetched);
        if (["txt", "md", "csv", "html"].includes(doc.file_extension)) {
          setTextPreview(await fetched.text());
        } else if (["png", "jpg", "jpeg"].includes(doc.file_extension)) {
          revokedUrl = URL.createObjectURL(fetched);
          setImgUrl(revokedUrl);
        }
      })
      .catch(() => {});
    return () => {
      if (revokedUrl) URL.revokeObjectURL(revokedUrl);
    };
  }, [doc]);

  if (!doc) return <div className="p-6 text-xs text-zinc-500">Loading document viewer...</div>;

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-lg font-semibold">{doc.title}</h1>
          <p className="text-xs text-zinc-500">
            {doc.file_extension.toUpperCase()} &middot; v{doc.current_version_number}
          </p>
        </div>
        <Link to={`/app/documents/${doc.id}`}>
          <Button size="sm" variant="secondary">Back to Details</Button>
        </Link>
      </div>

      {doc.file_extension === "pdf" && blob ? (
        <PdfViewer blob={blob} initialPage={initialPage} />
      ) : imgUrl ? (
        <Card className="flex justify-center p-4">
          <img src={imgUrl} alt={doc.title} className="max-h-[75vh] rounded border" />
        </Card>
      ) : textPreview !== null ? (
        <Card className="max-h-[75vh] overflow-auto p-5">
          <pre className="whitespace-pre-wrap font-mono text-xs leading-relaxed">{textPreview}</pre>
        </Card>
      ) : (
        <Card className="p-6 text-xs text-zinc-500">
          Binary preview for .{doc.file_extension} is served via secure download or chunk inspector on the details page.
        </Card>
      )}
    </div>
  );
};
