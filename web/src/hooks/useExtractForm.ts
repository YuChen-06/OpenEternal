import { useState, useCallback } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { ExtractRequest } from "@/lib/types";

// ---------------------------------------------------------------------------
// useExtractForm — form state for extraction parameters
// ---------------------------------------------------------------------------

interface UseExtractFormReturn {
  limit: number;
  setLimit: (v: number) => void;
  sourceType: string;
  setSourceType: (v: string) => void;
  contextWindow: number;
  setContextWindow: (v: number) => void;
  autoGroupByPerson: boolean;
  setAutoGroupByPerson: (v: boolean) => void;
  conversationId: string;
  setConversationId: (v: string) => void;
  showAdvanced: boolean;
  setShowAdvanced: React.Dispatch<React.SetStateAction<boolean>>;
  conversationsData: { conversations?: { id: string; title: string }[] } | undefined;
  buildRequestBody: () => ExtractRequest;
}

export function useExtractForm(): UseExtractFormReturn {
  const [limit, setLimit] = useState(50);
  const [sourceType, setSourceType] = useState<string>("");
  const [contextWindow, setContextWindow] = useState(5);
  const [autoGroupByPerson, setAutoGroupByPerson] = useState(true);
  const [conversationId, setConversationId] = useState<string>("");
  const [showAdvanced, setShowAdvanced] = useState(false);

  const { data: conversationsData } = useQuery({
    queryKey: ["conversations"],
    queryFn: () => api.listConversations({ limit: 100 }),
  });

  const buildRequestBody = useCallback((): ExtractRequest => {
    const body: ExtractRequest = {
      limit,
      context_window: contextWindow,
      auto_group_by_person: autoGroupByPerson,
    };
    if (sourceType) body.source_type = sourceType;
    if (conversationId) body.conversation_id = conversationId;
    return body;
  }, [limit, sourceType, contextWindow, autoGroupByPerson, conversationId]);

  return {
    limit,
    setLimit,
    sourceType,
    setSourceType,
    contextWindow,
    setContextWindow,
    autoGroupByPerson,
    setAutoGroupByPerson,
    conversationId,
    setConversationId,
    showAdvanced,
    setShowAdvanced,
    conversationsData,
    buildRequestBody,
  };
}
