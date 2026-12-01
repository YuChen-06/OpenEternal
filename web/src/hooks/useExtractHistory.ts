import { useState, useCallback } from "react";
import useLocalStorageState from "use-local-storage-state";
import type { ExtractionHistoryEntry } from "@/lib/types";

// ---------------------------------------------------------------------------
// useExtractHistory — extraction history persisted in localStorage
// ---------------------------------------------------------------------------

const MAX_HISTORY = 20;
const STORAGE_KEY = "extract_history";

export interface UseExtractHistoryReturn {
  history: ExtractionHistoryEntry[];
  historyExpanded: boolean;
  setHistoryExpanded: React.Dispatch<React.SetStateAction<boolean>>;
  addHistoryEntry: (entry: ExtractionHistoryEntry) => void;
}

export function useExtractHistory(): UseExtractHistoryReturn {
  const [history, setHistory] = useLocalStorageState<ExtractionHistoryEntry[]>(
    STORAGE_KEY,
    { defaultValue: [] },
  );
  const [historyExpanded, setHistoryExpanded] = useState(false);

  const addHistoryEntry = useCallback(
    (entry: ExtractionHistoryEntry) => {
      setHistory((prev) => [entry, ...prev].slice(0, MAX_HISTORY));
    },
    [setHistory],
  );

  return {
    history,
    historyExpanded,
    setHistoryExpanded,
    addHistoryEntry,
  };
}
