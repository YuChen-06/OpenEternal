import { describe, it, expect, vi, beforeEach } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import { renderWithProviders } from "./helpers";

// ---------------------------------------------------------------------------
// Mock API
// ---------------------------------------------------------------------------

vi.mock("@/lib/api", () => ({
  api: {
    listConversations: vi.fn().mockResolvedValue({ conversations: [] }),
  },
}));

// ---------------------------------------------------------------------------
// Dynamic import (after mocks are set up)
// ---------------------------------------------------------------------------

let Extract: React.ComponentType;

beforeEach(async () => {
  vi.clearAllMocks();
  const mod = await import("../pages/Extract");
  Extract = mod.default;
});

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("Extract page", () => {
  it("renders page title", async () => {
    renderWithProviders(<Extract />, { initialEntries: ["/extract"] });
    await waitFor(() => {
      expect(screen.getByText("Extract")).toBeInTheDocument();
    });
  });

  it("renders config card title", async () => {
    renderWithProviders(<Extract />, { initialEntries: ["/extract"] });
    await waitFor(() => {
      expect(screen.getByText("Extraction Config")).toBeInTheDocument();
    });
  });

  it("shows run extraction button", async () => {
    renderWithProviders(<Extract />, { initialEntries: ["/extract"] });
    await waitFor(() => {
      expect(screen.getByText("Run Extraction")).toBeInTheDocument();
    });
  });

  it("shows preview button", async () => {
    renderWithProviders(<Extract />, { initialEntries: ["/extract"] });
    await waitFor(() => {
      expect(screen.getByText("Preview")).toBeInTheDocument();
    });
  });

  it("shows advanced settings toggle", async () => {
    renderWithProviders(<Extract />, { initialEntries: ["/extract"] });
    await waitFor(() => {
      expect(screen.getByText("Advanced Settings")).toBeInTheDocument();
    });
  });

  it("renders limit input", async () => {
    renderWithProviders(<Extract />, { initialEntries: ["/extract"] });
    await waitFor(() => {
      expect(screen.getByText("Extraction Config")).toBeInTheDocument();
    });
    expect(screen.getByLabelText(/Limit/)).toBeInTheDocument();
  });

  it("renders source type selector", async () => {
    renderWithProviders(<Extract />, { initialEntries: ["/extract"] });
    await waitFor(() => {
      expect(screen.getByText("Extraction Config")).toBeInTheDocument();
    });
    expect(screen.getByLabelText(/Source Type/)).toBeInTheDocument();
  });
});
