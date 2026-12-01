/**
 * Golden Path E2E Test (MSW-based)
 *
 * Tests the core user journey by rendering page components directly
 * (bypassing React.lazy in App.tsx) with MSW-mocked API endpoints.
 *
 * Journey: Home -> Evidence -> Extract -> Claims -> Person
 */
import { describe, it, expect, beforeAll, afterEach, afterAll } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { server } from "./mocks/server";
import { store, seedTestData } from "./mocks/handlers";
import { TestProviders } from "./helpers";

// Direct page imports (bypass React.lazy)
import PipelineHome from "@/pages/PipelineHome";
import EvidenceSearch from "@/pages/EvidenceSearch";
import Claims from "@/pages/Claims";
import PersonList from "@/pages/PersonList";

// MSW lifecycle
beforeAll(() => server.listen({ onUnhandledRequest: "warn" }));
afterEach(() => {
  server.resetHandlers();
  seedTestData();
});
afterAll(() => server.close());
seedTestData();

// ---------------------------------------------------------------------------
// Test Suite
// ---------------------------------------------------------------------------

describe("Golden Path E2E", () => {
  it("Step 1: Home page shows pipeline stages and LLM provider", async () => {
    render(
      <TestProviders initialEntries={["/"]}>
        <PipelineHome />
      </TestProviders>,
    );

    await waitFor(() => {
      expect(screen.getByText("Memory Pipeline")).toBeInTheDocument();
    });

    await waitFor(() => {
      expect(
        screen.getAllByText("Evidence").length,
      ).toBeGreaterThanOrEqual(1);
      expect(screen.getAllByText("Claims").length).toBeGreaterThanOrEqual(1);
    });

    await waitFor(() => {
      expect(screen.getByText("Configured")).toBeInTheDocument();
    });

    await waitFor(() => {
      expect(
        screen.getByText("Model: gpt-4o-mini"),
      ).toBeInTheDocument();
    });
  });

  it("Step 2: Evidence page renders search UI", async () => {
    render(
      <TestProviders initialEntries={["/evidence"]}>
        <EvidenceSearch />
      </TestProviders>,
    );

    await waitFor(() => {
      expect(screen.getByText("Evidence Search")).toBeInTheDocument();
    });

    await waitFor(() => {
      expect(
        screen.getByPlaceholderText("Enter keywords..."),
      ).toBeInTheDocument();
    });
  });

  it("Step 3: Evidence browse mode shows data from MSW", async () => {
    const user = userEvent.setup();
    render(
      <TestProviders initialEntries={["/evidence"]}>
        <EvidenceSearch />
      </TestProviders>,
    );

    await waitFor(() => {
      expect(screen.getByText("Evidence Search")).toBeInTheDocument();
    });

    // Switch to Browse mode
    const browseButton = screen.getByRole("button", { name: /browse/i });
    await user.click(browseButton);

    // Browse mode should load evidence from the list endpoint
    await waitFor(() => {
      expect(
        screen.getByText(
          "Alice joined Acme Corp as a software engineer in January 2024.",
        ),
      ).toBeInTheDocument();
    });

    expect(screen.getAllByTitle("Delete evidence")[0]).toHaveClass(
      "h-[44px]",
      "w-[44px]",
      "sm:h-7",
      "sm:w-7",
    );
  });

  it("Step 4: Claims page shows seeded claims", async () => {
    render(
      <TestProviders initialEntries={["/claims"]}>
        <Claims />
      </TestProviders>,
    );

    await waitFor(() => {
      expect(screen.getByText("Claims")).toBeInTheDocument();
    });

    // Wait for claims data - "Showing 1-2 of 2" (with en-dash)
    await waitFor(() => {
      expect(
        screen.getByText((content) => content.includes("1") && content.includes("2 of 2")),
      ).toBeInTheDocument();
    });
  });

  it("Step 5: Mark a claim as incorrect via batch state mutation", async () => {
    const user = userEvent.setup();
    render(
      <TestProviders initialEntries={["/claims"]}>
        <Claims />
      </TestProviders>,
    );

    // Wait for claims to load
    await waitFor(() => {
      expect(
        screen.getByText((content) => content.includes("1") && content.includes("2 of 2")),
      ).toBeInTheDocument();
    });

    // Find the first claim row and click it to open detail
    // The claim text "Alice is a software engineer at Acme Corp." appears in the list
    const claimText = screen.getAllByText("Alice is a software engineer at Acme Corp.")[0];
    await user.click(claimText);

    // Wait for detail dialog to open
    await waitFor(() => {
      expect(screen.getByText("Claim Details")).toBeInTheDocument();
    });

    // Click "Mark as incorrect"
    await user.click(screen.getByText("Mark as incorrect"));

    // Verify the store was updated via the batch-update-state handler
    await waitFor(() => {
      const updated = store.claims.find((c) => c.id === "cl-001");
      expect(updated?.state).toBe("incorrect");
    });
  });

  it("Step 6: Person list shows seeded persons", async () => {
    render(
      <TestProviders initialEntries={["/persons"]}>
        <PersonList />
      </TestProviders>,
    );

    await waitFor(() => {
      expect(screen.getByText("Person List")).toBeInTheDocument();
    });

    await waitFor(() => {
      expect(screen.getByText("Alice")).toBeInTheDocument();
    });
  });

  it("keeps person actions reachable in the mobile table layout", async () => {
    render(
      <TestProviders initialEntries={["/persons"]}>
        <PersonList />
      </TestProviders>,
    );

    await waitFor(() => {
      expect(screen.getByText("Alice")).toBeInTheDocument();
    });

    expect(screen.getByRole("table")).toHaveClass("table-fixed", "sm:table-auto");
    expect(screen.getByRole("columnheader", { name: "Aliases" })).toHaveClass(
      "hidden",
      "sm:table-cell",
    );

    const aliceRow = screen.getByRole("row", { name: /Aliceperson:alice/ });
    expect(within(aliceRow).getByText(/\d+ Claims · \d+ Evidence/)).toHaveClass("sm:hidden");
    expect(within(aliceRow).getByRole("link", { name: "View" })).toHaveClass(
      "min-h-[44px]",
      "sm:min-h-0",
    );
  });

  it("Step 7: Full golden path journey (home -> evidence -> claims -> persons)", async () => {
    // 1. Render Home
    const { unmount: um1 } = render(
      <TestProviders initialEntries={["/"]}>
        <PipelineHome />
      </TestProviders>,
    );

    await waitFor(() => {
      expect(screen.getByText("Memory Pipeline")).toBeInTheDocument();
    });

    // 2. Navigate to Evidence
    um1();
    const { unmount: um2 } = render(
      <TestProviders initialEntries={["/evidence"]}>
        <EvidenceSearch />
      </TestProviders>,
    );

    await waitFor(() => {
      expect(screen.getByText("Evidence Search")).toBeInTheDocument();
    });

    // 3. Navigate to Claims
    um2();
    const { unmount: um3 } = render(
      <TestProviders initialEntries={["/claims"]}>
        <Claims />
      </TestProviders>,
    );

    await waitFor(() => {
      expect(
        screen.getByText((content) => content.includes("1") && content.includes("2 of 2")),
      ).toBeInTheDocument();
    });

    // 4. Navigate to Persons
    um3();
    render(
      <TestProviders initialEntries={["/persons"]}>
        <PersonList />
      </TestProviders>,
    );

    await waitFor(() => {
      expect(screen.getByText("Alice")).toBeInTheDocument();
    });
  });
});
