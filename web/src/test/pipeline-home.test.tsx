import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { LocaleContext } from "@/lib/i18n";

// ---------------------------------------------------------------------------
// Mock API
// ---------------------------------------------------------------------------

vi.mock("@/lib/api", () => ({
  api: {
    dbStatus: vi.fn(),
    claimStats: vi.fn(),
    dbDashboard: vi.fn(),
    llmHealth: vi.fn(),
  },
}));

import { api } from "@/lib/api";
const mockApi = vi.mocked(api);

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
      },
    },
  });
}

function renderWithProviders(ui: React.ReactNode) {
  const queryClient = createQueryClient();
  return render(
    <MemoryRouter>
      <QueryClientProvider client={queryClient}>
        <LocaleContext.Provider value={{ locale: "en", setLocale: () => {} }}>
          {ui}
        </LocaleContext.Provider>
      </QueryClientProvider>
    </MemoryRouter>
  );
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("PipelineHome", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockApi.dbStatus.mockResolvedValue({
      success: true,
      database: true,
      evidence_count: 0,
      claim_count: 0,
      person_count: 0,
      relation_count: 0,
      coverage_pct: 0,
      table_sizes: {},
      last_extraction: null,
      recent_errors_24h: 0,
      db_file_size_bytes: null,
    });
    mockApi.claimStats.mockResolvedValue({
      success: true,
      total: 0,
      by_state: {},
      by_namespace: {},
      by_claim_type: {},
      top_entity_keys: [],
      confidence_distribution: { high: 0, medium: 0, low: 0 },
      by_memory_level: {},
    });
    mockApi.dbDashboard.mockResolvedValue({
      success: true,
      quality: {
        total_claims: 0,
        avg_confidence: 0,
        claim_type_distribution: {},
        confidence_distribution: { high: 0, medium: 0, low: 0 },
      },
      activity: {
        last_extraction: null,
        last_evidence: null,
        last_dream: null,
        recent_errors_24h: 0,
        total_evidence: 0,
      },
    });
    mockApi.llmHealth.mockResolvedValue({
      configured: true,
      provider: "test",
      model: "test-model",
      message: "Provider configured",
    });
  });

  it("renders without crashing", async () => {
    const PipelineHome = (await import("@/pages/PipelineHome")).default;
    renderWithProviders(<PipelineHome />);
    await waitFor(() => {
      expect(screen.getByText("Memory Pipeline")).toBeInTheDocument();
    });
  });

  it("renders empty pipeline hint when no evidence or claims", async () => {
    const PipelineHome = (await import("@/pages/PipelineHome")).default;
    renderWithProviders(<PipelineHome />);
    await waitFor(() => {
      expect(screen.getByText("Build Your Memory System")).toBeInTheDocument();
      // "Extract Claims" appears in both the empty hint and Quick Actions
      expect(screen.getAllByText(/Extract Claims/).length).toBeGreaterThan(0);
      expect(screen.getByText("Review Claims")).toBeInTheDocument();
      expect(screen.getByRole("link", { name: /Explore Graph/ })).toHaveAttribute(
        "href",
        "/graph",
      );
    });
  });

  it("renders pipeline stages when data exists", async () => {
    mockApi.dbStatus.mockResolvedValue({
      success: true,
      database: true,
      evidence_count: 10,
      claim_count: 5,
      person_count: 2,
      relation_count: 3,
      coverage_pct: 50,
      table_sizes: {},
      last_extraction: null,
      recent_errors_24h: 0,
      db_file_size_bytes: null,
    });
    const PipelineHome = (await import("@/pages/PipelineHome")).default;
    renderWithProviders(<PipelineHome />);
    await waitFor(() => {
      expect(screen.getAllByText("Evidence").length).toBeGreaterThanOrEqual(1);
      expect(screen.getAllByText("Claims").length).toBeGreaterThanOrEqual(1);
    });
  });
});
