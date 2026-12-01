import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { TestProviders } from "./helpers";
import Logs from "../pages/Logs";

vi.mock("../lib/api", () => ({
  api: {
    listLogFiles: vi.fn().mockResolvedValue({
      log_dir: ".openeternal/logs",
      files: [{ name: "openeternal.log", size_bytes: 128, modified_at: 1710000000 }],
    }),
    getLogs: vi.fn().mockResolvedValue({ lines: [], total: 0, path: ".openeternal/logs/openeternal.log" }),
    clearLog: vi.fn(),
    deleteLogFile: vi.fn(),
    openFile: vi.fn(),
  },
}));

describe("Logs mobile controls", () => {
  it("keeps log-file deletion reachable on mobile and compact on desktop", async () => {
    const { unmount } = render(
      <TestProviders initialEntries={["/logs"]}>
        <Logs />
      </TestProviders>,
    );

    const deleteButton = await screen.findByTitle("Delete log file");
    await waitFor(() => expect(deleteButton).toBeInTheDocument());
    expect(deleteButton).toHaveClass("h-[44px]", "w-[44px]", "sm:h-7", "sm:w-7");
    unmount();
  });
});
