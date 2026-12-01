import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { LocaleContext } from "@/lib/i18n";
import Layout from "@/components/Layout";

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
// Tests
// ---------------------------------------------------------------------------

describe("Sidebar", () => {
  it("renders three section groups", () => {
    renderWithProviders(<Layout />);
    expect(screen.getByText("Explore")).toBeInTheDocument();
    expect(screen.getByText("Work")).toBeInTheDocument();
    expect(screen.getByText("System")).toBeInTheDocument();
  });

  it("renders Home link", () => {
    renderWithProviders(<Layout />);
    expect(screen.getByText("Home")).toBeInTheDocument();
  });

  it("renders navigation links", () => {
    renderWithProviders(<Layout />);
    // Evidence appears in sidebar
    expect(screen.getAllByText("Evidence").length).toBeGreaterThanOrEqual(1);
    // Claims appears in sidebar
    expect(screen.getAllByText("Claims").length).toBeGreaterThanOrEqual(1);
    // Graph appears in sidebar
    expect(screen.getByText("Graph")).toBeInTheDocument();
    // Extract appears in sidebar
    expect(screen.getByText("Extract")).toBeInTheDocument();
    // Chat appears in sidebar
    expect(screen.getByText("Chat")).toBeInTheDocument();
    // Logs appears in sidebar
    expect(screen.getByText("Logs")).toBeInTheDocument();
    // Settings appears in sidebar
    expect(screen.getByText("Settings")).toBeInTheDocument();
    // Person List appears in sidebar
    expect(screen.getByText("Person List")).toBeInTheDocument();
  });

  it("allows the main inset to shrink beside the sidebar", () => {
    renderWithProviders(<Layout />);

    expect(document.querySelector('[data-slot="sidebar-inset"]')).toHaveClass("min-w-0");
  });

  it("keeps global sidebar trigger touch-safe below desktop breakpoint", () => {
    renderWithProviders(<Layout />);

    expect(screen.getByRole("button", { name: "Toggle Sidebar" })).toHaveClass(
      "h-10",
      "w-10",
      "lg:h-8",
      "lg:w-8",
    );
    expect(screen.getByRole("link", { name: "Home" })).toHaveClass("h-11", "lg:h-8");
  });

  it("exposes a touch-safe close button in mobile sidebar drawer", async () => {
    window.innerWidth = 768;
    renderWithProviders(<Layout />);

    fireEvent.click(screen.getByRole("button", { name: "Toggle Sidebar" }));
    const close = await screen.findByRole("button", { name: "Close" });
    expect(close).toHaveClass("min-h-[44px]", "min-w-[44px]");
  });
});
