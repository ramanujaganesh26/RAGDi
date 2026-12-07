import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpen, FolderTree, Lock, Plus, Trash2 } from "lucide-react";
import { Badge, Button, Card, Input } from "@/components/ui/Primitives";
import { apiFetch } from "@/services/apiClient";
import { useAppStore } from "@/stores/authStore";
import type { CollectionItem, KnowledgeBaseItem } from "@/types/api";

export const KnowledgeBasesPage: React.FC = () => {
  const activeOrgId = useAppStore((s) => s.activeOrgId);
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [isRestricted, setIsRestricted] = useState(false);

  const { data: kbs = [] } = useQuery({
    queryKey: ["knowledge-bases", activeOrgId],
    queryFn: () => apiFetch<KnowledgeBaseItem[]>("/knowledge-bases"),
    enabled: Boolean(activeOrgId),
  });

  const createMut = useMutation({
    mutationFn: () =>
      apiFetch("/knowledge-bases", {
        method: "POST",
        body: JSON.stringify({ name, description: description || null, is_restricted: isRestricted }),
      }),
    onSuccess: async () => {
      setName("");
      setDescription("");
      setIsRestricted(false);
      await queryClient.invalidateQueries({ queryKey: ["knowledge-bases", activeOrgId] });
    },
  });

  const deleteMut = useMutation({
    mutationFn: (id: string) => apiFetch(`/knowledge-bases/${id}`, { method: "DELETE" }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["knowledge-bases", activeOrgId] });
    },
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold">Knowledge Bases</h1>
        <p className="text-xs text-zinc-500">
          Organize documents into access-controlled domains with optional restricted permissions.
        </p>
      </div>

      <Card className="p-4">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMut.mutate();
          }}
          className="flex flex-wrap items-end gap-3"
        >
          <div className="w-56">
            <label className="mb-1 block text-xs font-medium">Name</label>
            <Input required value={name} onChange={(e) => setName(e.target.value)} placeholder="Legal & Compliance" />
          </div>
          <div className="min-w-[220px] flex-1">
            <label className="mb-1 block text-xs font-medium">Description</label>
            <Input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Contracts and policies" />
          </div>
          <label className="flex items-center gap-1.5 pb-2 text-xs">
            <input
              type="checkbox"
              checked={isRestricted}
              onChange={(e) => setIsRestricted(e.target.checked)}
            />
            Restricted Access
          </label>
          <Button type="submit" size="sm">
            <Plus className="h-3.5 w-3.5" />
            Create KB
          </Button>
        </form>
      </Card>

      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
        {kbs.map((kb) => (
          <Card key={kb.id} className="flex flex-col justify-between p-4">
            <div>
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2">
                  <BookOpen className="h-4 w-4 text-teal-600" />
                  <h2 className="text-sm font-semibold">{kb.name}</h2>
                </div>
                {kb.is_restricted ? (
                  <Badge tone="amber"><Lock className="mr-1 h-3 w-3" />Restricted</Badge>
                ) : (
                  <Badge>Org-Wide</Badge>
                )}
              </div>
              <p className="mt-2 text-xs text-zinc-500">{kb.description ?? "No description"}</p>
            </div>
            <div className="mt-4 flex items-center justify-between border-t border-zinc-100 pt-3 text-xs dark:border-zinc-800">
              <span>{kb.document_count} documents</span>
              {!kb.is_default ? (
                <Button size="sm" variant="ghost" onClick={() => deleteMut.mutate(kb.id)}>
                  <Trash2 className="h-3.5 w-3.5 text-red-500" />
                </Button>
              ) : (
                <Badge tone="teal">Default</Badge>
              )}
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
};

export const CollectionsPage: React.FC = () => {
  const activeOrgId = useAppStore((s) => s.activeOrgId);
  const queryClient = useQueryClient();
  const [kbId, setKbId] = useState("");
  const [name, setName] = useState("");

  const { data: kbs = [] } = useQuery({
    queryKey: ["knowledge-bases", activeOrgId],
    queryFn: () => apiFetch<KnowledgeBaseItem[]>("/knowledge-bases"),
    enabled: Boolean(activeOrgId),
  });

  const { data: collections = [] } = useQuery({
    queryKey: ["collections", activeOrgId],
    queryFn: () => apiFetch<CollectionItem[]>("/collections"),
    enabled: Boolean(activeOrgId),
  });

  const createMut = useMutation({
    mutationFn: () =>
      apiFetch("/collections", {
        method: "POST",
        body: JSON.stringify({ knowledge_base_id: kbId || kbs[0]?.id, name }),
      }),
    onSuccess: async () => {
      setName("");
      await queryClient.invalidateQueries({ queryKey: ["collections", activeOrgId] });
    },
  });

  const deleteMut = useMutation({
    mutationFn: (id: string) => apiFetch(`/collections/${id}`, { method: "DELETE" }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["collections", activeOrgId] });
    },
  });

  return (
    <div className="space-y-5">
      <h1 className="text-xl font-semibold">Collections & Folders</h1>
      <Card className="p-4">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMut.mutate();
          }}
          className="flex flex-wrap items-end gap-3"
        >
          <div>
            <label className="mb-1 block text-xs font-medium">Knowledge Base</label>
            <select
              value={kbId || kbs[0]?.id || ""}
              onChange={(e) => setKbId(e.target.value)}
              className="h-9 rounded-md border border-zinc-200 bg-white px-2.5 text-xs dark:border-zinc-800 dark:bg-zinc-950"
            >
              {kbs.map((kb) => (
                <option key={kb.id} value={kb.id}>{kb.name}</option>
              ))}
            </select>
          </div>
          <div className="w-64">
            <label className="mb-1 block text-xs font-medium">Collection Name</label>
            <Input required value={name} onChange={(e) => setName(e.target.value)} placeholder="HR Policies" />
          </div>
          <Button type="submit" size="sm">Create Collection</Button>
        </form>
      </Card>

      <Card className="divide-y divide-zinc-100 dark:divide-zinc-800">
        {collections.length === 0 ? (
          <p className="p-6 text-center text-xs text-zinc-500">No collections created yet.</p>
        ) : (
          collections.map((c) => (
            <div key={c.id} className="flex items-center justify-between px-4 py-3 text-xs">
              <div className="flex items-center gap-2 font-medium">
                <FolderTree className="h-4 w-4 text-teal-600" />
                <span>{c.name}</span>
              </div>
              <Button size="sm" variant="ghost" onClick={() => deleteMut.mutate(c.id)}>
                <Trash2 className="h-3.5 w-3.5 text-red-500" />
              </Button>
            </div>
          ))
        )}
      </Card>
    </div>
  );
};
