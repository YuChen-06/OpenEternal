import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { LocaleContext } from "@/lib/i18n";
import Chat from "../pages/Chat";
import ChatInput from "../components/ChatInput";
import { api } from "../lib/api";

// ---------------------------------------------------------------------------
// Mock matchMedia
// ---------------------------------------------------------------------------

beforeEach(() => {
  Object.defineProperty(window, "innerWidth", {
    configurable: true,
    writable: true,
    value: 1024,
  });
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
    listConversations: vi.fn().mockResolvedValue({ conversations: [] }),
    getConversation: vi.fn().mockResolvedValue({ conversation: null, messages: [] }),
    createConversation: vi.fn().mockResolvedValue({ id: "new-1" }),
  },
  sendMessageStream: vi.fn(),
}));

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

const TestProviders = ({
  children,
  initialEntries = ["/"],
}: {
  children: React.ReactNode;
  initialEntries?: string[];
}) => {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return (
    <MemoryRouter initialEntries={initialEntries}>
      <LocaleContext.Provider value={{ locale: "en", setLocale: () => {} }}>
        <QueryClientProvider client={queryClient}>
          {children}
        </QueryClientProvider>
      </LocaleContext.Provider>
    </MemoryRouter>
  );
};

function renderChat() {
  return render(
    <TestProviders>
      <Chat />
    </TestProviders>,
  );
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("Chat", () => {
  it("renders welcome state when no conversation selected", () => {
    renderChat();
    expect(screen.getByText(/Welcome to OpenEternal/)).toBeInTheDocument();
  });

  it("shows new conversation button", () => {
    renderChat();
    expect(screen.getByText(/New Conversation/)).toBeInTheDocument();
  });

  it("uses drawer layout at tablet width to preserve Chat content", async () => {
    window.innerWidth = 768;
    vi.mocked(api.getConversation).mockResolvedValueOnce({
      success: true,
      conversation: {
        id: "tablet-chat",
        title: "Tablet chat",
        person_key: null,
        memory_mode: "manual",
        is_pinned: false,
        created_at: "2026-01-01T00:00:00Z",
        updated_at: "2026-01-01T00:00:00Z",
      },
      messages: [],
    });

    render(
      <TestProviders initialEntries={["/chat/tablet-chat"]}>
        <Routes>
          <Route path="/chat/:id" element={<Chat />} />
        </Routes>
      </TestProviders>,
    );

    await screen.findByRole("button", { name: /Chat Settings/ });
    expect(screen.queryByRole("complementary", { name: "Conversations" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Expand sidebar/ })).toBeInTheDocument();
  });

  it("keeps ChatInput editor shrinkable beside mobile controls", () => {
    render(
      <TestProviders>
        <ChatInput onSend={vi.fn()} />
      </TestProviders>,
    );

    const textarea = screen.getByRole("textbox", { name: /Message input/ });
    const sendButton = screen.getByRole("button", { name: /Send/ });

    expect(textarea.parentElement).toHaveClass("min-w-0");
    expect(sendButton.parentElement).toHaveClass("min-w-0");
  });

  it("keeps chat settings action touch-safe on mobile", async () => {
    vi.mocked(api.getConversation).mockResolvedValueOnce({
      success: true,
      conversation: {
        id: "demo-1",
        title: "Demo conversation",
        person_key: null,
        memory_mode: "manual",
        is_pinned: false,
        created_at: "2026-01-01T00:00:00Z",
        updated_at: "2026-01-01T00:00:00Z",
      },
      messages: [],
    });

    render(
      <TestProviders initialEntries={["/chat/demo-1"]}>
        <Routes>
          <Route path="/chat/:id" element={<Chat />} />
        </Routes>
      </TestProviders>,
    );

    const settings = await screen.findByRole("button", { name: /Chat Settings/ });
    expect(settings).toHaveClass("min-h-[44px]", "min-w-[44px]", "lg:min-h-0", "lg:min-w-0");
    expect(settings.parentElement).toHaveClass("w-full", "lg:w-auto");
    expect(settings.parentElement?.parentElement).toHaveClass("flex-wrap", "lg:flex-nowrap");

    fireEvent.click(settings);
    expect(screen.getByRole("button", { name: /Reset to defaults/ })).toHaveClass(
      "min-h-[44px]",
      "min-w-[44px]",
    );
    expect(screen.getByRole("button", { name: /Close/ })).toHaveClass(
      "min-h-[44px]",
      "min-w-[44px]",
      "lg:min-h-0",
      "lg:min-w-0",
    );

    expect(screen.getByRole("button", { name: "Server default" })).toHaveClass(
      "min-h-[44px]",
      "lg:min-h-0",
    );
    expect(screen.getByRole("spinbutton", { name: /Max Tokens/ })).toHaveClass(
      "min-h-[44px]",
      "lg:min-h-0",
    );
    expect(screen.getByRole("slider", { name: /Temperature/ })).toHaveClass(
      "min-h-[44px]",
      "lg:min-h-0",
    );

    fireEvent.click(screen.getByRole("button", { name: "Server default" }));
    expect(screen.getByRole("textbox", { name: /Search models/ })).toHaveClass(
      "min-h-[44px]",
      "lg:min-h-0",
    );
    expect(screen.getByRole("button", { name: /DeepSeek Chat/ })).toHaveClass(
      "min-h-[44px]",
      "lg:min-h-0",
    );
  });
});
