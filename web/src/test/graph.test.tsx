import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { LocaleContext } from "@/lib/i18n";
import Graph from "../pages/Graph";

// ---------------------------------------------------------------------------
// Mock matchMedia
// ---------------------------------------------------------------------------

beforeEach(() => {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
});

// ---------------------------------------------------------------------------
// Mock API
// ---------------------------------------------------------------------------

vi.mock("../lib/api", () => ({
  api: {
    listClaims: vi.fn().mockResolvedValue({
      claims: [
        {
          id: "claim-1",
          claim_type: "fact",
          entity_key: "person:alice",
          content: "Alice works in product",
          confidence: 0.9,
        },
      ],
    }),
    graphNeighbors: vi.fn().mockResolvedValue({
      relation_count: 1,
      conflict_count: 0,
      relations: [{ id: "relation-1", source: "claim-1", target: "claim-2", type: "RELATED_TO", confidence: 0.9 }],
      conflicts: [],
    }),
    claimsBatch: vi.fn().mockResolvedValue({
      claims: [
        {
          id: "claim-1",
          claim_type: "fact",
          entity_key: "person:alice",
          content: "Alice works in product",
          confidence: 0.9,
        },
        {
          id: "claim-2",
          claim_type: "fact",
          entity_key: "person:charlie",
          content: "Charlie is Alice's partner",
          confidence: 0.8,
        },
      ],
    }),
    graphStats: vi.fn().mockResolvedValue({ total_claims: 0, total_relations: 0 }),
  },
}));

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

const TestProviders = ({ children }: { children: React.ReactNode }) => {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return (
    <MemoryRouter>
      <LocaleContext.Provider value={{ locale: "en", setLocale: () => {} }}>
        <QueryClientProvider client={queryClient}>
          {children}
        </QueryClientProvider>
      </LocaleContext.Provider>
    </MemoryRouter>
  );
};

function renderGraph() {
  return render(
    <TestProviders>
      <Graph />
    </TestProviders>,
  );
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("Graph", () => {
  it("renders graph page title", () => {
    renderGraph();
    expect(screen.getAllByText(/Graph Browser/).length).toBeGreaterThanOrEqual(1);
  });

  it("shows search input", () => {
    renderGraph();
    expect(screen.getByPlaceholderText(/Enter keywords/)).toBeInTheDocument();
  });

  it("shows filter controls", () => {
    renderGraph();
    expect(screen.getByText(/Relation Types/)).toBeInTheDocument();
  });

  it("uses a stacked mobile layout with a usable graph canvas", () => {
    renderGraph();

    expect(screen.getByTestId("graph-layout")).toHaveClass("flex-col", "lg:flex-row");
    expect(screen.getByTestId("graph-sidebar")).toHaveClass("w-full", "lg:w-72");
    expect(screen.getByTestId("graph-canvas")).toHaveClass(
      "h-[28rem]",
      "w-full",
      "flex-none",
      "lg:h-auto",
      "lg:w-auto",
      "lg:flex-1",
      "lg:min-h-0",
    );
  });

  it("keeps graph zoom controls reachable on mobile and compact on desktop", async () => {
    const user = userEvent.setup();
    renderGraph();

    const search = screen.getByPlaceholderText(/Enter keywords/);
    await user.type(search, "person:alice");
    await user.click(await screen.findByRole("button", { name: /Select claim: person:alice/ }));

    const zoomIn = await screen.findByRole("button", { name: "Zoom in" });
    expect(zoomIn).toHaveClass("h-[44px]", "w-[44px]", "sm:h-8", "sm:w-8");
    expect(screen.getByRole("button", { name: "Zoom out" })).toHaveClass("h-[44px]", "w-[44px]");
    expect(screen.getByRole("button", { name: "Fit view" })).toHaveClass("h-[44px]", "w-[44px]");
  });
});
