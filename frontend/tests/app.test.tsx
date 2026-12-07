import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { LandingPage, LoginPage, RegisterPage } from "@/features/authentication/AuthPages";
import { RolesPage } from "@/features/administration/AdminPages";
import { SourceInspector } from "@/components/shared/SourceInspector";
import { useAppStore } from "@/stores/authStore";

function wrap(ui: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>
  );
}

describe("RAGDi Frontend Components", () => {
  it("renders marketing landing page with core branding and navigation", () => {
    wrap(<LandingPage />);
    expect(screen.getByText("RAGDi")).toBeInTheDocument();
    expect(screen.getByText(/Verifiable Document Intelligence/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Start Organization/i })).toBeInTheDocument();
  });

  it("validates login form inputs on submit", async () => {
    const user = userEvent.setup();
    wrap(<LoginPage />);
    await user.click(screen.getByRole("button", { name: /Sign in/i }));
    expect(await screen.findByText(/Enter a valid work email/i)).toBeInTheDocument();
    expect(await screen.findByText(/Password is required/i)).toBeInTheDocument();
  });

  it("validates registration password minimum length", async () => {
    const user = userEvent.setup();
    wrap(<RegisterPage />);
    await user.type(screen.getByPlaceholderText("Jordan Taylor"), "Jordan Taylor");
    await user.type(screen.getByPlaceholderText("jordan@company.com"), "jordan@acme.io");
    const inputs = document.querySelectorAll('input[type="password"]');
    expect(inputs[0]).toBeTruthy();
    await user.type(inputs[0] as HTMLInputElement, "short");
    await user.click(screen.getByRole("button", { name: /Create Account/i }));
    expect(await screen.findByText(/at least 10 characters/i)).toBeInTheDocument();
  });

  it("renders RBAC roles matrix accurately", () => {
    wrap(<RolesPage />);
    expect(screen.getByText(/Roles & RBAC Permissions Matrix/i)).toBeInTheDocument();
    expect(screen.getByText(/Ask AI Assistant & Search/i)).toBeInTheDocument();
  });

  it("displays clicked citation metadata in Source Inspector", async () => {
    const user = userEvent.setup();
    useAppStore.getState().setInspectorCitation({
      id: "cit-1",
      document_id: "doc-1",
      document_version_id: "ver-1",
      chunk_id: "12345678-1234-1234-1234-1234567890ab",
      citation_index: 1,
      excerpt: "Full-time employees accrue 22 days of paid annual leave.",
      page_number: 2,
      section_ref: "Annual Leave Policy",
      rerank_score: 0.912,
      is_validated: true,
      document_title: "Acme Employee Handbook",
      file_extension: "pdf",
      version_number: 1,
    });
    wrap(<SourceInspector />);
    expect(screen.getByText("Acme Employee Handbook")).toBeInTheDocument();
    expect(screen.getByText("Page 2")).toBeInTheDocument();
    expect(screen.getByText(/22 days of paid annual leave/i)).toBeInTheDocument();
    await user.click(screen.getByLabelText("Close source inspector"));
    expect(useAppStore.getState().inspectorCitation).toBeNull();
    vi.restoreAllMocks();
  });
});
