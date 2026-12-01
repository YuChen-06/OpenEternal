/** Shared TypeScript interfaces for OpenEternal frontend. */

// ---------------------------------------------------------------------------
// Core domain types (matching backend payloads)
// ---------------------------------------------------------------------------

export interface Claim {
  id: string;
  claim_type: string;
  entity_key: string;
  content: string;
  confidence: number;
  evidence_ids?: string[];
  state?: string;
  memory_level?: string;
  created_at?: string;
}

export interface Evidence {
  id: string;
  content?: string;
  type: string;
  source?: string;
  created_at: string;
  captured_at?: string;
  score?: number;
  person_key?: string;
}

// ---------------------------------------------------------------------------
// API response wrappers
// ---------------------------------------------------------------------------

export interface ApiResponse {
  success: boolean;
  error?: string;
  error_code?: string;
}

export interface TimelineBucket {
  bucket: string;
  granularity: string;
  first_captured_at?: string;
  last_captured_at?: string;
  evidence_ids?: string[];
  claim_ids?: string[];
  claim_count?: number;
  evidence_count?: number;
}

interface CategorySuggestion {
  entity_key: string;
  category_type: string;
  label: string;
  support_claim_ids?: string[];
  support_evidence_ids?: string[];
  support_claim_count?: number;
  support_evidence_count?: number;
}

export interface PersonCardData extends ApiResponse {
  person_key?: string;
  display_name?: string;
  aliases?: string[];
  claim_count?: number;
  evidence_count?: number;
  claims?: Claim[];
  evidences?: Evidence[];
  timeline?: TimelineBucket[];
  timeline_bucket_count?: number;
  category_suggestions?: CategorySuggestion[];
}

export interface ClaimsListResult extends ApiResponse {
  count?: number;
  total_count?: number;
  has_more?: boolean;
  offset?: number;
  claims?: Claim[];
}

export interface EvidenceSearchResult extends ApiResponse {
  count?: number;
  has_more?: boolean;
  offset?: number;
  results?: Evidence[];
}

// ---------------------------------------------------------------------------
// Claim detail (full single claim)
// ---------------------------------------------------------------------------

interface ClaimDetail {
  id: string;
  claim_type: string;
  entity_key: string;
  content: string;
  confidence: number;
  evidence_ids: string[];
  state: string;
  memory_level: string;
  access_count: number;
  last_accessed_at: string | null;
  expires_at: string | null;
  promoted_from: string | null;
  created_at: string;
  superseded_by: string | null;
  metadata: Record<string, unknown>;
}

export interface ClaimDetailResult extends ApiResponse {
  claim: ClaimDetail;
}

export interface ClaimStatsResult extends ApiResponse {
  total: number;
  by_state: Record<string, number>;
  by_namespace: Record<string, number>;
  by_claim_type: Record<string, number>;
  top_entity_keys: Array<{ entity_key: string; count: number }>;
  confidence_distribution: { high: number; medium: number; low: number };
  by_memory_level: Record<string, number>;
}

export interface UpdateClaimStateResult extends ApiResponse {
  claim_id: string;
  new_state: string;
}

export interface ClaimAuditResult extends ApiResponse {
  orphan_claims: Array<{
    claim_id: string;
    entity_key: string;
    claim_type: string;
    content_preview: string;
  }>;
  orphan_count: number;
  flagged_summary: {
    total_flagged: number;
    by_claim_type: Record<string, number>;
    confidence_distribution: { low: number; mid: number; high: number };
    by_reason: Record<string, number>;
  };
}

export interface ReviewFlagsResult extends ApiResponse {
  summary: {
    total_flagged: number;
    by_claim_type: Record<string, number>;
    confidence_distribution: { low: number; mid: number; high: number };
    by_reason: Record<string, number>;
  };
  cleanup: {
    total_flagged_low_conf: number;
    superseded: number;
    dry_run: boolean;
    min_confidence: number;
    claim_ids: string[];
  };
  dismiss: {
    reason_category: string;
    new_state: string;
    matched: number;
    updated: number;
    dry_run: boolean;
    claim_ids: string[];
  } | null;
}

// ---------------------------------------------------------------------------
// Evidence list / detail
// ---------------------------------------------------------------------------

export interface EvidenceListItem {
  id: string;
  content: string;
  source: string;
  type: string;
  captured_at: string;
  ingested_at: string;
  is_deleted: boolean;
  deleted_at: string | null;
}

export interface EvidenceListResult extends ApiResponse {
  total: number;
  count: number;
  offset: number;
  has_more: boolean;
  evidence: EvidenceListItem[];
}

interface EvidenceDetail {
  id: string;
  content: string;
  source: string;
  type: string;
  captured_at: string;
  ingested_at: string;
  is_deleted: boolean;
  deleted_at: string | null;
  metadata: Record<string, unknown>;
}

export interface EvidenceDetailResult extends ApiResponse {
  evidence: EvidenceDetail;
}

export interface DeleteEvidenceResult extends ApiResponse {
  evidence_id: string;
  is_deleted: boolean;
  deleted_at: string;
  changed: boolean;
}

export interface VectorSearchResult extends ApiResponse {
  query: string;
  count: number;
  results: Array<{
    id: string;
    type: string;
    source: string;
    captured_at: string;
    content: string;
    score: number;
  }>;
}

// ---------------------------------------------------------------------------
// DB status
// ---------------------------------------------------------------------------

export interface DbStatus extends ApiResponse {
  database: boolean;
  evidence_count: number;
  claim_count: number;
  relation_count: number;
  person_count: number;
  coverage_pct: number;
  table_sizes: Record<string, number>;
  last_extraction: string | null;
  recent_errors_24h: number;
  db_file_size_bytes: number | null;
  counts?: Record<string, number>;
  schema_version?: number;
  pragmas?: Record<string, unknown>;
}

export interface DoctorResult extends ApiResponse {
  ok: boolean;
  db_path?: string;
  schema_version: number | null;
  tables: Record<string, number>;
  counts: Record<string, number>;
  evidence_audits: Record<string, unknown>;
  claim_relations_audit: Record<string, unknown>;
  identity_audit: Record<string, unknown>;
  pragmas: Record<string, unknown>;
  warnings: string[];
  consistency: {
    orphan_claims_count: number;
    orphan_claims_sample: unknown[];
    broken_refs_count: number;
    broken_refs_sample: unknown[];
  };
  person_coverage: {
    evidence_with_person: number;
    total_active_evidence: number;
    coverage_pct: number;
  };
}

// ---------------------------------------------------------------------------
// Dashboard
// ---------------------------------------------------------------------------

export interface DashboardData extends ApiResponse {
  quality: {
    total_claims: number;
    avg_confidence: number;
    claim_type_distribution: Record<string, number>;
    confidence_distribution: { high: number; medium: number; low: number };
  };
  activity: {
    last_extraction: string | null;
    last_evidence: string | null;
    last_dream: string | null;
    recent_errors_24h: number;
    total_evidence: number;
  };
}

// ---------------------------------------------------------------------------
// Chat / Conversation types
// ---------------------------------------------------------------------------

export interface Conversation {
  id: string;
  title: string;
  person_key: string | null;
  memory_mode: string;
  is_pinned: boolean;
  created_at: string;
  updated_at: string;
  message_count?: number;
  last_message_preview?: string;
}

export interface ChatMessage {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "system" | "tool";
  content: string;
  /** Server file URLs attached to this message (e.g. /api/files/...) */
  files?: string[];
  tool_calls: ToolCallData[] | null;
  tool_call_id: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface ToolCallData {
  id: string;
  type: string;
  function: {
    name: string;
    arguments: string;
  };
}

export interface ConversationListResult extends ApiResponse {
  conversations: Conversation[];
}

export interface ConversationDetailResult extends ApiResponse {
  conversation: Conversation;
  messages: ChatMessage[];
}

export interface SendMessageResult extends ApiResponse {
  message_id: string;
  content: string;
  tool_calls_made: Array<{ name: string; arguments: Record<string, unknown>; result: string }>;
}

export interface StreamEvent {
  type: "text_delta" | "tool_call_start" | "tool_result" | "message_complete" | "error";
  content?: string;
  tool_name?: string;
  tool_call_id?: string;
  tool_result?: string;
  message_id?: string;
}

export interface ExtractStreamEvent {
  type: "progress" | "claim" | "complete" | "error";
  completed?: number;
  total?: number;
  claims_so_far?: number;
  entity_key?: string;
  content?: string;
  confidence?: number;
  evidence_processed?: number;
  claims_extracted?: number;
  claims_merged?: number;
  claims_blocked?: number;
  claims_flagged?: number;
  llm_failures?: number;
  duration_seconds?: number;
}

// ---------------------------------------------------------------------------
// Settings types
// ---------------------------------------------------------------------------

export interface LLMProviderConfig {
  base_url: string;
  model: string;
  api_key?: string | null;
  temperature?: number | null;
  extra_body?: Record<string, unknown> | null;
}

export interface LLMSettings {
  default_provider: string;
  providers: Record<string, LLMProviderConfig>;
}

export interface DreamSettings {
  trigger_mode: string;
  idle_minutes: number;
  cron: string;
  halflife_days: number;
}

// ---------------------------------------------------------------------------
// Graph types
// ---------------------------------------------------------------------------

export interface GraphRelation {
  id: string;
  source: string;
  target: string;
  type: string;
  confidence: number;
}

interface GraphConflict {
  relation_id: string;
  confidence: number;
}

export interface GraphNeighborsResult {
  claim_id: string;
  depth: number;
  relation_count: number;
  conflict_count: number;
  relations: GraphRelation[];
  conflicts: GraphConflict[];
}

export interface GraphStatsResult extends ApiResponse {
  total_claims: number;
  total_relations: number;
  by_type: Record<string, number>;
  avg_confidence: number | null;
  top_connected: Array<{ id: string; entity_key: string; count: number }>;
  orphan_claims: number;
  top_entities?: Array<{ entity_key: string; claim_count: number; relation_count?: number }>;
  recent_activity?: Record<string, unknown>;
}

export interface GraphAuditResult extends ApiResponse {
  low_confidence_count: number;
  contradictions_count: number;
  no_evidence_count: number;
  total_relations: number;
}

export interface GraphPruneResult extends ApiResponse {
  action: string;
  pruned_count: number;
  remaining_count: number;
  threshold: number;
}

export interface GraphExplainResult extends ApiResponse {
  claim_id: string;
  depth: number;
  relation_type: string | null;
  explanation_count: number;
  explanations: Record<string, unknown>[];
}

export interface GraphConflictsResult extends ApiResponse {
  claim_id: string;
  depth: number;
  conflict_count: number;
  conflict_group_count: number;
  conflict_groups: Record<string, unknown>[];
  conflicts: Record<string, unknown>[];
}

export interface GraphPathsResult extends ApiResponse {
  source_claim_id: string;
  target_claim_id: string;
  depth: number;
  max_paths: number;
  path_count: number;
  paths: Record<string, unknown>[];
}

export interface AddRelationResult extends ApiResponse {
  id: string;
  created: boolean;
  updated: boolean;
  relation: {
    id: string;
    source_claim_id: string;
    target_claim_id: string;
    relation_type: string;
    confidence: number;
    evidence_ids: string[];
    inferred_by: string;
    created_at: string;
    updated_at: string;
  };
}

// ---------------------------------------------------------------------------
// Extraction types
// ---------------------------------------------------------------------------

export interface ExtractRequest {
  limit?: number;
  source_type?: string;
  self_only?: boolean;
  since?: string;
  until?: string;
  skip_claimed_evidence?: boolean;
  min_content_length?: number;
  fuzzy_dedup?: boolean;
  prompt_profile?: string;
  resolve_conflicts?: boolean;
  person_key?: string;
  context_window?: number;
  no_system_prompt?: boolean;
  auto_group_by_person?: boolean;
  pre_extract_entities?: boolean;
  min_score?: number;
  min_confidence?: number;
  conversation_id?: string;
}

export interface ExtractResponse extends ApiResponse {
  evidence_processed: number;
  claims_extracted: number;
  claims_merged: number;
  claims_blocked: number;
  claims_flagged: number;
  llm_failures: number;
  persons_processed: number;
  duration_seconds: number;
}

export interface EvidencePreviewItem {
  id: string;
  content_preview: string;
  source: string;
  type: string;
  captured_at: string;
  content_length: number;
}

export interface ExtractPreviewResponse extends ApiResponse {
  evidence_count: number;
  evidence: EvidencePreviewItem[];
}

export interface ExtractionHistoryEntry {
  id: string;
  timestamp: number;
  request: ExtractRequest;
  result: ExtractResponse | null;
  streamEvents: ExtractStreamEvent[];
}

// ---------------------------------------------------------------------------
// Memory result types
// ---------------------------------------------------------------------------

export interface MemoryLevelChangeResult extends ApiResponse {
  changed: boolean;
  claim_id: string;
  from_level: string;
  to_level: string;
}

export interface MemoryDreamResult extends ApiResponse {
  action: string;
  dry_run: boolean;
  dedup_merged: number;
  dedup_superseded: number;
  decay_applied: number;
  decay_outdated: number;
}

export interface MemoryCandidatesResult extends ApiResponse {
  action: string;
  count: number;
  candidates: Record<string, unknown>[];
}

export interface MemoryPromoteCandidatesResult extends ApiResponse {
  action: string;
  dry_run: boolean;
  limit: number;
  evaluated: number;
  promoted_count: number;
  unchanged_count: number;
  skipped_count: number;
  promoted: Record<string, unknown>[];
  unchanged: Record<string, unknown>[];
  skipped: Record<string, unknown>[];
}

export interface MemoryInspectResult extends ApiResponse {
  claim: Record<string, unknown>;
  [key: string]: unknown;
}

export interface MemoryTransitionsResult extends ApiResponse {
  count: number;
  transitions: Array<{
    id: string;
    claim_id: string;
    from_level: string;
    to_level: string;
    reason: string;
    triggered_by: string;
    decision_basis: Record<string, unknown>;
    created_at: string;
  }>;
}

export interface MemoryCleanupResult extends ApiResponse {
  action: string;
  level: string;
  [key: string]: unknown;
}

export interface AddClaimResult extends ApiResponse {
  claim_id: string;
  claim_type: string;
  entity_key: string;
  content: string;
  confidence: number;
  evidence_ids: string[];
}

// ---------------------------------------------------------------------------
// Batch ingest / batch operations
// ---------------------------------------------------------------------------

interface BatchIngestResultItem {
  file_path: string;
  success: boolean;
  evidence_id?: string;
  error?: string;
}

export interface BatchIngestResult extends ApiResponse {
  total: number;
  success_count: number;
  failure_count: number;
  results: BatchIngestResultItem[];
}

export interface EvidenceBatchResult extends ApiResponse {
  evidence: EvidenceDetail[];
  found: number;
  requested: number;
}

export interface ClaimEntitiesResult extends ApiResponse {
  entities: Array<{ entity_key: string; claim_count: number }>;
  count: number;
}

export interface ClaimsBatchResult extends ApiResponse {
  claims: Claim[];
  found: number;
  requested: number;
}

export interface BatchUpdateClaimStateResult extends ApiResponse {
  updated_count: number;
  requested_count: number;
  new_state: string;
}

export interface BatchDeleteClaimsResult extends ApiResponse {
  deleted_count: number;
  requested_count: number;
}

export interface BatchDeleteEvidenceResult extends ApiResponse {
  deleted_count: number;
  requested_count: number;
}

// ---------------------------------------------------------------------------
// DB operations
// ---------------------------------------------------------------------------

export type DbRestoreResult = ApiResponse;

export interface DbCleanupResult extends ApiResponse {
  dry_run: boolean;
  evidence_deleted: number;
  claims_deleted: number;
  relations_deleted: number;
  total_deleted: number;
}

// ---------------------------------------------------------------------------
// Log operations
// ---------------------------------------------------------------------------

export interface ClearLogResult extends ApiResponse {
  message: string;
}

export interface DeleteLogFileResult extends ApiResponse {
  message: string;
}

// ---------------------------------------------------------------------------
// Conversation mutation results
// ---------------------------------------------------------------------------

export interface CreateConversationResult extends ApiResponse {
  conversation: Conversation;
}

export interface UpdateConversationResult extends ApiResponse {
  conversation: Conversation;
}

export interface GetMessagesResult extends ApiResponse {
  messages: ChatMessage[];
}

// ---------------------------------------------------------------------------
// Upload types
// ---------------------------------------------------------------------------

export interface UploadResult {
  id: string;
  filename: string;
  stored_name: string;
  url: string;
  size: number;
  mime_type: string;
}

// ---------------------------------------------------------------------------
// Log types
// ---------------------------------------------------------------------------

export interface LogResult {
  lines: string[];
  total: number;
  path: string;
}

interface LogFileInfo {
  name: string;
  path: string;
  size_bytes: number;
  modified_at: number;
}

export interface LogListResult {
  success: boolean;
  files: LogFileInfo[];
  log_dir: string;
}

// ---------------------------------------------------------------------------
// UI constants
// ---------------------------------------------------------------------------

export const SOURCE_TYPES = ["", "file", "wechat", "manual", "web", "api"] as const;

export const SOURCE_COLORS: Record<string, string> = {
  file: "bg-blue-100 text-blue-800 dark:bg-blue-900/30 dark:text-blue-300",
  chat: "bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-300",
  manual: "bg-purple-100 text-purple-800 dark:bg-purple-900/30 dark:text-purple-300",
  web: "bg-amber-100 text-amber-800 dark:bg-amber-900/30 dark:text-amber-300",
  api: "bg-violet-100 text-violet-800 dark:bg-violet-900/30 dark:text-violet-300",
  vector: "bg-cyan-100 text-cyan-800 dark:bg-cyan-900/30 dark:text-cyan-300",
};

export const CLAIM_TYPE_COLORS: Record<string, string> = {
  fact: "bg-blue-100 text-blue-800 dark:bg-blue-900/30 dark:text-blue-300",
  preference: "bg-purple-100 text-purple-800 dark:bg-purple-900/30 dark:text-purple-300",
  opinion: "bg-amber-100 text-amber-800 dark:bg-amber-900/30 dark:text-amber-300",
  relation: "bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-300",
  identity: "bg-indigo-100 text-indigo-800 dark:bg-indigo-900/30 dark:text-indigo-300",
};
