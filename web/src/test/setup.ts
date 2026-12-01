import "@testing-library/jest-dom/vitest";

// ---------------------------------------------------------------------------
// Browser API polyfills for jsdom
// ---------------------------------------------------------------------------

// matchMedia is not implemented in jsdom -- needed by sidebar / theme hooks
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

// scrollTo is not implemented in jsdom
Element.prototype.scrollTo = vi.fn();

// ReactFlow requires ResizeObserver when graph canvas mounts in jsdom.
class ResizeObserverMock {
  observe() {}
  unobserve() {}
  disconnect() {}
}

Object.defineProperty(window, "ResizeObserver", {
  writable: true,
  value: ResizeObserverMock,
});
