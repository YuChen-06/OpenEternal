import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { toast } from "sonner";
import ChatMessage from "@/components/ChatMessage";
import { LocaleContext } from "@/lib/i18n";
import type { ChatMessage as Message } from "@/lib/types";

vi.mock("sonner", () => ({ toast: { error: vi.fn() } }));

const clipboardDescriptor = Object.getOwnPropertyDescriptor(navigator, "clipboard");
const execDescriptor = Object.getOwnPropertyDescriptor(document, "execCommand");

afterEach(() => {
  if (clipboardDescriptor) Object.defineProperty(navigator, "clipboard", clipboardDescriptor);
  else Reflect.deleteProperty(navigator, "clipboard");
  if (execDescriptor) Object.defineProperty(document, "execCommand", execDescriptor);
  else Reflect.deleteProperty(document, "execCommand");
  vi.clearAllMocks();
});

function renderMessage(content: string) {
  const message: Message = {
    id: "fixture-message",
    conversation_id: "fixture-conversation",
    role: "assistant",
    content,
    tool_calls: null,
    tool_call_id: null,
    metadata: {},
    created_at: "2026-01-01T00:00:00Z",
  };
  return render(
    <LocaleContext.Provider value={{ locale: "en", setLocale() {} }}>
      <ChatMessage message={message} />
    </LocaleContext.Provider>,
  );
}

function setClipboard(value: unknown, fallback?: unknown) {
  Object.defineProperty(navigator, "clipboard", { configurable: true, value });
  Object.defineProperty(document, "execCommand", { configurable: true, value: fallback });
}

describe("chat copy and fenced code", () => {
  it("retains the fence language and renders a single highlighted code element", () => {
    const { container } = renderMessage("\x60\x60\x60python\nprint(42)\n\x60\x60\x60");
    expect(screen.getByText("python")).toBeInTheDocument();
    expect(container.querySelectorAll("pre > code")).toHaveLength(1);
    expect(container.querySelector("pre code code")).toBeNull();
    expect(container.querySelector("pre code .hljs-number")).toHaveTextContent("42");
  });

  it("copies message text using the fallback when the Clipboard API is unavailable", async () => {
    const fallback = vi.fn().mockReturnValue(true);
    setClipboard(undefined, fallback);
    renderMessage("synthetic message");
    const button = screen.getByRole("button", { name: "Copy message" });
    fireEvent.click(button);
    await waitFor(() => expect(button).toHaveAttribute("title", "Copied"));
    expect(fallback).toHaveBeenCalledWith("copy");
    expect(document.querySelector("textarea")).toBeNull();
  });

  it("keeps the failure status honest when both copy methods are denied", async () => {
    setClipboard({ writeText: vi.fn().mockRejectedValue(new Error("denied")) }, vi.fn().mockReturnValue(false));
    renderMessage("synthetic message");
    const button = screen.getByRole("button", { name: "Copy message" });
    fireEvent.click(button);
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Could not copy to the clipboard."));
    expect(button).toHaveAttribute("title", "Copy message");
    expect(document.querySelector("textarea")).toBeNull();
  });

  it("reports unavailable fenced code copy without crashing the reader", async () => {
    setClipboard(undefined, undefined);
    renderMessage("\x60\x60\x60\nfixture only\n\x60\x60\x60");
    fireEvent.click(screen.getByRole("button", { name: "Copy code" }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Could not copy to the clipboard."));
    expect(screen.getByText("fixture only")).toBeInTheDocument();
  });
});
