import { describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { LocaleContext } from "@/lib/i18n";
import PipelineStageCard from "@/components/PipelineStageCard";
import type { PipelineStage } from "@/components/PipelineStageCard";
import { FileSearch, BrainCircuit, Layers, Moon } from "lucide-react";

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: false,
    },
  },
});

const TestProviders = ({ children }: { children: React.ReactNode }) => (
  <MemoryRouter>
    <QueryClientProvider client={queryClient}>
      <LocaleContext.Provider value={{ locale: "en", setLocale: () => {} }}>
        {children}
      </LocaleContext.Provider>
    </QueryClientProvider>
  </MemoryRouter>
);

function renderWithProviders(ui: React.ReactNode) {
  return render(<TestProviders>{ui}</TestProviders>);
}

// ---------------------------------------------------------------------------
// Fixtures
// ---------------------------------------------------------------------------

const evidenceStage: PipelineStage = {
  id: "evidence",
  titleKey: "pipeline.evidence",
  icon: FileSearch,
  route: "/evidence",
  color: "text-emerald-600",
  bgColor: "bg-emerald-50",
  borderColor: "border-emerald-200",
  ctaKey: "nav.evidence",
  emptyHintKey: "pipeline.evidence.empty",
};

const claimsStage: PipelineStage = {
  id: "claims",
  titleKey: "pipeline.claims",
  icon: BrainCircuit,
  route: "/claims",
  color: "text-blue-600",
  bgColor: "bg-blue-50",
  borderColor: "border-blue-200",
  ctaKey: "nav.extract",
  emptyHintKey: "pipeline.claims.empty",
};

const memoriesStage: PipelineStage = {
  id: "memories",
  titleKey: "pipeline.memories",
  icon: Layers,
  route: "/claims",
  color: "text-violet-600",
  bgColor: "bg-violet-50",
  borderColor: "border-violet-200",
  ctaKey: "pipeline.memories.cta",
  emptyHintKey: "pipeline.memories.empty",
};

const dreamsStage: PipelineStage = {
  id: "dreams",
  titleKey: "pipeline.dreams",
  icon: Moon,
  route: "/settings",
  color: "text-amber-600",
  bgColor: "bg-amber-50",
  borderColor: "border-amber-200",
  ctaKey: "settings.dream.title",
  emptyHintKey: "pipeline.dreams.empty",
};

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("PipelineStageCard", () => {
  it("renders localized title from titleKey", () => {
    renderWithProviders(
      <PipelineStageCard
        stage={evidenceStage}
        count={100}
        isLoading={false}
        isLast={false}
      />
    );
    // Evidence appears in title and CTA link
    expect(screen.getAllByText("Evidence").length).toBeGreaterThanOrEqual(1);
  });

  it("renders count as formatted number", () => {
    renderWithProviders(
      <PipelineStageCard
        stage={evidenceStage}
        count={1234}
        isLoading={false}
        isLast={false}
      />
    );
    expect(screen.getByText("1,234")).toBeInTheDocument();
  });

  it("renders loading spinner when isLoading is true", () => {
    renderWithProviders(
      <PipelineStageCard
        stage={evidenceStage}
        count={null}
        isLoading={true}
        isLast={false}
      />
    );
    expect(screen.getByRole("status")).toBeInTheDocument();
  });

  it("renders empty hint when count is 0", () => {
    renderWithProviders(
      <PipelineStageCard
        stage={evidenceStage}
        count={0}
        isLoading={false}
        isLast={false}
      />
    );
    expect(screen.getByText("No evidence yet")).toBeInTheDocument();
  });

  it("renders subtext when provided", () => {
    renderWithProviders(
      <PipelineStageCard
        stage={dreamsStage}
        count={null}
        subtext="Last: 2d ago"
        isLoading={false}
        isLast={false}
      />
    );
    // Subtext appears (Dreams also appears in title)
    expect(screen.getAllByText("Last: 2d ago").length).toBeGreaterThanOrEqual(1);
  });

  it("renders link to correct route", () => {
    renderWithProviders(
      <PipelineStageCard
        stage={evidenceStage}
        count={10}
        isLoading={false}
        isLast={false}
      />
    );
    const link = screen.getByRole("link");
    expect(link).toHaveAttribute("href", "/evidence");
  });

  it("renders arrow connector when not last", () => {
    const { container } = renderWithProviders(
      <PipelineStageCard
        stage={evidenceStage}
        count={10}
        isLoading={false}
        isLast={false}
      />
    );
    // Arrow connector is in a div with hidden sm:flex items-center px-1
    const connectorDiv = container.querySelector(".sm\\:flex.items-center.px-1");
    expect(connectorDiv).toBeInTheDocument();
  });

  it("does not render arrow connector when last", () => {
    const { container } = renderWithProviders(
      <PipelineStageCard
        stage={evidenceStage}
        count={10}
        isLoading={false}
        isLast={true}
      />
    );
    // Arrow connector div should not be present
    const connectorDiv = container.querySelector(".sm\\:flex.items-center.px-1");
    expect(connectorDiv).not.toBeInTheDocument();
  });

  it("renders all stage titles correctly", () => {
    renderWithProviders(
      <>
        <PipelineStageCard stage={evidenceStage} count={1} isLoading={false} isLast={false} />
        <PipelineStageCard stage={claimsStage} count={2} isLoading={false} isLast={false} />
        <PipelineStageCard stage={memoriesStage} count={3} isLoading={false} isLast={false} />
        <PipelineStageCard stage={dreamsStage} count={null} isLoading={false} isLast={true} />
      </>
    );
    // Each stage title appears (Evidence also appears in CTA)
    expect(screen.getAllByText("Evidence").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("Claims").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("Memories").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("Dreams").length).toBeGreaterThanOrEqual(1);
  });
});
