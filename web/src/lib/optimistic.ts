import type { QueryClient } from "@tanstack/react-query";

/**
 * Build onMutate/onError handlers for mutations that optimistically
 * remove IDs from a list stored in query cache.
 *
 * Automatically detects the array field in the cached object by finding
 * the first key whose value is an array.
 */
interface OptimisticContext {
  previousData: unknown;
}

export function buildRemoveOpts(
  queryClient: QueryClient,
  queryKey: readonly unknown[],
  ids: string[],
) {
  return {
    onMutate: async (): Promise<OptimisticContext> => {
      await queryClient.cancelQueries({ queryKey });
      const previousData = queryClient.getQueryData(queryKey);
      queryClient.setQueryData(queryKey, (old: Record<string, unknown> | undefined) => {
        if (!old) return old;
        const arrayKey = Object.keys(old).find((k) => Array.isArray(old[k]));
        if (!arrayKey) return old;
        const idSet = new Set(ids);
        return {
          ...old,
          [arrayKey]: (old[arrayKey] as unknown[]).filter(
            (item: unknown) =>
              !(
                typeof item === "object" &&
                item !== null &&
                "id" in item &&
                idSet.has((item as { id: string }).id)
              ),
          ),
          count: Math.max(0, (Number(old.count) || 0) - ids.length),
          total: Math.max(0, (Number(old.total) || 0) - ids.length),
        };
      });
      return { previousData };
    },
    onError: (_err: Error, _vars: unknown, context: OptimisticContext | undefined) => {
      if (context?.previousData) {
        queryClient.setQueryData(queryKey, context.previousData);
      }
    },
  };
}
