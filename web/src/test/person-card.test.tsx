import { describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";
import { renderWithProviders } from "./helpers";
import PersonCard from "../pages/PersonCard";

vi.mock("@/lib/api", () => ({
  api: {
    getPersonCard: vi.fn().mockResolvedValue({
      success: true,
      display_name: "Alice",
      aliases: [],
      claim_count: 1,
      evidence_count: 1,
      claims: [
        {
          id: "claim-1",
          entity_key: "person:alice",
          content: "Alice likes coffee",
          claim_type: "preference",
          confidence: 0.9,
          state: "working",
          memory_level: "working",
          evidence_ids: [],
          created_at: "2025-01-15T10:00:00Z",
        },
      ],
      evidences: [],
      timeline: [],
      category_suggestions: [],
    }),
  },
}));

describe("PersonCard accessibility", () => {
  it("associates claim filters with accessible labels", async () => {
    renderWithProviders(
      <Routes>
        <Route path="/person/:name" element={<PersonCard />} />
      </Routes>,
      { initialEntries: ["/person/Alice"] },
    );

    expect(await screen.findByText("Alice likes coffee")).toBeInTheDocument();
    expect(screen.getByLabelText("Type")).toBeInTheDocument();
    expect(screen.getByLabelText("Confidence minimum")).toBeInTheDocument();
    expect(screen.getByLabelText("Confidence maximum")).toBeInTheDocument();
    expect(screen.getByLabelText("Memory Level")).toBeInTheDocument();

    const filters = screen.getByTestId("person-claim-filters");
    expect(filters).toHaveClass("items-stretch", "sm:items-end");
    expect(screen.getByLabelText("Type")).toHaveClass("w-full", "sm:w-[140px]");
    expect(screen.getByLabelText("Memory Level")).toHaveClass("w-full", "sm:w-[140px]");
    expect(screen.getByLabelText("Confidence minimum")).toHaveClass("flex-1", "sm:w-16");
  });
});
