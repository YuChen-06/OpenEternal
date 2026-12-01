import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { LocaleContext } from "@/lib/i18n";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { ChatSidebarSheet } from "@/components/ChatSidebar";

function renderSheet() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });

  return render(
    <MemoryRouter>
      <QueryClientProvider client={queryClient}>
        <LocaleContext.Provider value={{ locale: "en", setLocale: vi.fn() }}>
          <ChatSidebarSheet
            open
            onOpenChange={vi.fn()}
            onNew={vi.fn()}
            conversations={[]}
            loading={false}
          />
        </LocaleContext.Provider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

describe("ChatSidebarSheet", () => {
  it("reserves close-button space and exposes mobile-safe touch targets", () => {
    renderSheet();

    const content = document.querySelector('[data-slot="sheet-content"]');
    expect(content).toHaveClass("pr-14");

    const newButton = screen.getByRole("button", { name: "New Conversation" });
    expect(newButton).toHaveClass("min-h-[44px]", "min-w-[44px]");

    const closeButton = screen.getByRole("button", { name: "Close" });
    expect(closeButton).toHaveClass("min-h-[44px]", "min-w-[44px]");
  });
});
