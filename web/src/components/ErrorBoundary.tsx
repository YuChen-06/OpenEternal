import React from "react";
import { useT } from "../lib/i18n";
import { Button } from "./ui/button";

interface Props {
  children: React.ReactNode;
}

interface State {
  hasError: boolean;
  error: Error | null;
}

export default class ErrorBoundary extends React.Component<Props, State> {
  constructor(props: Props) {
    super(props);
    this.state = { hasError: false, error: null };
  }

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, error };
  }

  render() {
    if (this.state.hasError) {
      return <ErrorFallback error={this.state.error} />;
    }
    return this.props.children;
  }
}

function ErrorFallback({ error }: { error: Error | null }) {
  const t = useT();
  return (
    <div className="flex h-[50vh] flex-col items-center justify-center gap-4 text-center">
      <div className="rounded-full bg-destructive/10 p-4">
        <svg className="h-8 w-8 text-destructive" fill="none" viewBox="0 0 24 24" strokeWidth="1.5" stroke="currentColor">
          <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v3.75m9-.75a9 9 0 11-18 0 9 9 0 0118 0zm-9 3.75h.008v.008H12v-.008z" />
        </svg>
      </div>
      <div>
        <h2 className="text-lg font-semibold text-foreground">{t("error.title")}</h2>
        <p className="mt-1 text-sm text-muted-foreground">{t("error.boundary_message")}</p>
      </div>
      <Button onClick={() => window.location.reload()}>
        {t("error.reload")}
      </Button>
      {error && (
        <pre className="max-w-md overflow-auto rounded-lg border border-border bg-muted/50 p-3 text-xs text-muted-foreground">
          {error.message}
        </pre>
      )}
    </div>
  );
}
