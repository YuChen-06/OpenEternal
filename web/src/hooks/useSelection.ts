import { useState, useCallback } from "react";

/**
 * Shared selection state for list/table views.
 *
 * With ids array: returns toggle, toggleAll, allSelected, clearSelection.
 * toggleAll(allIds?) overrides the ids set when called with an explicit array.
 */
export function useSelection(ids?: string[]) {
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());

  const clearSelection = useCallback(() => setSelectedIds(new Set()), []);

  const toggle = useCallback((id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }, []);

  const toggleAll = useCallback(
    (allIds?: string[]) => {
      const target = allIds ?? ids;
      if (!target || target.length === 0) return;
      setSelectedIds((prev) => {
        const everySelected = target.every((id) => prev.has(id));
        if (everySelected) {
          return new Set([...prev].filter((id) => !target.includes(id)));
        }
        return new Set([...prev, ...target]);
      });
    },
    [ids],
  );

  return {
    selectedIds,
    setSelectedIds,
    clearSelection,
    toggle,
    toggleAll,
  };
}
