import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { LocaleContext } from "@/lib/i18n";
import QueryPage from "../pages/QueryPage";

vi.mock("../lib/api", () => ({
  api: {
    listPersons: vi.fn().mockResolvedValue({ persons: [] }),
    searchClaims: vi.fn().mockResolvedValue({ claims: [] }),
    searchEvidence: vi.fn().mockResolvedValue({ results: [] }),
  },
}));

function renderQuery() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });

  return render(
    <MemoryRouter initialEntries={["/query?q=Alice&tab=all"]}>
      <LocaleContext.Provider value={{ locale: "en", setLocale: () => {} }}>
        <QueryClientProvider client={queryClient}>
          <QueryPage />
        </QueryClientProvider>
      </LocaleContext.Provider>
    </MemoryRouter>,
  );
}

describe("QueryPage", () => {
  it("uses a two-column mobile tab layout that keeps every result tab reachable", async () => {
    renderQuery();

    const evidenceTab = await screen.findByRole("button", { name: /Evidence/ });
    const tabBar = evidenceTab.parentElement;

    expect(tabBar).toHaveClass("grid", "grid-cols-2", "sm:flex");
    expect(evidenceTab).toHaveClass(
      "min-w-0",
      "min-h-[44px]",
      "justify-center",
      "sm:min-h-0",
      "sm:justify-start",
    );
  });
});
