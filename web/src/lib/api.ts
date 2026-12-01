import { createParser, type EventSourceMessage } from "eventsource-parser";
import type {
  AddClaimResult,
  AddRelationResult,
  ApiResponse,
  BatchDeleteClaimsResult,
  BatchDeleteEvidenceResult,
  BatchIngestResult,
  BatchUpdateClaimStateResult,
  Claim,
  ClaimAuditResult,
  ClaimDetailResult,
  ClaimEntitiesResult,
  ClaimStatsResult,
  ClaimsBatchResult,
  ClaimsListResult,
  ClearLogResult,
  ConversationDetailResult,
  ConversationListResult,
  CreateConversationResult,
  DashboardData,
  DbCleanupResult,
  DbRestoreResult,
  DbStatus,
  DeleteEvidenceResult,
  DeleteLogFileResult,
  DoctorResult,
  DreamSettings,
  EvidenceBatchResult,
  EvidenceDetailResult,
  EvidenceListResult,
  EvidenceSearchResult,
  ExtractRequest,
  ExtractPreviewResponse,
  ExtractResponse,
  ExtractStreamEvent,
  GetMessagesResult,
  GraphAuditResult,
  GraphConflictsResult,
  GraphExplainResult,
  GraphNeighborsResult,
  GraphPathsResult,
  GraphPruneResult,
  GraphStatsResult,
  LLMSettings,
  LogResult,
  LogListResult,
  MemoryCandidatesResult,
  MemoryCleanupResult,
  MemoryDreamResult,
  MemoryInspectResult,
  MemoryLevelChangeResult,
  MemoryPromoteCandidatesResult,
  MemoryTransitionsResult,
  PersonCardData,
  ReviewFlagsResult,
  SendMessageResult,
  StreamEvent,
  UpdateClaimStateResult,
  UpdateConversationResult,
  UploadResult,
  VectorSearchResult,
} from "./types";

const BASE = import.meta.env.VITE_API_BASE_URL || "/api";

async function apiFetch<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...options?.headers },
    ...options,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: res.statusText }));
    throw new ApiError(res.status, err);
  }
  return res.json();
}

export class ApiError extends Error {
  constructor(
    public status: number,
    public detail: { error?: string; error_code?: string },
  ) {
    super(detail?.error || `API error ${status}`);
  }
}

/** Reject paths with traversal patterns as defense-in-depth. */
function validatePath(path: string): void {
  if (path.includes("..") || path.includes("~")) {
    throw new ApiError(400, { error: "Invalid file path" });
  }
}

function toQuery(params?: Record<string, string | number | boolean | undefined>): string {
  if (!params) return "";
  const entries = Object.entries(params).filter(([, v]) => v !== undefined);
  if (entries.length === 0) return "";
  const qs = new URLSearchParams(entries.map(([k, v]) => [k, String(v)])).toString();
  return `?${qs}`;
}

// ---------------------------------------------------------------------------
// Runtime type guards for SSE event parsing
// ---------------------------------------------------------------------------

const STREAM_EVENT_TYPES = new Set(["text_delta", "tool_call_start", "tool_result", "message_complete", "error"]);
const EXTRACT_STREAM_EVENT_TYPES = new Set(["progress", "claim", "complete", "error"]);

function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

function isStreamEvent(v: unknown): v is StreamEvent {
  return isRecord(v) && typeof v.type === "string" && STREAM_EVENT_TYPES.has(v.type);
}

function isExtractStreamEvent(v: unknown): v is ExtractStreamEvent {
  return isRecord(v) && typeof v.type === "string" && EXTRACT_STREAM_EVENT_TYPES.has(v.type);
}

// ---------------------------------------------------------------------------
// Shared SSE stream parser
// ---------------------------------------------------------------------------

async function parseSSEStream<T>(
  response: Response,
  typeGuard: (event: unknown) => event is T,
  onEvent: (event: T) => void,
  signal?: AbortSignal,
  onHeartbeat?: () => void,
): Promise<void> {
  if (!response.body) throw new ApiError(0, { error: "Empty response body" });
  const reader = response.body.getReader();
  const decoder = new TextDecoder();

  const parser = createParser({
    onEvent(message: EventSourceMessage) {
      onHeartbeat?.();
      try {
        const event = JSON.parse(message.data);
        if (typeGuard(event)) {
          onEvent(event);
        }
      } catch {
        // malformed SSE event — skip silently
      }
    },
    onComment(comment: string) {
      // SSE heartbeat comments (e.g. ": keepalive") signal liveness
      onHeartbeat?.();
    },
  });

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    if (signal?.aborted) break;

    parser.feed(decoder.decode(value, { stream: true }));
  }
}

// ---------------------------------------------------------------------------
// Shared SSE fetch + parse helper
// ---------------------------------------------------------------------------

async function fetchAndParseSSE<T>(
  path: string,
  body: Record<string, unknown>,
  typeGuard: (event: unknown) => event is T,
  onEvent: (event: T) => void,
  signal?: AbortSignal,
  onHeartbeat?: () => void,
): Promise<void> {
  const res = await fetch(`${BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });

  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: res.statusText }));
    throw new ApiError(res.status, err);
  }

  if (!res.body) throw new ApiError(0, { error: "Empty response body" });
  await parseSSEStream(res, typeGuard, onEvent, signal, onHeartbeat);
}

// ---------------------------------------------------------------------------
// Type-safe API functions matching backend endpoints
// ---------------------------------------------------------------------------

export const api = {
  // Health
  health: () =>
    apiFetch<{ status: string; version: string; database?: boolean }>(
      "/health",
    ),

  // Recall / Person
  getPersonCard: (
    name: string,
    params?: {
      max_claims?: number;
      include_session?: boolean;
      track_access?: boolean;
      limit_neighbor_claims?: number;
      include_timeline?: boolean;
      include_category_suggestions?: boolean;
      graph_depth?: number;
    },
  ): Promise<PersonCardData> =>
    apiFetch<PersonCardData>(`/persons/${encodeURIComponent(name)}/card${toQuery(params)}`).then(
      (raw) => ({
        ...raw,
        evidences: (raw.evidences ?? []).map(
          (e: { id: string; type?: string; captured_at?: string; source?: string; content?: string; created_at?: string }) => ({
            id: e.id,
            content: e.content,
            type: e.type ?? "unknown",
            source: e.source,
            created_at: e.created_at ?? e.captured_at ?? "",
          }),
        ),
      }),
    ),

  // SECURITY: Validate file_path before sending to server (defense in depth)
  ingestFile: (file_path: string, source_type = "file") => {
    validatePath(file_path);
    return apiFetch<ApiResponse>("/ingest", {
      method: "POST",
      body: JSON.stringify({ file_path, source_type }),
    });
  },

  // SECURITY: Validate file_paths before sending to server (defense in depth)
  batchIngestFiles: (file_paths: string[], source_type = "file") => {
    for (const p of file_paths) {
      validatePath(p);
    }
    return apiFetch<BatchIngestResult>("/ingest/batch", {
      method: "POST",
      body: JSON.stringify({ file_paths, source_type }),
    });
  },

  // Text ingestion — add text content as evidence
  addEvidenceText: (text: string, source_type = "text"): Promise<ApiResponse> =>
    apiFetch<ApiResponse>("/evidence/text", {
      method: "POST",
      body: JSON.stringify({ text, source_type }),
    }),

  // Evidence — backend returns { evidence: [...] }, map to { results: [...] }
  searchEvidence: async (
    query: string,
    params?: { source_type?: string; limit?: number; offset?: number },
  ): Promise<EvidenceSearchResult> => {
    const raw = await apiFetch<{
      success: boolean;
      count: number;
      has_more: boolean;
      offset: number;
      evidence: Array<{
        id: string;
        content: string;
        source: string;
        type: string;
        captured_at: string;
      }>;
    }>(`/evidence/search${toQuery({ query, ...params })}`);
    return {
      success: raw.success,
      count: raw.count,
      has_more: raw.has_more,
      offset: raw.offset,
      results: (raw.evidence ?? []).map((e) => ({
        id: e.id,
        content: e.content,
        type: e.type,
        source: e.source,
        created_at: e.captured_at,
        captured_at: e.captured_at,
      })),
    };
  },

  // Evidence — list / detail / delete
  evidenceList: (
    params?: {
      limit?: number;
      offset?: number;
      source_type?: string;
      since?: string;
      until?: string;
    },
  ): Promise<EvidenceListResult> =>
    apiFetch<EvidenceListResult>(`/evidence/list${toQuery(params)}`),

  evidenceDetail: (id: string): Promise<EvidenceDetailResult> =>
    apiFetch<EvidenceDetailResult>(`/evidence/${encodeURIComponent(id)}`),

  evidenceBatch: (ids: string[]): Promise<EvidenceBatchResult> =>
    apiFetch<EvidenceBatchResult>(`/evidence/batch${toQuery({ ids: ids.join(",") })}`),

  deleteEvidence: (id: string): Promise<DeleteEvidenceResult> =>
    apiFetch<DeleteEvidenceResult>(`/evidence/${encodeURIComponent(id)}`, {
      method: "DELETE",
    }),

  // Claims
  listClaims: (params?: {
    entity_key?: string;
    claim_type?: string;
    state?: string;
    memory_level?: string;
    limit?: number;
    offset?: number;
  }): Promise<ClaimsListResult> =>
    apiFetch<ClaimsListResult>(`/claims${toQuery(params)}`),

  searchClaims: (q: string, params?: {
    entity_key?: string;
    claim_type?: string;
    state?: string;
    limit?: number;
  }): Promise<ClaimsListResult> =>
    apiFetch<ClaimsListResult>(`/claims/search${toQuery({ q, ...params })}`),

  listPersons: (): Promise<{ persons: Array<{ person_id: string; display_name: string; aliases: string[]; claim_count: number; evidence_count: number }> }> =>
    apiFetch<{ persons: Array<{ person_id: string; display_name: string; aliases: string[]; claim_count: number; evidence_count: number }> }>("/identity/persons"),

  listClaimEntities: (params?: {
    prefix?: string;
    limit?: number;
  }): Promise<ClaimEntitiesResult> =>
    apiFetch<ClaimEntitiesResult>(`/claims/entities${toQuery(params)}`),

  claimStats: (): Promise<ClaimStatsResult> =>
    apiFetch<ClaimStatsResult>("/claims/stats"),

  claimDetail: (id: string): Promise<ClaimDetailResult> =>
    apiFetch<ClaimDetailResult>(`/claims/${encodeURIComponent(id)}`),

  updateClaimState: (id: string, state: string): Promise<UpdateClaimStateResult> =>
    apiFetch<UpdateClaimStateResult>(`/claims/${encodeURIComponent(id)}/state`, {
      method: "PATCH",
      body: JSON.stringify({ state }),
    }),

  addClaim: (body: { claim_type: string; entity_key: string; content: string; evidence_id: string; confidence?: number }): Promise<AddClaimResult> =>
    apiFetch<AddClaimResult>("/claims", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  claimsBatch: (
    ids: string[],
  ): Promise<ClaimsBatchResult> =>
    apiFetch<ClaimsBatchResult>(`/claims/batch?ids=${encodeURIComponent(ids.join(","))}`),

  batchUpdateClaimState: (
    claim_ids: string[],
    state: string,
  ): Promise<BatchUpdateClaimStateResult> =>
    apiFetch<BatchUpdateClaimStateResult>("/claims/batch-update-state", {
      method: "POST",
      body: JSON.stringify({ claim_ids, state }),
    }),

  batchDeleteClaims: (
    claim_ids: string[],
  ): Promise<BatchDeleteClaimsResult> =>
    apiFetch<BatchDeleteClaimsResult>("/claims/batch-delete", {
      method: "POST",
      body: JSON.stringify({ claim_ids }),
    }),

  batchDeleteEvidence: (
    evidence_ids: string[],
  ): Promise<BatchDeleteEvidenceResult> =>
    apiFetch<BatchDeleteEvidenceResult>("/evidence/batch-delete", {
      method: "POST",
      body: JSON.stringify({ evidence_ids }),
    }),

  // Claim audit & review flags
  claimAudit: (): Promise<ClaimAuditResult> =>
    apiFetch<ClaimAuditResult>("/claims/audit"),

  reviewClaimFlags: (params?: {
    dismiss_reason?: string;
    dry_run?: boolean;
  }): Promise<ReviewFlagsResult> =>
    apiFetch<ReviewFlagsResult>("/claims/review-flags", {
      method: "POST",
      body: JSON.stringify(params ?? {}),
    }),

  // Graph
  graphNeighbors: (claim_id: string, params?: { depth?: number; relation_type?: string }): Promise<GraphNeighborsResult> =>
    apiFetch<GraphNeighborsResult>(`/graph/neighbors${toQuery({ claim_id, ...params })}`),

  // Conversations
  listConversations: (params?: {
    person_key?: string;
    limit?: number;
    offset?: number;
  }): Promise<ConversationListResult> =>
    apiFetch<ConversationListResult>(`/conversations${toQuery(params)}`),

  createConversation: (body: {
    title: string;
    person_key?: string;
    memory_mode?: string;
  }): Promise<CreateConversationResult> =>
    apiFetch<CreateConversationResult>("/conversations", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  getConversation: (id: string): Promise<ConversationDetailResult> =>
    apiFetch<ConversationDetailResult>(`/conversations/${id}`),

  deleteConversation: (id: string): Promise<ApiResponse> =>
    apiFetch<ApiResponse>(`/conversations/${id}`, { method: "DELETE" }),

  updateConversation: (
    id: string,
    body: { title?: string; memory_mode?: string; is_pinned?: boolean },
  ): Promise<UpdateConversationResult> =>
    apiFetch<UpdateConversationResult>(`/conversations/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  sendMessage: (
    conversationId: string,
    content: string,
    files?: string[],
  ): Promise<SendMessageResult> =>
    apiFetch<SendMessageResult>(`/conversations/${conversationId}/messages`, {
      method: "POST",
      body: JSON.stringify({ content, ...(files?.length ? { files } : {}) }),
    }),

  getMessages: (
    conversationId: string,
    params?: { limit?: number; offset?: number },
  ): Promise<GetMessagesResult> =>
    apiFetch<GetMessagesResult>(`/conversations/${conversationId}/messages${toQuery(params)}`),

  // Extraction
  runExtraction: (body: ExtractRequest = {}): Promise<ExtractResponse> =>
    apiFetch<ExtractResponse>("/extract", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  previewExtraction: (
    body: ExtractRequest = {},
  ): Promise<ExtractPreviewResponse> =>
    apiFetch<ExtractPreviewResponse>("/extract/preview", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  // Extraction SSE streaming
  streamExtraction: (
    body: ExtractRequest,
    onEvent: (event: ExtractStreamEvent) => void,
    signal?: AbortSignal,
  ): Promise<void> =>
    fetchAndParseSSE("/extract/stream", { ...body }, isExtractStreamEvent, onEvent, signal),

  // Settings
  getLLMSettings: (): Promise<LLMSettings> =>
    apiFetch<LLMSettings>("/settings/llm"),

  updateLLMSettings: (body: LLMSettings): Promise<LLMSettings> =>
    apiFetch<LLMSettings>("/settings/llm", {
      method: "PUT",
      body: JSON.stringify(body),
    }),

  testLLMConnection: (provider?: string): Promise<{ success: boolean; provider: string; model: string; latency_ms?: number; error?: string }> =>
    apiFetch<{ success: boolean; provider: string; model: string; latency_ms?: number; error?: string }>("/settings/llm/test", {
      method: "POST",
      body: JSON.stringify({ provider }),
    }),

  llmHealth: (): Promise<{ configured: boolean; provider: string | null; model: string | null; base_url?: string; message: string }> =>
    apiFetch<{ configured: boolean; provider: string | null; model: string | null; base_url?: string; message: string }>("/settings/llm/health"),

  getDreamSettings: (): Promise<DreamSettings> =>
    apiFetch<DreamSettings>("/settings/dream"),

  updateDreamSettings: (body: DreamSettings): Promise<DreamSettings> =>
    apiFetch<DreamSettings>("/settings/dream", {
      method: "PUT",
      body: JSON.stringify(body),
    }),

  getRawToml: (): Promise<{ content: string; path: string }> =>
    apiFetch<{ content: string; path: string }>("/settings/toml"),

  updateRawToml: (content: string): Promise<{ success: boolean }> =>
    apiFetch<{ success: boolean }>("/settings/toml", {
      method: "PUT",
      body: JSON.stringify({ content }),
    }),

  // SECURITY: Validate path before sending to server (defense in depth)
  openFile: (path: string): Promise<{ success: boolean; path: string }> => {
    validatePath(path);
    return apiFetch<{ success: boolean; path: string }>("/settings/open-file", {
      method: "POST",
      body: JSON.stringify({ path }),
    });
  },

  getDataDir: (): Promise<{
    success: boolean;
    data_dir: string;
    uploads_dir: string;
    exports_dir: string;
    db_dir: string;
    uploads_exists: boolean;
    exports_exists: boolean;
  }> => apiFetch<{ success: boolean; data_dir: string; uploads_dir: string; exports_dir: string; db_dir: string; uploads_exists: boolean; exports_exists: boolean }>("/settings/data-dir"),

  // Upload
  uploadFile: (file: File): Promise<UploadResult> => {
    const formData = new FormData();
    formData.append("file", file);
    return fetch(`${BASE}/upload`, {
      method: "POST",
      body: formData,
      // Do NOT set Content-Type header; the browser will set it with the correct boundary
    }).then(async (res) => {
      if (!res.ok) {
        const err = await res.json().catch(() => ({ error: res.statusText }));
        throw new ApiError(res.status, err);
      }
      return res.json();
    });
  },

  // Logs
  getLogs: (params?: { limit?: number; level?: string }): Promise<LogResult> =>
    apiFetch<LogResult>(`/logs${toQuery(params)}`),

  listLogFiles: (): Promise<LogListResult> =>
    apiFetch<LogListResult>("/logs/list"),

  clearLog: (): Promise<ClearLogResult> =>
    apiFetch<ClearLogResult>("/logs/clear", { method: "POST" }),

  deleteLogFile: (filename: string): Promise<DeleteLogFileResult> =>
    apiFetch<DeleteLogFileResult>(`/logs/${encodeURIComponent(filename)}`, { method: "DELETE" }),

  // Database
  dbStatus: (): Promise<DbStatus> =>
    apiFetch<DbStatus>("/db/status"),

  dbDashboard: (): Promise<DashboardData> =>
    apiFetch<DashboardData>("/db/dashboard"),

  dbDoctor: (): Promise<DoctorResult> =>
    apiFetch<DoctorResult>("/db/doctor"),

  // SECURITY: Validate backup_path before sending to server (defense in depth)
  dbRestore: (backup_path: string): Promise<DbRestoreResult> => {
    validatePath(backup_path);
    return apiFetch<DbRestoreResult>("/db/restore", {
      method: "POST",
      body: JSON.stringify({ backup_path, confirm: "RESTORE" }),
    });
  },

  dbCleanup: (dry_run?: boolean): Promise<DbCleanupResult> =>
    apiFetch<DbCleanupResult>("/db/cleanup", {
      method: "POST",
      body: JSON.stringify({ dry_run: dry_run ?? false }),
    }),

  // Memory
  memoryPromote: (body: { claim_id: string; to_level?: string }): Promise<MemoryLevelChangeResult> =>
    apiFetch<MemoryLevelChangeResult>("/memory/promote", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  memoryDemote: (body: { claim_id: string; to_level?: string }): Promise<MemoryLevelChangeResult> =>
    apiFetch<MemoryLevelChangeResult>("/memory/demote", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  memoryCleanup: (body?: { level?: string; days_no_access?: number }): Promise<MemoryCleanupResult> =>
    apiFetch<MemoryCleanupResult>("/memory/cleanup", {
      method: "POST",
      body: JSON.stringify(body ?? {}),
    }),

  memoryDream: (body?: { halflife_days?: number; outdated_threshold?: number; dry_run?: boolean }): Promise<MemoryDreamResult> =>
    apiFetch<MemoryDreamResult>("/memory/dream", {
      method: "POST",
      body: JSON.stringify(body ?? {}),
    }),

  memoryCandidates: (params: { action: string; limit?: number }): Promise<MemoryCandidatesResult> =>
    apiFetch<MemoryCandidatesResult>(`/memory/candidates${toQuery(params)}`),

  memoryPromoteCandidates: (body?: { limit?: number; dry_run?: boolean }): Promise<MemoryPromoteCandidatesResult> =>
    apiFetch<MemoryPromoteCandidatesResult>("/memory/promote-candidates", {
      method: "POST",
      body: JSON.stringify(body ?? {}),
    }),

  memoryInspect: (claimId: string): Promise<MemoryInspectResult> =>
    apiFetch<MemoryInspectResult>(`/memory/inspect/${encodeURIComponent(claimId)}`),

  memoryTransitions: (params?: { claim_id?: string; reason?: string; limit?: number; days?: number; since?: string; until?: string }): Promise<MemoryTransitionsResult> =>
    apiFetch<MemoryTransitionsResult>(`/memory/transitions${toQuery(params)}`),

  // Graph
  graphStats: (): Promise<GraphStatsResult> =>
    apiFetch<GraphStatsResult>("/graph/stats"),

  graphAudit: (): Promise<GraphAuditResult> =>
    apiFetch<GraphAuditResult>("/graph/audit"),

  graphPrune: (params?: { min_confidence?: number; dry_run?: boolean }): Promise<GraphPruneResult> =>
    apiFetch<GraphPruneResult>("/graph/prune", {
      method: "POST",
      body: JSON.stringify(params ?? { min_confidence: 0.1 }),
    }),

  graphExplain: (params: { claim_id: string; depth?: number; relation_type?: string }): Promise<GraphExplainResult> =>
    apiFetch<GraphExplainResult>(`/graph/explain${toQuery(params)}`),

  graphConflicts: (params: { claim_id: string; depth?: number }): Promise<GraphConflictsResult> =>
    apiFetch<GraphConflictsResult>(`/graph/conflicts${toQuery(params)}`),

  graphPaths: (params: { source_claim_id: string; target_claim_id: string; depth?: number; max_paths?: number }): Promise<GraphPathsResult> =>
    apiFetch<GraphPathsResult>(`/graph/paths${toQuery(params)}`),

  addRelation: (body: { source_claim_id: string; target_claim_id: string; relation_type: string; confidence?: number; evidence_ids?: string }): Promise<AddRelationResult> =>
    apiFetch<AddRelationResult>("/graph/relations", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  evidenceVectorSearch: (query: string, limit?: number): Promise<VectorSearchResult> =>
    apiFetch<VectorSearchResult>("/evidence/vector-search", {
      method: "POST",
      body: JSON.stringify({ query, ...(limit !== undefined ? { limit } : {}) }),
    }),

  // Export (frontend-only formatting)
  exportConversation: async (
    conversationId: string,
    format: "json" | "markdown",
  ): Promise<{ filename: string; content: string; mime: string }> => {
    const detail = await apiFetch<ConversationDetailResult>(`/conversations/${conversationId}`);
    const { conversation, messages } = detail;
    const safeTitle = (conversation.title || "conversation").replace(/[^a-zA-Z0-9_\-一-鿿]/g, "_");

    if (format === "json") {
      return {
        filename: `${safeTitle}.json`,
        content: JSON.stringify({ conversation, messages }, null, 2),
        mime: "application/json",
      };
    }

    // Markdown format
    const lines: string[] = [
      `# ${conversation.title}`,
      "",
      `- **ID**: ${conversation.id}`,
      `- **Memory Mode**: ${conversation.memory_mode}`,
      `- **Created**: ${conversation.created_at}`,
      `- **Updated**: ${conversation.updated_at}`,
      "",
      "---",
      "",
    ];
    if (conversation.person_key) {
      lines.splice(4, 0, `- **Person**: ${conversation.person_key}`);
    }
    for (const msg of messages) {
      const role = msg.role === "user" ? "**User**" : msg.role === "assistant" ? "**Assistant**" : `**${msg.role}**`;
      lines.push(`### ${role}  `, `*${msg.created_at}*`, "", msg.content, "");
    }
    return {
      filename: `${safeTitle}.md`,
      content: lines.join("\n"),
      mime: "text/markdown",
    };
  },
};

export function sendMessageStream(
  conversationId: string,
  content: string,
  onEvent: (event: StreamEvent) => void,
  signal?: AbortSignal,
  files?: string[],
  settings?: Record<string, unknown>,
  onHeartbeat?: () => void,
): Promise<void> {
  const body: Record<string, unknown> = { content };
  if (files?.length) body.files = files;
  if (settings && Object.keys(settings).length > 0) {
    body.settings = settings;
  }
  return fetchAndParseSSE(
    `/conversations/${conversationId}/stream`,
    body,
    isStreamEvent,
    onEvent,
    signal,
    onHeartbeat,
  );
}
