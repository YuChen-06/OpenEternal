import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { renderWithProviders } from "./helpers";

// ---------------------------------------------------------------------------
// Mock API
// ---------------------------------------------------------------------------

vi.mock("@/lib/api", () => ({
  api: {
    listClaims: vi.fn().mockResolvedValue({
      claims: [],
      total_count: 0,
      count: 0,
    }),
    claimStats: vi.fn().mockResolvedValue({
      total: 0,
      by_state: {},
      by_namespace: {},
      by_claim_type: {},
      top_entity_keys: [],
      confidence_distribution: { high: 0, medium: 0, low: 0 },
      by_memory_level: {},
    }),
    listClaimEntities: vi.fn().mockResolvedValue({ entities: [] }),
  },
}));

// ---------------------------------------------------------------------------
// Dynamic import (after mocks are set up)
// ---------------------------------------------------------------------------

let Claims: React.ComponentType;

beforeEach(async () => {
  vi.clearAllMocks();
  const mod = await import("../pages/Claims");
  Claims = mod.default;
});

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("Claims page", () => {
  it("renders page title", async () => {
    renderWithProviders(<Claims />, { initialEntries: ["/claims"] });
    await waitFor(() => {
      expect(screen.getByText("Claims")).toBeInTheDocument();
    });
  });

  it("renders empty state when no claims", async () => {
    renderWithProviders(<Claims />, { initialEntries: ["/claims"] });
    await waitFor(() => {
      expect(screen.getByText(/No matching claims/)).toBeInTheDocument();
    });
  });

  it("renders claim list when data loaded", async () => {
    const { api } = await import("@/lib/api");
    (api.listClaims as ReturnType<typeof vi.fn>).mockResolvedValueOnce({
      claims: [
        {
          id: "c1",
          entity_key: "Alice",
          content: "Alice likes hiking",
          claim_type: "preference",
          confidence: 0.95,
          state: "active",
          memory_level: "short_term",
          evidence_ids: [],
          created_at: "2025-01-15T10:00:00Z",
        },
        {
          id: "c2",
          entity_key: "Bob",
          content: "Bob is a software engineer",
          claim_type: "fact",
          confidence: 0.88,
          state: "active",
          memory_level: "long_term",
          evidence_ids: [],
          created_at: "2025-01-16T12:00:00Z",
        },
      ],
      total_count: 2,
      count: 2,
    });

    renderWithProviders(<Claims />, { initialEntries: ["/claims"] });

    await waitFor(() => {
      expect(screen.getByText("Alice likes hiking")).toBeInTheDocument();
    });
    expect(screen.getByText("Bob is a software engineer")).toBeInTheDocument();
  });

  it("shows filter controls", async () => {
    renderWithProviders(<Claims />, { initialEntries: ["/claims"] });
    await waitFor(() => {
      expect(screen.getByText("Claims")).toBeInTheDocument();
    });
    // Filter section renders state, type, entity, memory level, and page size labels
    expect(screen.getByText("State")).toBeInTheDocument();
    expect(screen.getByText("Type")).toBeInTheDocument();
  });

  it("shows total count of 0 for empty results", async () => {
    renderWithProviders(<Claims />, { initialEntries: ["/claims"] });
    await waitFor(() => {
      expect(screen.getByText("0 claims total")).toBeInTheDocument();
    });
  });

  it("shows view mode toggle buttons", async () => {
    renderWithProviders(<Claims />, { initialEntries: ["/claims"] });
    await waitFor(() => {
      expect(screen.getByText("Claims")).toBeInTheDocument();
    });
    expect(screen.getByLabelText("List view")).toBeInTheDocument();
    expect(screen.getByLabelText("Table view")).toBeInTheDocument();
    expect(screen.getByLabelText("Card view")).toBeInTheDocument();
  });

  it("advances to the next page by one full page size", async () => {
    const { api } = await import("@/lib/api");
    const claims = Array.from({ length: 60 }, (_, index) => ({
      id: `c-${index + 1}`,
      entity_key: "person:alice",
      content: `Claim ${index + 1}`,
      claim_type: "fact",
      confidence: 0.9,
      state: "working",
      memory_level: "working",
      evidence_ids: [],
      created_at: "2025-01-15T10:00:00Z",
    }));

    (api.listClaims as ReturnType<typeof vi.fn>).mockImplementation(
      ({ limit = 50, offset = 0 } = {}) =>
        Promise.resolve({
          claims: claims.slice(offset, offset + limit),
          total_count: claims.length,
          count: Math.min(limit, claims.length - offset),
        }),
    );

    renderWithProviders(<Claims />, { initialEntries: ["/claims"] });

    await screen.findByText("Claim 1");
    fireEvent.click(screen.getByRole("button", { name: "Next page" }));

    await waitFor(() => {
      expect(api.listClaims).toHaveBeenLastCalledWith(
        expect.objectContaining({ limit: 50, offset: 50 }),
      );
    });
    expect(await screen.findByText("Claim 51")).toBeInTheDocument();
    expect(screen.getByText("Page 2 of 2")).toBeInTheDocument();
  });
});
