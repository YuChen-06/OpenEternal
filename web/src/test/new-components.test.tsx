import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { LocaleContext } from "@/lib/i18n";

// ---------------------------------------------------------------------------
// Mock API
// ---------------------------------------------------------------------------

vi.mock("@/lib/api", () => ({
  api: {
    listClaims: vi.fn().mockResolvedValue({ claims: [], total: 0 }),
    claimAudit: vi.fn().mockResolvedValue({ flagged_summary: { total_flagged: 0 } }),
    updateClaimState: vi.fn().mockResolvedValue({ success: true }),
    batchUpdateClaimState: vi.fn().mockResolvedValue({ success: true }),
    evidenceBatch: vi.fn().mockResolvedValue({ evidence: [], found: 0 }),
    dbDoctor: vi.fn().mockResolvedValue({
      success: true,
      ok: true,
      schema_version: 5,
      counts: { evidence: 100, claims: 50 },
      warnings: [],
      consistency: { orphan_claims_count: 0, broken_refs_count: 0 },
      person_coverage: { coverage_pct: 75.0 },
    }),
    uploadFile: vi.fn().mockResolvedValue({ success: true, path: "/tmp/test.txt", filename: "test.txt" }),
    ingestFile: vi.fn().mockResolvedValue({ success: true }),
  },
}));

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: false, staleTime: Infinity } },
});

const TestProviders = ({ children }: { children: React.ReactNode }) => (
  <QueryClientProvider client={queryClient}>
    <MemoryRouter>
      <LocaleContext.Provider value={{ locale: "en", setLocale: () => {} }}>
        {children}
      </LocaleContext.Provider>
    </MemoryRouter>
  </QueryClientProvider>
);

function renderWithProviders(ui: React.ReactNode) {
  return render(<TestProviders>{ui}</TestProviders>);
}

// ---------------------------------------------------------------------------
// DoctorHealthPanel
// ---------------------------------------------------------------------------

describe("DoctorHealthPanel", () => {
  it("shows loading state initially", async () => {
    const { DoctorHealthPanel } = await import("@/components/DoctorHealthPanel");
    renderWithProviders(<DoctorHealthPanel />);
    expect(screen.getByText("Database Health")).toBeInTheDocument();
  });

  it("renders health data after load", async () => {
    const { DoctorHealthPanel } = await import("@/components/DoctorHealthPanel");
    renderWithProviders(<DoctorHealthPanel />);
    // Wait for data to load
    expect(await screen.findByText("Healthy")).toBeInTheDocument();
    expect(screen.getByText("100")).toBeInTheDocument(); // evidence count
    expect(screen.getByText("50")).toBeInTheDocument(); // claims count
  });
});

// ---------------------------------------------------------------------------
// ClaimReviewQueue
// ---------------------------------------------------------------------------

describe("ClaimReviewQueue", () => {
  it("shows empty state when no flagged claims", async () => {
    const { ClaimReviewQueue } = await import("@/components/ClaimReviewQueue");
    renderWithProviders(<ClaimReviewQueue />);
    expect(await screen.findByText("No flagged claims to review")).toBeInTheDocument();
  });

  it("renders title and badge", async () => {
    const { ClaimReviewQueue } = await import("@/components/ClaimReviewQueue");
    renderWithProviders(<ClaimReviewQueue />);
    expect(await screen.findByText("Claim Review Queue")).toBeInTheDocument();
  });
});

// ---------------------------------------------------------------------------
// EvidenceIngestionPanel
// ---------------------------------------------------------------------------

describe("EvidenceIngestionPanel", () => {
  it("renders upload section", async () => {
    const { EvidenceIngestionPanel } = await import("@/components/EvidenceIngestionPanel");
    renderWithProviders(<EvidenceIngestionPanel />);
    expect(screen.getByText("Import Evidence")).toBeInTheDocument();
    // "Upload File" appears in both the tab button and the label
    expect(screen.getAllByText(/Upload File/).length).toBeGreaterThan(0);
  });

  it("renders CLI instructions", async () => {
    const { EvidenceIngestionPanel } = await import("@/components/EvidenceIngestionPanel");
    renderWithProviders(<EvidenceIngestionPanel />);
    expect(screen.getByText("CLI Import")).toBeInTheDocument();
    expect(screen.getAllByText(/openeternal ingest/).length).toBeGreaterThan(0);
  });

  it("has multi-file input", async () => {
    const { EvidenceIngestionPanel } = await import("@/components/EvidenceIngestionPanel");
    renderWithProviders(<EvidenceIngestionPanel />);
    // File input is present in the DOM (may be hidden when in text mode)
    const input = document.querySelector('input[type="file"]');
    expect(input).toBeInTheDocument();
  });
});
