import { describe, it, expect, vi, beforeEach } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import { renderWithProviders } from "./helpers";

// ---------------------------------------------------------------------------
// Mock API
// ---------------------------------------------------------------------------

vi.mock("@/lib/api", () => ({
  api: {
    getLLMSettings: vi.fn().mockResolvedValue({
      default_provider: "ollama",
      providers: {
        ollama: {
          base_url: "http://localhost:11434",
          model: "llama3",
          api_key: null,
          temperature: 0.7,
          extra_body: null,
        },
      },
    }),
    getDreamSettings: vi.fn().mockResolvedValue({
      trigger_mode: "manual",
      idle_minutes: 30,
      cron: "0 3 * * *",
      halflife_days: 180,
    }),
    health: vi.fn().mockResolvedValue({
      status: "ok",
      database: true,
      version: "0.5.0",
    }),
    getDataDir: vi.fn().mockResolvedValue({
      data_dir: ".openeternal/",
      uploads_dir: ".openeternal/uploads",
      exports_dir: ".openeternal/exports",
      uploads_exists: true,
      exports_exists: false,
    }),
    getRawToml: vi.fn().mockResolvedValue({
      content: "[llm]\ndefault_provider = \"ollama\"\n",
      path: ".openeternal/config.toml",
    }),
    dbDoctor: vi.fn().mockResolvedValue({
      status: "ok",
      checks: [],
      warnings: [],
    }),
  },
}));

// ---------------------------------------------------------------------------
// Dynamic import (after mocks are set up)
// ---------------------------------------------------------------------------

let Settings: React.ComponentType;

beforeEach(async () => {
  vi.clearAllMocks();
  const mod = await import("../pages/Settings");
  Settings = mod.default;
});

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("Settings page", () => {
  it("renders page title", async () => {
    renderWithProviders(<Settings />, { initialEntries: ["/settings"] });
    await waitFor(() => {
      expect(screen.getByText("Settings")).toBeInTheDocument();
    });
  });

  it("renders LLM settings section", async () => {
    renderWithProviders(<Settings />, { initialEntries: ["/settings"] });
    await waitFor(() => {
      expect(screen.getByText("LLM Configuration")).toBeInTheDocument();
    });
  });

  it("renders Dream settings section", async () => {
    renderWithProviders(<Settings />, { initialEntries: ["/settings"] });
    await waitFor(() => {
      expect(screen.getByText("Dream Configuration")).toBeInTheDocument();
    });
  });

  it("shows provider name in LLM section", async () => {
    renderWithProviders(<Settings />, { initialEntries: ["/settings"] });
    await waitFor(() => {
      expect(screen.getAllByText("ollama").length).toBeGreaterThan(0);
    });
  });

  it("shows save button for LLM settings", async () => {
    renderWithProviders(<Settings />, { initialEntries: ["/settings"] });
    await waitFor(() => {
      expect(screen.getByText("LLM Configuration")).toBeInTheDocument();
    });
    expect(screen.getByLabelText(/Save LLM/)).toBeInTheDocument();
  });

  it("shows save button for Dream settings", async () => {
    renderWithProviders(<Settings />, { initialEntries: ["/settings"] });
    await waitFor(() => {
      expect(screen.getByText("Dream Configuration")).toBeInTheDocument();
    });
    expect(screen.getByLabelText(/Save Dream/)).toBeInTheDocument();
  });

  it("keeps long paths and TOML actions inside shrinkable containers", async () => {
    renderWithProviders(<Settings />, { initialEntries: ["/settings"] });

    const dataDirPath = await screen.findByTestId("settings-data-dir-path");
    await waitFor(() => expect(screen.getByTestId("settings-toml-actions")).toBeInTheDocument());

    expect(dataDirPath).toHaveClass("break-all");
    expect(screen.getByTestId("settings-toml-actions")).toHaveClass("w-full", "flex-wrap");
  });
});
