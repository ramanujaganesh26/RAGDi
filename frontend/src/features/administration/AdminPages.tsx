import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Activity, CheckCircle2, Cpu, ShieldAlert, ShieldCheck, Trash2, UserPlus } from "lucide-react";
import { Badge, Button, Card, Input, StatusBadge } from "@/components/ui/Primitives";
import { apiFetch, ApiError } from "@/services/apiClient";
import { useAppStore } from "@/stores/authStore";
import type {
  AuditLogItem,
  IngestionJobItem,
  InvitationItem,
  MemberItem,
  OrganizationSummary,
  ProviderConfigItem,
  Role,
} from "@/types/api";
import { formatRelativeDate } from "@/utils/cn";

export const TeamPage: React.FC = () => {
  const activeOrgId = useAppStore((s) => s.activeOrgId);
  const queryClient = useQueryClient();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("member");
  const [invitePreview, setInvitePreview] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const { data: members = [] } = useQuery({
    queryKey: ["members", activeOrgId],
    queryFn: () => apiFetch<MemberItem[]>("/memberships"),
    enabled: Boolean(activeOrgId),
  });

  const { data: invitations = [] } = useQuery({
    queryKey: ["invitations", activeOrgId],
    queryFn: () => apiFetch<InvitationItem[]>("/memberships/invitations"),
    enabled: Boolean(activeOrgId),
  });

  const inviteMut = useMutation({
    mutationFn: () =>
      apiFetch<{ invite_token_preview?: string | null }>("/memberships/invite", {
        method: "POST",
        body: JSON.stringify({ email, role }),
      }),
    onSuccess: async (res) => {
      setEmail("");
      setErrMsg(null);
      setInvitePreview(res.invite_token_preview ?? null);
      await queryClient.invalidateQueries({ queryKey: ["invitations", activeOrgId] });
    },
    onError: (err) => setErrMsg(err instanceof ApiError ? err.message : "Invite failed"),
  });

  const roleMut = useMutation({
    mutationFn: ({ id, newRole }: { id: string; newRole: Role }) =>
      apiFetch(`/memberships/${id}`, { method: "PATCH", body: JSON.stringify({ role: newRole }) }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["members", activeOrgId] });
    },
  });

  const removeMut = useMutation({
    mutationFn: (id: string) => apiFetch(`/memberships/${id}`, { method: "DELETE" }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["members", activeOrgId] });
    },
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold">Team Management</h1>
        <p className="text-xs text-zinc-500">Invite colleagues and manage workspace roles.</p>
      </div>

      <Card className="p-4">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            inviteMut.mutate();
          }}
          className="flex flex-wrap items-end gap-3"
        >
          <div className="w-72">
            <label className="mb-1 block text-xs font-medium">Invite Email</label>
            <Input required type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="colleague@company.com" />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium">Role</label>
            <select
              value={role}
              onChange={(e) => setRole(e.target.value as Role)}
              className="h-9 rounded-md border border-zinc-200 bg-white px-2.5 text-xs dark:border-zinc-800 dark:bg-zinc-950"
            >
              <option value="admin">Admin</option>
              <option value="editor">Editor</option>
              <option value="member">Member</option>
              <option value="viewer">Viewer</option>
            </select>
          </div>
          <Button type="submit" size="sm">
            <UserPlus className="h-3.5 w-3.5" />
            Send Invitation
          </Button>
        </form>
        {errMsg ? <p className="mt-2 text-xs text-red-600">{errMsg}</p> : null}
        {invitePreview ? (
          <p className="mt-2 text-xs text-teal-700 dark:text-teal-300">
            Dev invite token: <span className="font-mono">{invitePreview}</span>
          </p>
        ) : null}
      </Card>

      <Card className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-zinc-200 bg-zinc-50 text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900/60">
            <tr>
              <th className="px-4 py-2.5">Name</th>
              <th className="px-4 py-2.5">Email</th>
              <th className="px-4 py-2.5">Role</th>
              <th className="px-4 py-2.5">Joined</th>
              <th className="px-4 py-2.5 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800">
            {members.map((m) => (
              <tr key={m.membership_id}>
                <td className="px-4 py-2.5 font-medium">{m.full_name}</td>
                <td className="px-4 py-2.5 text-zinc-500">{m.email}</td>
                <td className="px-4 py-2.5">
                  <select
                    aria-label={`Role for ${m.email}`}
                    value={m.role}
                    onChange={(e) => roleMut.mutate({ id: m.membership_id, newRole: e.target.value as Role })}
                    className="h-7 rounded border border-zinc-200 bg-white px-2 text-xs dark:border-zinc-800 dark:bg-zinc-950"
                  >
                    {["owner", "admin", "editor", "member", "viewer"].map((r) => (
                      <option key={r} value={r}>{r}</option>
                    ))}
                  </select>
                </td>
                <td className="px-4 py-2.5 text-zinc-500">{formatRelativeDate(m.joined_at)}</td>
                <td className="px-4 py-2.5 text-right">
                  <Button size="sm" variant="ghost" onClick={() => removeMut.mutate(m.membership_id)}>
                    <Trash2 className="h-3.5 w-3.5 text-red-500" />
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      {invitations.length > 0 ? (
        <Card className="p-4">
          <h2 className="mb-2 text-sm font-semibold">Pending & Past Invitations</h2>
          <div className="space-y-1.5 text-xs">
            {invitations.map((inv) => (
              <div key={inv.id} className="flex items-center justify-between border-b border-zinc-100 py-1.5 dark:border-zinc-800">
                <span>{inv.email} ({inv.role})</span>
                <Badge tone={inv.accepted_at ? "emerald" : "amber"}>
                  {inv.accepted_at ? "Accepted" : "Pending"}
                </Badge>
              </div>
            ))}
          </div>
        </Card>
      ) : null}
    </div>
  );
};

export const RolesPage: React.FC = () => {
  const matrix = [
    { cap: "Ask AI Assistant & Search", owner: true, admin: true, editor: true, member: true, viewer: true },
    { cap: "Upload, Update & Delete Documents", owner: true, admin: true, editor: true, member: false, viewer: false },
    { cap: "Manage Knowledge Bases", owner: true, admin: true, editor: true, member: false, viewer: false },
    { cap: "View Analytics", owner: true, admin: true, editor: true, member: false, viewer: false },
    { cap: "Inspect Chunks & Search Diagnostics", owner: true, admin: true, editor: false, member: false, viewer: false },
    { cap: "Manage Team, Models & Audit Logs", owner: true, admin: true, editor: false, member: false, viewer: false },
    { cap: "Delete Organization / Assign Owner", owner: true, admin: false, editor: false, member: false, viewer: false },
  ];

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Roles & RBAC Permissions Matrix</h1>
      <Card className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-zinc-200 bg-zinc-50 text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900/60">
            <tr>
              <th className="px-4 py-2.5">Capability</th>
              <th className="px-4 py-2.5">Owner</th>
              <th className="px-4 py-2.5">Admin</th>
              <th className="px-4 py-2.5">Editor</th>
              <th className="px-4 py-2.5">Member</th>
              <th className="px-4 py-2.5">Viewer</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800">
            {matrix.map((row) => (
              <tr key={row.cap}>
                <td className="px-4 py-2.5 font-medium">{row.cap}</td>
                {[row.owner, row.admin, row.editor, row.member, row.viewer].map((ok, idx) => (
                  <td key={idx} className="px-4 py-2.5">
                    {ok ? <CheckCircle2 className="h-4 w-4 text-emerald-600" /> : <span className="text-zinc-300">-</span>}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
};

export const ModelSettingsPage: React.FC = () => {
  const activeOrgId = useAppStore((s) => s.activeOrgId);
  const queryClient = useQueryClient();
  const [providerName, setProviderName] = useState<"ollama" | "openai" | "gemini">("ollama");
  const [modelName, setModelName] = useState("qwen2.5:7b");
  const [baseUrl, setBaseUrl] = useState("http://localhost:11434");
  const [apiKey, setApiKey] = useState("");
  const [externalApproved, setExternalApproved] = useState(false);
  const [healthMsg, setHealthMsg] = useState<string | null>(null);

  const { data: configs = [] } = useQuery({
    queryKey: ["providers", activeOrgId],
    queryFn: () => apiFetch<ProviderConfigItem[]>("/providers"),
    enabled: Boolean(activeOrgId),
  });

  const { data: ollamaInfo } = useQuery({
    queryKey: ["ollama-models", activeOrgId],
    queryFn: () =>
      apiFetch<{
        base_url: string;
        default_model: string;
        healthy: boolean;
        models: Array<{ name: string; parameter_size: string; quantization: string }>;
      }>("/providers/ollama/models"),
    enabled: Boolean(activeOrgId),
  });

  const saveMut = useMutation({
    mutationFn: () =>
      apiFetch("/providers", {
        method: "PUT",
        body: JSON.stringify({
          provider_type: "llm",
          provider_name: providerName,
          model_name: modelName,
          base_url: baseUrl || null,
          api_key: apiKey || null,
          is_enabled: true,
          is_default: true,
          external_processing_approved: externalApproved,
        }),
      }),
    onSuccess: async () => {
      setApiKey("");
      await queryClient.invalidateQueries({ queryKey: ["providers", activeOrgId] });
    },
  });

  const checkHealth = async (id: string) => {
    const res = await apiFetch<{ healthy: boolean; provider: string; error?: string }>(
      `/providers/${id}/health`,
      { method: "POST" }
    );
    setHealthMsg(`${res.provider}: ${res.healthy ? "Healthy" : res.error ?? "Unreachable"}`);
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold">AI Model & Provider Settings</h1>
        <p className="text-xs text-zinc-500">
          API keys are encrypted at rest server-side. External cloud providers remain blocked unless explicitly approved.
        </p>
      </div>

      <Card className="p-5">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            saveMut.mutate();
          }}
          className="grid gap-4 sm:grid-cols-2"
        >
          <div>
            <label className="mb-1 block text-xs font-medium">Provider</label>
            <select
              value={providerName}
              onChange={(e) => {
                const v = e.target.value as "ollama" | "openai" | "gemini";
                setProviderName(v);
                setModelName(v === "ollama" ? "qwen2.5:7b" : v === "openai" ? "gpt-4o-mini" : "gemini-2.0-flash");
              }}
              className="h-9 w-full rounded-md border border-zinc-200 bg-white px-2.5 text-xs dark:border-zinc-800 dark:bg-zinc-950"
            >
              <option value="ollama">Ollama (Local)</option>
              <option value="openai">OpenAI</option>
              <option value="gemini">Google Gemini</option>
            </select>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium">Model Identifier</label>
            {providerName === "ollama" && ollamaInfo && ollamaInfo.models.length > 0 ? (
              <select
                value={modelName}
                onChange={(e) => setModelName(e.target.value)}
                className="h-9 w-full rounded-md border border-zinc-200 bg-white px-2.5 text-xs dark:border-zinc-800 dark:bg-zinc-950"
              >
                {ollamaInfo.models.map((m) => (
                  <option key={m.name} value={m.name}>
                    {m.name} {m.parameter_size ? `(${m.parameter_size})` : ""}
                  </option>
                ))}
              </select>
            ) : (
              <Input required value={modelName} onChange={(e) => setModelName(e.target.value)} />
            )}
          </div>
          {providerName === "ollama" ? (
            <div>
              <label className="mb-1 block text-xs font-medium">Ollama Base URL</label>
              <Input value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} />
            </div>
          ) : (
            <div>
              <label className="mb-1 block text-xs font-medium">API Key (Encrypted at Rest)</label>
              <Input type="password" value={apiKey} onChange={(e) => setApiKey(e.target.value)} placeholder="sk-..." />
            </div>
          )}
          <div className="flex items-end pb-1.5">
            <label className="flex items-center gap-2 text-xs">
              <input
                type="checkbox"
                checked={externalApproved}
                onChange={(e) => setExternalApproved(e.target.checked)}
              />
              Explicitly approve external document context processing
            </label>
          </div>
          <div className="sm:col-span-2">
            <Button type="submit" size="sm">Save Default Provider</Button>
          </div>
        </form>
      </Card>

      {healthMsg ? (
        <div className="rounded border border-teal-200 bg-teal-50 px-3 py-2 text-xs text-teal-800 dark:border-teal-900 dark:bg-teal-950/40 dark:text-teal-200">
          {healthMsg}
        </div>
      ) : null}

      <div className="space-y-2">
        {configs.map((c) => (
          <Card key={c.id} className="flex items-center justify-between p-4 text-xs">
            <div className="flex items-center gap-3">
              <Cpu className="h-4 w-4 text-teal-600" />
              <div>
                <div className="font-semibold">
                  {c.provider_name} &middot; <span className="font-mono">{c.model_name}</span>
                </div>
                <div className="text-zinc-500">
                  {c.is_default ? "Default" : "Secondary"} &middot;{" "}
                  {c.has_api_key ? "Encrypted key stored" : c.base_url ?? "Env default"}
                </div>
              </div>
            </div>
            <Button size="sm" variant="secondary" onClick={() => void checkHealth(c.id)}>
              Check Health
            </Button>
          </Card>
        ))}
      </div>
    </div>
  );
};

export const OrgSettingsPage: React.FC = () => {
  const { organizations, activeOrgId, setOrganizations } = useAppStore();
  const currentOrg = organizations.find((o) => o.id === activeOrgId);
  const [name, setName] = useState(currentOrg?.name ?? "");
  const [retention, setRetention] = useState(currentOrg?.retention_days ?? 365);
  const [saved, setSaved] = useState(false);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    const updated = await apiFetch<OrganizationSummary>("/organizations/current", {
      method: "PATCH",
      body: JSON.stringify({ name, retention_days: Number(retention) }),
    });
    setOrganizations(organizations.map((o) => (o.id === updated.id ? updated : o)));
    setSaved(true);
  };

  return (
    <div className="max-w-lg space-y-4">
      <h1 className="text-xl font-semibold">Organization Settings</h1>
      <Card className="p-5">
        <form onSubmit={(e) => void save(e)} className="space-y-4">
          <div>
            <label className="mb-1 block text-xs font-medium">Organization Name</label>
            <Input required value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium">Data Retention Policy (days)</label>
            <Input
              type="number"
              min={7}
              max={3650}
              value={retention}
              onChange={(e) => setRetention(Number(e.target.value))}
            />
          </div>
          <Button type="submit" size="sm">Save Settings</Button>
          {saved ? <p className="text-xs text-emerald-600">Settings saved.</p> : null}
        </form>
      </Card>
    </div>
  );
};

export const ProfilePage: React.FC = () => {
  const user = useAppStore((s) => s.user);
  const [fullName, setFullName] = useState(user?.full_name ?? "");
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [msg, setMsg] = useState<string | null>(null);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiFetch("/users/me", {
      method: "PATCH",
      body: JSON.stringify({
        full_name: fullName,
        ...(newPassword ? { current_password: currentPassword, new_password: newPassword } : {}),
      }),
    });
    setCurrentPassword("");
    setNewPassword("");
    setMsg("Profile updated.");
  };

  return (
    <div className="max-w-lg space-y-4">
      <h1 className="text-xl font-semibold">User Profile</h1>
      <Card className="p-5">
        <form onSubmit={(e) => void save(e)} className="space-y-4">
          <div>
            <label className="mb-1 block text-xs font-medium">Email</label>
            <Input disabled value={user?.email ?? ""} />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium">Full Name</label>
            <Input required value={fullName} onChange={(e) => setFullName(e.target.value)} />
          </div>
          <div className="border-t border-zinc-200 pt-3 dark:border-zinc-800">
            <label className="mb-1 block text-xs font-medium">Current Password (for password change)</label>
            <Input type="password" value={currentPassword} onChange={(e) => setCurrentPassword(e.target.value)} />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium">New Password (optional)</label>
            <Input type="password" value={newPassword} onChange={(e) => setNewPassword(e.target.value)} />
          </div>
          <Button type="submit" size="sm">Save Profile</Button>
          {msg ? <p className="text-xs text-emerald-600">{msg}</p> : null}
        </form>
      </Card>
    </div>
  );
};

export const AuditLogsPage: React.FC = () => {
  const activeOrgId = useAppStore((s) => s.activeOrgId);
  const [actionFilter, setActionFilter] = useState("");

  const { data: logs = [] } = useQuery({
    queryKey: ["audit-logs", activeOrgId, actionFilter],
    queryFn: () =>
      apiFetch<AuditLogItem[]>(
        actionFilter ? `/audit-logs?action=${encodeURIComponent(actionFilter)}` : "/audit-logs"
      ),
    enabled: Boolean(activeOrgId),
  });

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold">Security Audit Logs</h1>
        <div className="w-60">
          <Input
            value={actionFilter}
            onChange={(e) => setActionFilter(e.target.value)}
            placeholder="Filter by action..."
          />
        </div>
      </div>
      <Card className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-zinc-200 bg-zinc-50 text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900/60">
            <tr>
              <th className="px-4 py-2.5">Timestamp</th>
              <th className="px-4 py-2.5">Action</th>
              <th className="px-4 py-2.5">Resource</th>
              <th className="px-4 py-2.5">Status</th>
              <th className="px-4 py-2.5">IP</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800">
            {logs.map((l) => (
              <tr key={l.id}>
                <td className="px-4 py-2.5 text-zinc-500">{formatRelativeDate(l.created_at)}</td>
                <td className="px-4 py-2.5 font-mono">{l.action}</td>
                <td className="px-4 py-2.5">{l.resource_type}</td>
                <td className="px-4 py-2.5"><StatusBadge status={l.status} /></td>
                <td className="px-4 py-2.5 font-mono text-zinc-500">{l.ip_address ?? "-"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
};

export const SystemHealthPage: React.FC = () => {
  const { data: status } = useQuery({
    queryKey: ["system-health"],
    queryFn: () =>
      apiFetch<{
        status: string;
        environment: string;
        version: string;
        llm_provider: string;
        llm_model: string;
        embedding_model: string;
        checks: Record<string, boolean>;
      }>("/health/status", { skipAuth: true }),
    refetchInterval: 10000,
  });

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">System Health</h1>
      {!status ? (
        <Card className="p-5 text-xs text-zinc-500">Checking backend subsystems...</Card>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2">
          <Card className="p-4 space-y-2 text-xs">
            <div className="flex items-center gap-2 font-semibold text-sm">
              <Activity className="h-4 w-4 text-teal-600" />
              <span>Service Overview</span>
              <StatusBadge status={status.status === "ready" ? "ready" : "retrying"} />
            </div>
            <div>Environment: <span className="font-mono">{status.environment}</span></div>
            <div>Version: <span className="font-mono">{status.version}</span></div>
            <div>LLM Provider: <span className="font-mono">{status.llm_provider} ({status.llm_model})</span></div>
            <div>Embedding Model: <span className="font-mono">{status.embedding_model}</span></div>
          </Card>

          <Card className="p-4 space-y-2 text-xs">
            <div className="text-sm font-semibold">Dependency Probes</div>
            {Object.entries(status.checks).map(([key, ok]) => (
              <div key={key} className="flex items-center justify-between border-b border-zinc-100 py-1.5 dark:border-zinc-800">
                <span className="capitalize">{key.replace("_", " ")}</span>
                <Badge tone={ok ? "emerald" : "red"}>{ok ? "Connected" : "Unavailable"}</Badge>
              </div>
            ))}
          </Card>
        </div>
      )}
    </div>
  );
};

export const IngestionMonitorPage: React.FC = () => {
  const activeOrgId = useAppStore((s) => s.activeOrgId);
  const queryClient = useQueryClient();

  const { data: jobs = [] } = useQuery({
    queryKey: ["ingestion-jobs", activeOrgId],
    queryFn: () => apiFetch<IngestionJobItem[]>("/ingestion-jobs"),
    enabled: Boolean(activeOrgId),
    refetchInterval: 4000,
  });

  const cancelMut = useMutation({
    mutationFn: (id: string) => apiFetch(`/ingestion-jobs/${id}/cancel`, { method: "POST" }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["ingestion-jobs", activeOrgId] });
    },
  });

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Ingestion Pipeline Monitor</h1>
      <Card className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-zinc-200 bg-zinc-50 text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900/60">
            <tr>
              <th className="px-4 py-2.5">Job ID</th>
              <th className="px-4 py-2.5">Status</th>
              <th className="px-4 py-2.5">Progress</th>
              <th className="px-4 py-2.5">Attempts</th>
              <th className="px-4 py-2.5">Error</th>
              <th className="px-4 py-2.5 text-right">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800">
            {jobs.map((j) => (
              <tr key={j.id}>
                <td className="px-4 py-2.5 font-mono">
                  <Link to={`/app/documents/${j.document_id}`} className="hover:text-teal-600">
                    {j.id.slice(0, 8)}
                  </Link>
                </td>
                <td className="px-4 py-2.5"><StatusBadge status={j.status} /></td>
                <td className="px-4 py-2.5">{j.progress_percent}%</td>
                <td className="px-4 py-2.5">{j.attempts} / {j.max_attempts}</td>
                <td className="px-4 py-2.5 max-w-xs truncate text-red-600">{j.error_message ?? "-"}</td>
                <td className="px-4 py-2.5 text-right">
                  {j.status === "queued" || j.status === "extracting" ? (
                    <Button size="sm" variant="ghost" onClick={() => cancelMut.mutate(j.id)}>
                      Cancel
                    </Button>
                  ) : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
};

export const AccessDeniedPage: React.FC = () => (
  <div className="flex min-h-[60vh] flex-col items-center justify-center text-center">
    <ShieldAlert className="h-8 w-8 text-amber-500" />
    <h1 className="mt-3 text-lg font-semibold">Access Denied</h1>
    <p className="mt-1 text-xs text-zinc-500">
      Your current workspace role does not permit this operation.
    </p>
    <Link to="/app" className="mt-4">
      <Button size="sm">Return to Dashboard</Button>
    </Link>
  </div>
);

export const NotFoundPage: React.FC = () => (
  <div className="flex min-h-[60vh] flex-col items-center justify-center text-center">
    <ShieldCheck className="h-8 w-8 text-zinc-400" />
    <h1 className="mt-3 text-lg font-semibold">Page Not Found</h1>
    <p className="mt-1 text-xs text-zinc-500">The requested RAGDi resource could not be located.</p>
    <Link to="/" className="mt-4">
      <Button size="sm" variant="secondary">Go Home</Button>
    </Link>
  </div>
);
