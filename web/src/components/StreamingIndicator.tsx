import { useT } from "@/lib/i18n";
import { Check, Loader2, CheckCircle } from "lucide-react";
import type { StreamingToolCall } from "@/hooks/useChatStream";

// ---------------------------------------------------------------------------
// StreamingIndicator — renders connecting / generating / complete phases
// ---------------------------------------------------------------------------

export default function StreamingIndicator({
  isStreaming,
  streamPhase,
  streamingContent,
  streamingToolCalls,
}: {
  isStreaming: boolean;
  streamPhase: "idle" | "connecting" | "generating" | "complete";
  streamingContent: string;
  streamingToolCalls: StreamingToolCall[];
}) {
  const t = useT();

  if (!isStreaming) return null;

  return (
    <div className="mt-4 flex justify-start">
      {streamPhase === "connecting" && (
        <div className="flex items-center gap-2 rounded-2xl border border-border/50 bg-muted/50 px-4 py-2.5 text-sm text-muted-foreground shadow-sm rounded-bl-md">
          <div className="h-2 w-2 rounded-full bg-amber-400 animate-pulse" />
          <span aria-live="polite">{t("chat.connecting")}</span>
        </div>
      )}
      {streamPhase === "generating" && (
        <div className="max-w-[80%] overflow-hidden break-words rounded-2xl border border-border/50 bg-muted/50 px-4 py-2.5 text-sm shadow-sm rounded-bl-md">
          <span aria-live="polite" aria-atomic="false" className="whitespace-pre-wrap text-foreground">
            {streamingContent}
            <span aria-hidden="true" className="ml-0.5 inline-block h-4 w-1.5 animate-pulse align-text-bottom bg-current" />
          </span>
          {streamingToolCalls.length > 0 && (
            <div className="mt-2 space-y-1">
              {streamingToolCalls.map((tc) => (
                <div key={tc.id} className="flex items-center gap-2 text-xs text-muted-foreground">
                  {tc.status === "executing" ? (
                    <Loader2 className="h-3 w-3 animate-spin" />
                  ) : (
                    <CheckCircle className="h-3 w-3" />
                  )}
                  <span className="font-mono">{tc.name}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
      {streamPhase === "complete" && !streamingContent && (
        <div className="flex items-center gap-2 rounded-2xl border border-green-200 dark:border-green-800/50 bg-green-50 dark:bg-green-900/20 px-4 py-2.5 text-sm text-green-700 dark:text-green-300 shadow-sm rounded-bl-md">
          <Check className="h-3.5 w-3.5" />
          <span aria-live="polite">{t("chat.complete")}</span>
        </div>
      )}
      {!streamingContent && streamPhase !== "connecting" && streamPhase !== "complete" && (
        <div className="flex items-center gap-2 rounded-2xl border border-border/50 bg-muted/50 px-4 py-2.5 text-sm text-muted-foreground shadow-sm rounded-bl-md">
          <span className="flex items-center gap-1.5">
            <span className="inline-block h-1.5 w-1.5 animate-bounce rounded-full bg-current [animation-delay:-0.3s]" />
            <span className="inline-block h-1.5 w-1.5 animate-bounce rounded-full bg-current [animation-delay:-0.15s]" />
            <span className="inline-block h-1.5 w-1.5 animate-bounce rounded-full bg-current" />
          </span>
          <span>{t("chat.generating")}</span>
        </div>
      )}
    </div>
  );
}
