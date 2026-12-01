import { useState, useRef, useCallback } from "react";
import { api } from "@/lib/api";
import type { TranslationKey } from "@/lib/i18n";
import type {
  ExtractStreamEvent,
  ExtractResponse,
  ExtractRequest,
  EvidencePreviewItem,
  ExtractionHistoryEntry,
} from "@/lib/types";

// ---------------------------------------------------------------------------
// useExtractStream — SSE streaming state, preview, and extraction execution
// ---------------------------------------------------------------------------

export function formatDuration(seconds: number): string {
  if (seconds < 60) return `${seconds.toFixed(1)}s`;
  const m = Math.floor(seconds / 60);
  const s = Math.round(seconds % 60);
  return `${m}m ${s}s`;
}

interface UseExtractStreamReturn {
  running: boolean;
  error: string | null;
  setError: React.Dispatch<React.SetStateAction<string | null>>;
  streamProgress: ExtractStreamEvent | null;
  streamEvents: ExtractStreamEvent[];
  streamErrors: string[];
  syncResult: ExtractResponse | null;
  previewLoading: boolean;
  previewData: EvidencePreviewItem[] | null;
  previewError: string | null;
  setPreviewError: React.Dispatch<React.SetStateAction<string | null>>;
  eta: string | null;
  progressPct: number | null;
  claimEvents: ExtractStreamEvent[];
  handlePreview: (body: ExtractRequest) => Promise<void>;
  handleStop: () => void;
  handleStart: (body: ExtractRequest) => Promise<void>;
}

export function useExtractStream(
  t: (key: TranslationKey, params?: Record<string, string | number>) => string,
  onHistoryEntry?: (entry: ExtractionHistoryEntry) => void,
): UseExtractStreamReturn {
  // Execution state
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  // SSE streaming state
  const [streamProgress, setStreamProgress] = useState<ExtractStreamEvent | null>(null);
  const [streamEvents, setStreamEvents] = useState<ExtractStreamEvent[]>([]);
  const [streamErrors, setStreamErrors] = useState<string[]>([]);

  // Sync result state
  const [syncResult, setSyncResult] = useState<ExtractResponse | null>(null);

  // Preview state
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewData, setPreviewData] = useState<EvidencePreviewItem[] | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);

  // Refs to avoid stale closures in handleStart's finally block
  const streamEventsRef = useRef<ExtractStreamEvent[]>([]);
  const syncResultRef = useRef<ExtractResponse | null>(null);

  // ETA tracking
  const startTimeRef = useRef<number>(0);
  const [eta, setEta] = useState<string | null>(null);

  // Derived state
  const progress = streamProgress;
  const progressPct =
    progress && progress.total && progress.total > 0
      ? Math.round(((progress.completed ?? 0) / progress.total) * 100)
      : null;

  // Compute streaming claims breakdown
  const claimEvents = streamEvents.filter((e) => e.type === "claim");

  // Actions
  const handlePreview = useCallback(
    async (body: ExtractRequest) => {
      setPreviewLoading(true);
      setPreviewError(null);
      try {
        const res = await api.previewExtraction(body);
        setPreviewData(res.evidence);
      } catch (err: unknown) {
        setPreviewError(
          err instanceof Error ? err.message : t("extract.error.unknown"),
        );
        setPreviewData(null);
      } finally {
        setPreviewLoading(false);
      }
    },
    [t],
  );

  const handleStop = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    setRunning(false);
  }, []);

  const handleStart = useCallback(
    async (body: ExtractRequest) => {
      setError(null);
      setSyncResult(null);
      setStreamProgress(null);
      setStreamEvents([]);
      setStreamErrors([]);
      setEta(null);
      setRunning(true);
      startTimeRef.current = Date.now();
      streamEventsRef.current = [];
      syncResultRef.current = null;

      const abort = new AbortController();
      abortRef.current = abort;

      try {
        await api.streamExtraction(
          body,
          (event) => {
            setStreamProgress(event);
            setStreamEvents((prev) => [...prev, event]);
            streamEventsRef.current = [...streamEventsRef.current, event];

            if (event.type === "error" && event.content) {
              setStreamErrors((prev) =>
                prev.includes(event.content!) ? prev : [...prev, event.content!]
              );
            }

            if (
              event.type === "progress" &&
              event.completed &&
              event.total &&
              event.total > 1
            ) {
              const elapsed = (Date.now() - startTimeRef.current) / 1000;
              const rate = event.completed / elapsed;
              const remaining = (event.total - event.completed) / rate;
              setEta(formatDuration(remaining));
            }
          },
          abort.signal,
        );
      } catch (err: unknown) {
        if (err instanceof DOMException && err.name === "AbortError") {
          // user stopped
        } else {
          // Fallback to sync endpoint
          try {
            const result = await api.runExtraction(body);
            setSyncResult(result);
            syncResultRef.current = result;
          } catch (syncErr: unknown) {
            setError(
              syncErr instanceof Error
                ? syncErr.message
                : t("extract.error.unknown"),
            );
          }
        }
      } finally {
        setRunning(false);
        abortRef.current = null;
        setEta(null);

        // Add to history (read from refs to avoid stale closures)
        const completeEvent = streamEventsRef.current.find(
          (e) => e.type === "complete",
        );
        const currentSyncResult = syncResultRef.current;
        if ((completeEvent || currentSyncResult) && onHistoryEntry) {
          const entry: ExtractionHistoryEntry = {
            id: crypto.randomUUID(),
            timestamp: Date.now(),
            request: body,
            result:
              currentSyncResult ??
              (completeEvent
                ? {
                    success: true,
                    evidence_processed: completeEvent.evidence_processed ?? 0,
                    claims_extracted: completeEvent.claims_extracted ?? 0,
                    claims_merged: completeEvent.claims_merged ?? 0,
                    claims_blocked: 0,
                    claims_flagged: 0,
                    llm_failures: 0,
                    persons_processed: 0,
                    duration_seconds: completeEvent.duration_seconds ?? 0,
                  }
                : null),
            streamEvents: [...streamEventsRef.current],
          };
          onHistoryEntry(entry);
        }
      }
    },
    [t, onHistoryEntry],
  );

  return {
    running,
    error,
    setError,
    streamProgress,
    streamEvents,
    streamErrors,
    syncResult,
    previewLoading,
    previewData,
    previewError,
    setPreviewError,
    eta,
    progressPct,
    claimEvents,
    handlePreview,
    handleStop,
    handleStart,
  };
}
