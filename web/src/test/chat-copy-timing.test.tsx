import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { toast } from "sonner";
import ChatMessage from "@/components/ChatMessage";
import { LocaleContext } from "@/lib/i18n";
import type { ChatMessage as Message } from "@/lib/types";

vi.mock("sonner", () => ({ toast: { error: vi.fn() } }));

const clipboardDescriptor = Object.getOwnPropertyDescriptor(navigator, "clipboard");
const execDescriptor = Object.getOwnPropertyDescriptor(document, "execCommand");
const COPY_ERROR = "Could not copy to the clipboard.";

function pendingCopy() {
  let finish!: () => void;
  let deny!: (reason: Error) => void;
  const promise = new Promise<void>((resolve, reject) => {
    finish = resolve;
    deny = reject;
  });
  return {
    promise,
    async settle(success: boolean) {
      await act(async () => {
        if (success) finish();
        else deny(new Error("Clipboard denied"));
      });
    },
  };
}

function renderCopy(...copies: Array<ReturnType<typeof pendingCopy>>) {
  const writeText = vi.fn<(text: string) => Promise<void>>();
  for (const copy of copies) writeText.mockReturnValueOnce(copy.promise);
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
  // Exercise async timing without the legacy textarea's own DOM selection timer.
  Object.defineProperty(document, "execCommand", { configurable: true, value: undefined });
  const message: Message = {
    id: "synthetic-copy-timing",
    conversation_id: "synthetic-conversation",
    role: "assistant",
    content: "Synthetic message only.",
    tool_calls: null,
    tool_call_id: null,
    metadata: {},
    created_at: "2026-01-01T00:00:00Z",
  };
  const view = render(
    <LocaleContext.Provider value={{ locale: "en", setLocale() {} }}>
      <ChatMessage message={message} />
    </LocaleContext.Provider>,
  );
  return { ...view, button: screen.getByRole("button", { name: "Copy message" }), writeText };
}

describe("chat clipboard timing", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    if (clipboardDescriptor) Object.defineProperty(navigator, "clipboard", clipboardDescriptor);
    else Reflect.deleteProperty(navigator, "clipboard");
    if (execDescriptor) Object.defineProperty(document, "execCommand", execDescriptor);
    else Reflect.deleteProperty(document, "execCommand");
    vi.clearAllMocks();
  });

  it("does not let an old failure overwrite a newer success", async () => {
    const oldCopy = pendingCopy();
    const latestCopy = pendingCopy();
    const { button, writeText } = renderCopy(oldCopy, latestCopy);
    fireEvent.click(button);
    fireEvent.click(button);
    expect(writeText).toHaveBeenCalledTimes(2);
    expect(button).toHaveAttribute("title", "Copy message");

    await latestCopy.settle(true);
    await oldCopy.settle(false);
    expect(button).toHaveAttribute("title", "Copied");
    expect(toast.error).not.toHaveBeenCalled();
  });

  it("does not let an old success overwrite a newer failure", async () => {
    const oldCopy = pendingCopy();
    const latestCopy = pendingCopy();
    const { button } = renderCopy(oldCopy, latestCopy);
    fireEvent.click(button);
    fireEvent.click(button);

    await latestCopy.settle(false);
    await oldCopy.settle(true);
    expect(button).toHaveAttribute("title", "Copy message");
    expect(toast.error).toHaveBeenCalledExactlyOnceWith(COPY_ERROR);
  });

  it("allows a retry after failure and clears success at two seconds from completion", async () => {
    const firstCopy = pendingCopy();
    const retryCopy = pendingCopy();
    const { button } = renderCopy(firstCopy, retryCopy);
    fireEvent.click(button);
    await firstCopy.settle(false);
    expect(toast.error).toHaveBeenCalledExactlyOnceWith(COPY_ERROR);

    fireEvent.click(button);
    act(() => { vi.advanceTimersByTime(2500); });
    expect(button).toHaveAttribute("title", "Copy message");
    await retryCopy.settle(true);

    act(() => { vi.advanceTimersByTime(1999); });
    expect(button).toHaveAttribute("title", "Copied");
    act(() => { vi.advanceTimersByTime(1); });
    expect(button).toHaveAttribute("title", "Copy message");
    expect(toast.error).toHaveBeenCalledTimes(1);
  });

  it("restarts the full confirmation interval when another copy succeeds", async () => {
    const firstCopy = pendingCopy();
    const secondCopy = pendingCopy();
    const { button } = renderCopy(firstCopy, secondCopy);
    fireEvent.click(button);
    await firstCopy.settle(true);
    act(() => { vi.advanceTimersByTime(1200); });

    fireEvent.click(button);
    await secondCopy.settle(true);
    act(() => { vi.advanceTimersByTime(800); });
    expect(button).toHaveAttribute("title", "Copied");
    act(() => { vi.advanceTimersByTime(1200); });
    expect(button).toHaveAttribute("title", "Copy message");
  });

  it.each([true, false])("ignores a pending result after unmount (success=%s)", async (success) => {
    const copy = pendingCopy();
    const { button, unmount } = renderCopy(copy);
    fireEvent.click(button);
    unmount();
    const timersBefore = vi.getTimerCount();

    await copy.settle(success);
    expect(toast.error).not.toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(timersBefore);
  });

  it("cancels an active success timer when the message unmounts", async () => {
    const copy = pendingCopy();
    const { button, unmount } = renderCopy(copy);
    const timersBefore = vi.getTimerCount();
    fireEvent.click(button);
    await copy.settle(true);
    expect(vi.getTimerCount()).toBe(timersBefore + 1);

    unmount();
    expect(vi.getTimerCount()).toBe(timersBefore);
  });
});
