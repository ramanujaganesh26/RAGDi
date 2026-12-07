import React, { Component, Suspense, lazy } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "@/components/layout/AppShell";
import {
  ForgotPasswordPage,
  LandingPage,
  LoginPage,
  OnboardingPage,
  RegisterPage,
  ResetPasswordPage,
  VerifyEmailPage,
} from "@/features/authentication/AuthPages";
import { DashboardPage } from "@/features/dashboard/DashboardPage";
import { AccessDeniedPage, NotFoundPage } from "@/features/administration/AdminPages";
import { useAppStore } from "@/stores/authStore";

// Lazy-loaded feature routes for optimal bundle splitting
const AssistantPage = lazy(() =>
  import("@/features/assistant/AssistantPage").then((m) => ({ default: m.AssistantPage }))
);
const HistoryPage = lazy(() =>
  import("@/features/assistant/AssistantPage").then((m) => ({ default: m.HistoryPage }))
);
const DocumentLibraryPage = lazy(() =>
  import("@/features/documents/DocumentPages").then((m) => ({ default: m.DocumentLibraryPage }))
);
const DocumentUploadPage = lazy(() =>
  import("@/features/documents/DocumentPages").then((m) => ({ default: m.DocumentUploadPage }))
);
const DocumentDetailsPage = lazy(() =>
  import("@/features/documents/DocumentPages").then((m) => ({ default: m.DocumentDetailsPage }))
);
const DocumentViewerPage = lazy(() =>
  import("@/features/documents/DocumentPages").then((m) => ({ default: m.DocumentViewerPage }))
);
const KnowledgeBasesPage = lazy(() =>
  import("@/features/knowledge-bases/KnowledgeBasePages").then((m) => ({
    default: m.KnowledgeBasesPage,
  }))
);
const CollectionsPage = lazy(() =>
  import("@/features/knowledge-bases/KnowledgeBasePages").then((m) => ({
    default: m.CollectionsPage,
  }))
);
const SearchPage = lazy(() =>
  import("@/features/search/SearchPage").then((m) => ({ default: m.SearchPage }))
);
const AnalyticsPage = lazy(() =>
  import("@/features/analytics/AnalyticsAndEvalPages").then((m) => ({ default: m.AnalyticsPage }))
);
const EvaluationDashboardPage = lazy(() =>
  import("@/features/analytics/AnalyticsAndEvalPages").then((m) => ({
    default: m.EvaluationDashboardPage,
  }))
);
const TeamPage = lazy(() =>
  import("@/features/administration/AdminPages").then((m) => ({ default: m.TeamPage }))
);
const RolesPage = lazy(() =>
  import("@/features/administration/AdminPages").then((m) => ({ default: m.RolesPage }))
);
const ModelSettingsPage = lazy(() =>
  import("@/features/administration/AdminPages").then((m) => ({ default: m.ModelSettingsPage }))
);
const OrgSettingsPage = lazy(() =>
  import("@/features/administration/AdminPages").then((m) => ({ default: m.OrgSettingsPage }))
);
const ProfilePage = lazy(() =>
  import("@/features/administration/AdminPages").then((m) => ({ default: m.ProfilePage }))
);
const AuditLogsPage = lazy(() =>
  import("@/features/administration/AdminPages").then((m) => ({ default: m.AuditLogsPage }))
);
const SystemHealthPage = lazy(() =>
  import("@/features/administration/AdminPages").then((m) => ({ default: m.SystemHealthPage }))
);
const IngestionMonitorPage = lazy(() =>
  import("@/features/administration/AdminPages").then((m) => ({ default: m.IngestionMonitorPage }))
);

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 15_000,
    },
  },
});

class AppErrorBoundary extends Component<
  { children: React.ReactNode },
  { hasError: boolean; errorMsg: string }
> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false, errorMsg: "" };
  }

  static getDerivedStateFromError(error: Error) {
    return { hasError: true, errorMsg: error.message };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex min-h-screen flex-col items-center justify-center p-6 text-center">
          <h1 className="text-lg font-semibold">Application Error</h1>
          <p className="mt-2 text-xs text-zinc-500">{this.state.errorMsg}</p>
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="mt-4 rounded bg-teal-600 px-4 py-2 text-xs font-medium text-white"
          >
            Reload RAGDi
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

const ProtectedRoute: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const token = useAppStore((s) => s.accessToken);
  if (!token) {
    return <Navigate to="/login" replace />;
  }
  return <>{children}</>;
};

export const App: React.FC = () => {
  return (
    <AppErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <Suspense fallback={<div className="p-6 text-xs text-zinc-500">Loading view...</div>}>
            <Routes>
              <Route path="/" element={<LandingPage />} />
              <Route path="/login" element={<LoginPage />} />
              <Route path="/register" element={<RegisterPage />} />
              <Route path="/verify-email" element={<VerifyEmailPage />} />
              <Route path="/forgot-password" element={<ForgotPasswordPage />} />
              <Route path="/reset-password" element={<ResetPasswordPage />} />
              <Route
                path="/onboarding"
                element={
                  <ProtectedRoute>
                    <OnboardingPage />
                  </ProtectedRoute>
                }
              />

              <Route
                path="/app"
                element={
                  <ProtectedRoute>
                    <AppShell />
                  </ProtectedRoute>
                }
              >
                <Route index element={<DashboardPage />} />
                <Route path="assistant" element={<AssistantPage />} />
                <Route path="assistant/:conversationId" element={<AssistantPage />} />
                <Route path="history" element={<HistoryPage />} />
                <Route path="documents" element={<DocumentLibraryPage />} />
                <Route path="documents/upload" element={<DocumentUploadPage />} />
                <Route path="documents/:documentId" element={<DocumentDetailsPage />} />
                <Route path="documents/:documentId/view" element={<DocumentViewerPage />} />
                <Route path="knowledge-bases" element={<KnowledgeBasesPage />} />
                <Route path="collections" element={<CollectionsPage />} />
                <Route path="search" element={<SearchPage />} />
                <Route path="analytics" element={<AnalyticsPage />} />
                <Route path="evaluations" element={<EvaluationDashboardPage />} />
                <Route path="ingestion" element={<IngestionMonitorPage />} />
                <Route path="team" element={<TeamPage />} />
                <Route path="roles" element={<RolesPage />} />
                <Route path="settings/models" element={<ModelSettingsPage />} />
                <Route path="settings/organization" element={<OrgSettingsPage />} />
                <Route path="profile" element={<ProfilePage />} />
                <Route path="audit-logs" element={<AuditLogsPage />} />
                <Route path="health" element={<SystemHealthPage />} />
                <Route path="access-denied" element={<AccessDeniedPage />} />
              </Route>

              <Route path="*" element={<NotFoundPage />} />
            </Routes>
          </Suspense>
        </BrowserRouter>
      </QueryClientProvider>
    </AppErrorBoundary>
  );
};

export default App;
