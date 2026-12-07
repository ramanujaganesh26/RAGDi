import React, { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { z } from "zod";
import { ArrowRight, CheckCircle2, FileSearch, Lock, ShieldCheck } from "lucide-react";
import { Button, Card, Input } from "@/components/ui/Primitives";
import { apiFetch, ApiError } from "@/services/apiClient";
import { useAppStore } from "@/stores/authStore";
import type { AuthTokenResponse, OrganizationSummary } from "@/types/api";

export const LandingPage: React.FC = () => {
  const token = useAppStore((s) => s.accessToken);
  return (
    <div className="min-h-screen bg-white text-zinc-900 dark:bg-zinc-950 dark:text-zinc-100">
      <header className="mx-auto flex h-16 max-w-6xl items-center justify-between border-b border-zinc-200 px-6 dark:border-zinc-800">
        <div className="flex items-center gap-2 font-semibold">
          <span className="flex h-7 w-7 items-center justify-center rounded bg-teal-600 text-xs font-bold text-white">
            R
          </span>
          <span>RAGDi</span>
          <span className="hidden text-xs font-normal text-zinc-500 sm:inline">
            RAG Document Intelligence
          </span>
        </div>
        <div className="flex items-center gap-2">
          {token ? (
            <Link to="/app">
              <Button size="sm">Open Workspace</Button>
            </Link>
          ) : (
            <>
              <Link to="/login">
                <Button variant="ghost" size="sm">Sign in</Button>
              </Link>
              <Link to="/register">
                <Button size="sm">Create Workspace</Button>
              </Link>
            </>
          )}
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-6 py-20">
        <div className="max-w-3xl">
          <div className="inline-flex items-center gap-2 rounded-full border border-zinc-200 bg-zinc-50 px-3 py-1 text-xs font-medium text-zinc-700 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300">
            From Documents to Intelligence
          </div>
          <h1 className="mt-5 text-4xl font-semibold tracking-tight text-zinc-900 sm:text-5xl dark:text-zinc-50">
            Verifiable Document Intelligence for Enterprise Teams.
          </h1>
          <p className="mt-4 text-base leading-relaxed text-zinc-600 dark:text-zinc-400">
            Transform complex PDFs, contracts, spreadsheets, and technical manuals into
            evidence-grounded answers. Built with hybrid vector + full-text retrieval,
            cross-encoder reranking, deterministic citation validation, and strict multi-tenant
            PostgreSQL Row-Level Security.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link to="/register">
              <Button size="lg">
                Start Organization
                <ArrowRight className="h-4 w-4" />
              </Button>
            </Link>
            <Link to="/login">
              <Button size="lg" variant="secondary">
                Sign in to Workspace
              </Button>
            </Link>
          </div>
        </div>

        <div className="mt-16 grid gap-6 md:grid-cols-3">
          <Card className="p-5">
            <FileSearch className="h-5 w-5 text-teal-600" />
            <h2 className="mt-3 text-sm font-semibold">Hybrid Retrieval & Reranking</h2>
            <p className="mt-1.5 text-xs leading-relaxed text-zinc-500 dark:text-zinc-400">
              Combines pgvector cosine similarity with PostgreSQL tsvector keyword search via
              Reciprocal Rank Fusion and cross-encoder reranking.
            </p>
          </Card>
          <Card className="p-5">
            <CheckCircle2 className="h-5 w-5 text-teal-600" />
            <h2 className="mt-3 text-sm font-semibold">Verified Source Citations</h2>
            <p className="mt-1.5 text-xs leading-relaxed text-zinc-500 dark:text-zinc-400">
              Every factual claim maps to an exact chunk, version, and page or section reference
              with interactive PDF.js inspection and explicit abstention when evidence is missing.
            </p>
          </Card>
          <Card className="p-5">
            <ShieldCheck className="h-5 w-5 text-teal-600" />
            <h2 className="mt-3 text-sm font-semibold">Multi-Tenant Security</h2>
            <p className="mt-1.5 text-xs leading-relaxed text-zinc-500 dark:text-zinc-400">
              5-tier RBAC, Argon2id credentials, rotating refresh tokens with reuse detection,
              and PostgreSQL Row-Level Security enforced before retrieval.
            </p>
          </Card>
        </div>
      </main>
    </div>
  );
};

const loginSchema = z.object({
  email: z.string().email("Enter a valid work email"),
  password: z.string().min(1, "Password is required"),
});

export const LoginPage: React.FC = () => {
  const navigate = useNavigate();
  const setAuth = useAppStore((s) => s.setAuth);
  const [serverError, setServerError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<z.infer<typeof loginSchema>>({ resolver: zodResolver(loginSchema) });

  const onSubmit = async (values: z.infer<typeof loginSchema>) => {
    setServerError(null);
    try {
      const resp = await apiFetch<AuthTokenResponse>("/auth/login", {
        method: "POST",
        skipAuth: true,
        body: JSON.stringify(values),
      });
      setAuth(resp);
      navigate(resp.organizations.length > 0 ? "/app" : "/onboarding");
    } catch (err) {
      setServerError(err instanceof ApiError ? err.message : "Sign in failed");
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-zinc-50 px-4 dark:bg-zinc-950">
      <Card className="w-full max-w-md p-6">
        <div className="mb-6 flex items-center gap-2">
          <Lock className="h-4 w-4 text-teal-600" />
          <h1 className="text-lg font-semibold">Sign in to RAGDi</h1>
        </div>
        {serverError ? (
          <div className="mb-4 rounded border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700 dark:border-red-900 dark:bg-red-950/50 dark:text-red-300">
            {serverError}
          </div>
        ) : null}
        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
          <div>
            <label className="mb-1 block text-xs font-medium">Work Email</label>
            <Input type="email" placeholder="alex@company.com" {...register("email")} />
            {errors.email ? <p className="mt-1 text-xs text-red-600">{errors.email.message}</p> : null}
          </div>
          <div>
            <div className="mb-1 flex items-center justify-between">
              <label className="text-xs font-medium">Password</label>
              <Link to="/forgot-password" className="text-xs text-teal-600 hover:underline">
                Forgot password?
              </Link>
            </div>
            <Input type="password" placeholder="Enter your password" {...register("password")} />
            {errors.password ? <p className="mt-1 text-xs text-red-600">{errors.password.message}</p> : null}
          </div>
          <Button type="submit" className="w-full" disabled={isSubmitting}>
            {isSubmitting ? "Signing in..." : "Sign in"}
          </Button>
        </form>
        <p className="mt-4 text-center text-xs text-zinc-500">
          Need an organization workspace?{" "}
          <Link to="/register" className="font-medium text-teal-600 hover:underline">
            Create account
          </Link>
        </p>
      </Card>
    </div>
  );
};

const registerSchema = z.object({
  full_name: z.string().min(2, "Full name is required"),
  email: z.string().email("Enter a valid email"),
  password: z.string().min(10, "Password must be at least 10 characters"),
  organization_name: z.string().optional(),
});

export const RegisterPage: React.FC = () => {
  const navigate = useNavigate();
  const setAuth = useAppStore((s) => s.setAuth);
  const [serverError, setServerError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<z.infer<typeof registerSchema>>({ resolver: zodResolver(registerSchema) });

  const onSubmit = async (values: z.infer<typeof registerSchema>) => {
    setServerError(null);
    try {
      const resp = await apiFetch<AuthTokenResponse>("/auth/register", {
        method: "POST",
        skipAuth: true,
        body: JSON.stringify({
          ...values,
          organization_name: values.organization_name?.trim() || undefined,
        }),
      });
      setAuth(resp);
      navigate(resp.organizations.length > 0 ? "/app" : "/onboarding");
    } catch (err) {
      setServerError(err instanceof ApiError ? err.message : "Registration failed");
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-zinc-50 px-4 dark:bg-zinc-950">
      <Card className="w-full max-w-md p-6">
        <h1 className="mb-1 text-lg font-semibold">Create your RAGDi account</h1>
        <p className="mb-5 text-xs text-zinc-500">
          Provision an isolated document intelligence workspace in seconds.
        </p>
        {serverError ? (
          <div className="mb-4 rounded border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700 dark:border-red-900 dark:bg-red-950/50 dark:text-red-300">
            {serverError}
          </div>
        ) : null}
        <form onSubmit={handleSubmit(onSubmit)} className="space-y-3.5">
          <div>
            <label className="mb-1 block text-xs font-medium">Full Name</label>
            <Input placeholder="Jordan Taylor" {...register("full_name")} />
            {errors.full_name ? <p className="mt-1 text-xs text-red-600">{errors.full_name.message}</p> : null}
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium">Work Email</label>
            <Input type="email" placeholder="jordan@company.com" {...register("email")} />
            {errors.email ? <p className="mt-1 text-xs text-red-600">{errors.email.message}</p> : null}
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium">Password (10+ characters)</label>
            <Input type="password" {...register("password")} />
            {errors.password ? <p className="mt-1 text-xs text-red-600">{errors.password.message}</p> : null}
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium">Organization Name (optional)</label>
            <Input placeholder="Acme Corporation" {...register("organization_name")} />
          </div>
          <Button type="submit" className="w-full" disabled={isSubmitting}>
            {isSubmitting ? "Creating account..." : "Create Account"}
          </Button>
        </form>
        <p className="mt-4 text-center text-xs text-zinc-500">
          Already have an account?{" "}
          <Link to="/login" className="font-medium text-teal-600 hover:underline">Sign in</Link>
        </p>
      </Card>
    </div>
  );
};

export const VerifyEmailPage: React.FC = () => {
  const [params] = useSearchParams();
  const [status, setStatus] = useState<"verifying" | "ok" | "error">("verifying");
  const [msg, setMsg] = useState("Verifying your email token...");

  useEffect(() => {
    const token = params.get("token");
    if (!token) {
      setStatus("error");
      setMsg("Missing verification token.");
      return;
    }
    apiFetch<{ verified: boolean; email: string }>("/auth/verify-email", {
      method: "POST",
      skipAuth: true,
      body: JSON.stringify({ token }),
    })
      .then((res) => {
        setStatus("ok");
        setMsg(`Email ${res.email} has been verified.`);
      })
      .catch((err) => {
        setStatus("error");
        setMsg(err instanceof ApiError ? err.message : "Verification failed.");
      });
  }, [params]);

  return (
    <div className="flex min-h-screen items-center justify-center bg-zinc-50 px-4 dark:bg-zinc-950">
      <Card className="w-full max-w-md p-6 text-center">
        <h1 className="text-lg font-semibold">Email Verification</h1>
        <p className={`mt-2 text-sm ${status === "error" ? "text-red-600" : "text-zinc-600 dark:text-zinc-300"}`}>
          {msg}
        </p>
        <div className="mt-5">
          <Link to="/app"><Button>Continue to Workspace</Button></Link>
        </div>
      </Card>
    </div>
  );
};

export const ForgotPasswordPage: React.FC = () => {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiFetch("/auth/forgot-password", {
      method: "POST",
      skipAuth: true,
      body: JSON.stringify({ email }),
    });
    setSent(true);
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-zinc-50 px-4 dark:bg-zinc-950">
      <Card className="w-full max-w-md p-6">
        <h1 className="text-lg font-semibold">Password Recovery</h1>
        {sent ? (
          <p className="mt-3 text-xs text-zinc-600 dark:text-zinc-300">
            If an account matches that email, a password reset link has been sent (check Mailpit in local dev).
          </p>
        ) : (
          <form onSubmit={submit} className="mt-4 space-y-3">
            <Input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="Enter your account email"
            />
            <Button type="submit" className="w-full">Send Recovery Link</Button>
          </form>
        )}
        <div className="mt-4 text-center">
          <Link to="/login" className="text-xs text-teal-600 hover:underline">Back to sign in</Link>
        </div>
      </Card>
    </div>
  );
};

export const ResetPasswordPage: React.FC = () => {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const token = params.get("token") ?? "";
    try {
      await apiFetch("/auth/reset-password", {
        method: "POST",
        skipAuth: true,
        body: JSON.stringify({ token, new_password: password }),
      });
      navigate("/login");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Reset failed");
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-zinc-50 px-4 dark:bg-zinc-950">
      <Card className="w-full max-w-md p-6">
        <h1 className="text-lg font-semibold">Set New Password</h1>
        {error ? <p className="mt-2 text-xs text-red-600">{error}</p> : null}
        <form onSubmit={submit} className="mt-4 space-y-3">
          <Input
            type="password"
            minLength={10}
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="New password (10+ characters)"
          />
          <Button type="submit" className="w-full">Update Password</Button>
        </form>
      </Card>
    </div>
  );
};

export const OnboardingPage: React.FC = () => {
  const navigate = useNavigate();
  const { organizations, setOrganizations, setActiveOrgId } = useAppStore();
  const [orgName, setOrgName] = useState("");
  const [inviteToken, setInviteToken] = useState("");
  const [error, setError] = useState<string | null>(null);

  const createOrg = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const created = await apiFetch<OrganizationSummary>("/organizations", {
        method: "POST",
        body: JSON.stringify({ name: orgName }),
      });
      setOrganizations([...organizations, created]);
      setActiveOrgId(created.id);
      navigate("/app");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create workspace");
    }
  };

  const acceptInvite = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiFetch("/memberships/accept-invite", {
        method: "POST",
        body: JSON.stringify({ token: inviteToken }),
      });
      const orgs = await apiFetch<OrganizationSummary[]>("/organizations");
      setOrganizations(orgs);
      navigate("/app");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to accept invitation");
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-zinc-50 px-4 dark:bg-zinc-950">
      <Card className="w-full max-w-lg space-y-6 p-6">
        <div>
          <h1 className="text-lg font-semibold">Workspace Onboarding</h1>
          <p className="mt-1 text-xs text-zinc-500">
            Create a new organization workspace or accept an existing team invitation.
          </p>
        </div>
        {error ? <p className="text-xs text-red-600">{error}</p> : null}
        <form onSubmit={createOrg} className="space-y-2.5 border-b border-zinc-200 pb-5 dark:border-zinc-800">
          <label className="block text-xs font-medium">New Organization Name</label>
          <div className="flex gap-2">
            <Input
              required
              value={orgName}
              onChange={(e) => setOrgName(e.target.value)}
              placeholder="Acme Corporation"
            />
            <Button type="submit">Create</Button>
          </div>
        </form>
        <form onSubmit={acceptInvite} className="space-y-2.5">
          <label className="block text-xs font-medium">Or Enter Invitation Token</label>
          <div className="flex gap-2">
            <Input
              required
              value={inviteToken}
              onChange={(e) => setInviteToken(e.target.value)}
              placeholder="Paste invitation token"
            />
            <Button type="submit" variant="secondary">Join</Button>
          </div>
        </form>
      </Card>
    </div>
  );
};
