import React, { useState, useEffect, useRef } from "react";
import type { ToolCallData } from "../lib/types";
import { useT } from "../lib/i18n";
import { Badge } from "./ui/badge";
import { ChevronDown, ChevronUp } from "lucide-react";

interface Props {
  toolCalls: ToolCallData[];
  toolResults?: Array<{ name: string; arguments: Record<string, unknown>; result: string }>;
  isLoading?: boolean;
}

function ToolCallDisplay({ toolCalls, toolResults, isLoading }: Props) {
  const t = useT();
  const [expanded, setExpanded] = useState(false);
  const startTimeRef = useRef<number>(Date.now());
  const [elapsed, setElapsed] = useState(0);

  useEffect(() => {
    if (!isLoading) return;
    startTimeRef.current = Date.now();
    const id = setInterval(() => {
      setElapsed(Math.floor((Date.now() - startTimeRef.current) / 1000));
    }, 1000);
    return () => clearInterval(id);
  }, [isLoading]);

  const names = toolCalls.map((tc) => tc.function.name);

  return (
    <div className="my-1 rounded-lg border border-border bg-accent text-xs">
      <button
        type="button"
        onClick={() => setExpanded(!expanded)}
        className="flex w-full items-center gap-2 px-3 py-2 text-left text-muted-foreground hover:bg-muted"
        aria-expanded={expanded}
      >
        <span className="font-medium text-foreground">{t("chatmsg.tool")}</span>
        <div className="flex gap-1 flex-wrap items-center">
          {names.map((name) => (
            <Badge key={name} variant="outline" className="text-[10px] px-1.5 py-0">
              {name}
            </Badge>
          ))}
          {isLoading && (
            <span className="inline-block h-3 w-3 animate-spin rounded-full border-2 border-current border-t-transparent" />
          )}
        </div>
        <span className="ml-auto">
          {expanded ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
        </span>
      </button>
      {expanded && (
        <div className="border-t border-border px-3 py-2 space-y-2">
          {toolCalls.map((tc, i) => (
            <div key={tc.id}>
              <div className="flex items-center gap-2 font-medium text-foreground">
                <span>{tc.function.name}</span>
                {isLoading && i === toolCalls.length - 1 && (
                  <span className="text-muted-foreground font-normal">
                    {elapsed}s
                  </span>
                )}
              </div>
              <pre className="mt-1 overflow-x-auto whitespace-pre-wrap break-all text-muted-foreground rounded bg-muted p-2">
                {tc.function.arguments}
              </pre>
            </div>
          ))}
          {toolResults && toolResults.length > 0 && (
            <div className="border-t border-border pt-2">
              <div className="font-medium text-foreground">{t("chatmsg.results")}</div>
              {toolResults.map((tr, i) => (
                <pre
                  key={i}
                  className="mt-1 overflow-x-auto whitespace-pre-wrap break-all text-muted-foreground rounded bg-muted p-2"
                >
                  {tr.result}
                </pre>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default React.memo(ToolCallDisplay);
