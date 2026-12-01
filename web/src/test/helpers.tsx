import React from "react";
import { render, type RenderOptions } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { LocaleContext } from "@/lib/i18n";

function createTestQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
        gcTime: 0,
      },
      mutations: {
        retry: false,
      },
    },
  });
}

interface TestProvidersProps {
  children: React.ReactNode;
  initialEntries?: string[];
  queryClient?: QueryClient;
}

export function TestProviders({
  children,
  initialEntries = ["/"],
  queryClient,
}: TestProvidersProps) {
  const client = queryClient ?? createTestQueryClient();
  return (
    <MemoryRouter initialEntries={initialEntries}>
      <QueryClientProvider client={client}>
        <LocaleContext.Provider value={{ locale: "en", setLocale: () => {} }}>
          {children}
        </LocaleContext.Provider>
      </QueryClientProvider>
    </MemoryRouter>
  );
}

interface RenderWithProvidersOptions extends Omit<RenderOptions, "wrapper"> {
  initialEntries?: string[];
  queryClient?: QueryClient;
}

export function renderWithProviders(
  ui: React.ReactElement,
  options: RenderWithProvidersOptions = {},
) {
  const { initialEntries, queryClient, ...renderOptions } = options;
  const client = queryClient ?? createTestQueryClient();

  return render(ui, {
    wrapper: ({ children }) => (
      <TestProviders
        initialEntries={initialEntries}
        queryClient={client}
      >
        {children}
      </TestProviders>
    ),
    ...renderOptions,
  });
}
