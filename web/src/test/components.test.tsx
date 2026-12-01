import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { LocaleContext } from "@/lib/i18n";
import type { ChatMessage as ChatMessageType, Claim, Evidence } from "@/lib/types";

import ChatMessage from "@/components/ChatMessage";
import ClaimList from "@/components/ClaimList";
import EvidenceCard from "@/components/EvidenceCard";
import EvidenceTraceBadge from "@/components/EvidenceTraceBadge";
import EmptyState from "@/components/EmptyState";
import Spinner from "@/components/Spinner";
import ErrorBanner from "@/components/ErrorBanner";

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

const TestProviders = ({ children }: { children: React.ReactNode }) => (
  <MemoryRouter>
    <LocaleContext.Provider value={{ locale: "en", setLocale: () => {} }}>
      {children}
    </LocaleContext.Provider>
  </MemoryRouter>
);

function renderWithProviders(ui: React.ReactNode) {
  return render(<TestProviders>{ui}</TestProviders>);
}

// ---------------------------------------------------------------------------
// Fixtures
// ---------------------------------------------------------------------------

const userMessage: ChatMessageType = {
  id: "msg-1",
  conversation_id: "conv-1",
  role: "user",
  content: "Hello, world!",
  tool_calls: null,
  tool_call_id: null,
  metadata: {},
  created_at: "2026-05-30T10:00:00Z",
};

const assistantMessage: ChatMessageType = {
  id: "msg-2",
  conversation_id: "conv-1",
  role: "assistant",
  content: "I am an AI assistant.",
  tool_calls: null,
  tool_call_id: null,
  metadata: {},
  created_at: "2026-05-30T10:01:00Z",
};

const sampleClaim: Claim = {
  id: "claim-1",
  claim_type: "fact",
  entity_key: "person:alice",
  content: "Alice lives in Beijing.",
  confidence: 0.92,
  state: "active",
  memory_level: "L1",
  created_at: "2026-05-30T10:00:00Z",
};

const sampleEvidence: Evidence = {
  id: "ev-1",
  content: "Alice told me she moved to Beijing last year.",
  type: "chat",
  source: "wechat:chatid123:msg456",
  created_at: "2026-05-30T10:00:00Z",
  score: 0.87,
  person_key: "person:alice",
};

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("ChatMessage", () => {
  it("renders user message with correct role label", () => {
    renderWithProviders(<ChatMessage message={userMessage} />);
    expect(screen.getByText("Hello, world!")).toBeInTheDocument();
    expect(screen.getByText("You")).toBeInTheDocument();
  });

  it("renders assistant message with correct role label", () => {
    renderWithProviders(<ChatMessage message={assistantMessage} />);
    expect(screen.getByText("I am an AI assistant.")).toBeInTheDocument();
    expect(screen.getByText("AI")).toBeInTheDocument();
  });

  it("returns null for tool role messages", () => {
    const toolMessage: ChatMessageType = {
      ...userMessage,
      role: "tool",
    };
    const { container } = renderWithProviders(
      <ChatMessage message={toolMessage} />,
    );
    expect(container.innerHTML).toBe("");
  });
});

describe("ClaimList", () => {
  it("renders a list of claims", () => {
    renderWithProviders(<ClaimList claims={[sampleClaim]} />);
    expect(screen.getByText("Alice lives in Beijing.")).toBeInTheDocument();
    expect(screen.getByText("fact")).toBeInTheDocument();
    expect(screen.getByText("person:alice")).toBeInTheDocument();
    expect(screen.getByText("92%")).toBeInTheDocument();
  });

  it("renders empty state when claims array is empty", () => {
    renderWithProviders(<ClaimList claims={[]} />);
    expect(screen.getByText("No claim data available.")).toBeInTheDocument();
  });

  it("shows claim count in heading", () => {
    renderWithProviders(<ClaimList claims={[sampleClaim]} />);
    expect(screen.getByText(/Claims List/)).toBeInTheDocument();
  });
});

describe("EvidenceCard", () => {
  it("renders evidence content and source type", () => {
    renderWithProviders(<EvidenceCard item={sampleEvidence} />);
    expect(
      screen.getByText("Alice told me she moved to Beijing last year."),
    ).toBeInTheDocument();
    expect(screen.getByText("chat")).toBeInTheDocument();
  });

  it("renders relevance score as percentage", () => {
    renderWithProviders(<EvidenceCard item={sampleEvidence} />);
    expect(screen.getByText("87%")).toBeInTheDocument();
  });

  it("renders person key link", () => {
    renderWithProviders(<EvidenceCard item={sampleEvidence} />);
    expect(screen.getByText("person:alice")).toBeInTheDocument();
  });

  it("renders without score when score is absent", () => {
    const ev = { ...sampleEvidence, score: undefined };
    renderWithProviders(<EvidenceCard item={ev} />);
    expect(screen.queryByText("87%")).not.toBeInTheDocument();
  });
});

describe("EmptyState", () => {
  it("renders title text", () => {
    renderWithProviders(<EmptyState title="No results found" />);
    expect(screen.getByText("No results found")).toBeInTheDocument();
  });

  it("renders optional description", () => {
    renderWithProviders(
      <EmptyState title="Empty" description="Nothing here yet" />,
    );
    expect(screen.getByText("Nothing here yet")).toBeInTheDocument();
  });
});

describe("Spinner", () => {
  it("renders with accessible role", () => {
    renderWithProviders(<Spinner />);
    expect(screen.getByRole("status")).toBeInTheDocument();
  });

  it("renders with aria-label", () => {
    renderWithProviders(<Spinner />);
    expect(screen.getByLabelText("Loading")).toBeInTheDocument();
  });
});

describe("ErrorBanner", () => {
  it("renders error message", () => {
    renderWithProviders(<ErrorBanner message="Something went wrong" />);
    expect(screen.getByText("Something went wrong")).toBeInTheDocument();
  });

  it("renders retry button when retry callback provided", () => {
    const retry = vi.fn();
    renderWithProviders(<ErrorBanner message="Error" retry={retry} />);
    const btn = screen.getByRole("button", { name: /retry/i });
    expect(btn).toBeInTheDocument();
    btn.click();
    expect(retry).toHaveBeenCalledOnce();
  });

  it("does not render retry button without callback", () => {
    renderWithProviders(<ErrorBanner message="Error" />);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });
});

describe("EvidenceTraceBadge", () => {
  it("shows 'No evidence' fallback when evidence_ids is empty", () => {
    renderWithProviders(<EvidenceTraceBadge evidenceIds={[]} />);
    expect(screen.getByText("No evidence")).toBeInTheDocument();
  });

  it("shows 'No evidence' fallback when evidence_ids is undefined-like empty array", () => {
    renderWithProviders(<EvidenceTraceBadge evidenceIds={[]} compact={false} />);
    expect(screen.getByText("No evidence")).toBeInTheDocument();
  });

  it("renders evidence count button in compact mode", () => {
    renderWithProviders(
      <EvidenceTraceBadge evidenceIds={["ev-1", "ev-2", "ev-3"]} compact />,
    );
    expect(screen.getByText("3 evidence")).toBeInTheDocument();
  });

  it("renders evidence count label in non-compact mode", () => {
    renderWithProviders(
      <EvidenceTraceBadge evidenceIds={["ev-1", "ev-2"]} compact={false} />,
    );
    expect(screen.getByText("2 evidence")).toBeInTheDocument();
    // Non-compact mode should always show the IDs
    expect(screen.getByText("ev-1")).toBeInTheDocument();
    expect(screen.getByText("ev-2")).toBeInTheDocument();
  });

  it("expands to show evidence IDs on click in compact mode", async () => {
    const user = (await import("@testing-library/user-event")).default;
    renderWithProviders(
      <EvidenceTraceBadge evidenceIds={["ev-abc", "ev-def"]} compact />,
    );
    // Initially IDs are not visible
    expect(screen.queryByText("ev-abc")).not.toBeInTheDocument();

    // Click the toggle button
    const toggle = screen.getByText("2 evidence");
    await user.click(toggle);

    // Now IDs should be visible
    expect(screen.getByText("ev-abc")).toBeInTheDocument();
    expect(screen.getByText("ev-def")).toBeInTheDocument();
  });

  it("does not expand in non-compact mode (always visible)", () => {
    renderWithProviders(
      <EvidenceTraceBadge evidenceIds={["ev-x"]} compact={false} />,
    );
    expect(screen.getByText("ev-x")).toBeInTheDocument();
  });
});
