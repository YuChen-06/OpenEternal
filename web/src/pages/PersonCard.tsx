import { useState, useEffect, useRef, useMemo, type FormEvent } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "../lib/api";
import { useT } from "../lib/i18n";
import type { ChatMessage as ChatMessageType, Claim, TimelineBucket } from "../lib/types";
import ClaimList from "../components/ClaimList";
import EvidenceList from "../components/EvidenceList";
import TabBar from "../components/TabBar";
import ChatMessage from "../components/ChatMessage";
import { useChatMessages } from "../hooks/useChatMessages";
import ChatInput, { type SendPayload } from "../components/ChatInput";
import Spinner from "../components/Spinner";
import ErrorBanner from "../components/ErrorBanner";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../components/ui/select";
import { toast } from "sonner";
import { Clock, Calendar } from "lucide-react";

const CLAIM_TYPES = ["fact", "preference", "identity", "relation", "event", "opinion"] as const;
const MEMORY_LEVELS = ["", "session", "working", "long_term"] as const;

export default function PersonCard() {
  const t = useT();
  const { name } = useParams<{ name: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [searchValue, setSearchValue] = useState("");
  const [activeTab, setActiveTab] = useState("claims");
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [pendingMessage, setPendingMessage] = useState<SendPayload | null>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  // Claim filter state (client-side only)
  const [filterClaimType, setFilterClaimType] = useState("");
  const [filterConfMin, setFilterConfMin] = useState("");
  const [filterConfMax, setFilterConfMax] = useState("");
  const [filterMemoryLevel, setFilterMemoryLevel] = useState("");
  const [filterCategoryEntityKey, setFilterCategoryEntityKey] = useState("");

  const TABS = useMemo(() => [
    { key: "claims", label: t("person.tab.claims") },
    { key: "timeline", label: t("person.tab.timeline") },
    { key: "evidence", label: t("person.tab.evidence") },
    { key: "chat", label: t("person.tab.chat") },
  ], [t]);

  const {
    data: response,
    isLoading,
    isError,
    error,
    refetch,
  } = useQuery({
    queryKey: ["personCard", name],
    queryFn: () => api.getPersonCard(name!, {
      include_timeline: true,
      include_category_suggestions: true,
      graph_depth: 2,
    }),
    enabled: !!name,
  });

  const personKey = name ? `person:${name}` : undefined;

  const { data: convList } = useQuery({
    queryKey: ["personConversations", personKey],
    queryFn: () => api.listConversations({ person_key: personKey, limit: 10 }),
    enabled: !!personKey && activeTab === "chat",
  });

  const { data: convDetail } = useQuery({
    queryKey: ["conversation", activeConvId],
    queryFn: () => api.getConversation(activeConvId!),
    enabled: !!activeConvId,
  });

  const personMessages: ChatMessageType[] = convDetail?.messages ?? [];
  const processedPersonMessages = useChatMessages(personMessages);

  // Client-side claim filtering
  const filteredClaims = useMemo(() => {
    const allClaims: Claim[] = response?.claims ?? [];
    if (!filterClaimType && !filterConfMin && !filterConfMax && !filterMemoryLevel && !filterCategoryEntityKey) {
      return allClaims;
    }
    return allClaims.filter((c) => {
      if (filterClaimType && c.claim_type !== filterClaimType) return false;
      const confMin = filterConfMin ? parseFloat(filterConfMin) : 0;
      const confMax = filterConfMax ? parseFloat(filterConfMax) : 1;
      if (filterConfMin && c.confidence < confMin) return false;
      if (filterConfMax && c.confidence > confMax) return false;
      if (filterMemoryLevel && c.memory_level !== filterMemoryLevel) return false;
      return true;
    }).filter((c) => {
      if (!filterCategoryEntityKey) return true;
      return c.entity_key === filterCategoryEntityKey;
    });
  }, [response?.claims, filterClaimType, filterConfMin, filterConfMax, filterMemoryLevel, filterCategoryEntityKey]);

  const hasActiveFilters = filterClaimType || filterConfMin || filterConfMax || filterMemoryLevel || filterCategoryEntityKey;

  function resetFilters() {
    setFilterClaimType("");
    setFilterConfMin("");
    setFilterConfMax("");
    setFilterMemoryLevel("");
    setFilterCategoryEntityKey("");
  }

  const createConvMutation = useMutation({
    mutationFn: () =>
      api.createConversation({
        title: `${name} ${t("person.tab.chat")}`,
        person_key: personKey,
      }),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ["personConversations", personKey] });
      const newId = data.conversation.id;
      setActiveConvId(newId);
      if (pendingMessage) {
        const payload = pendingMessage;
        setPendingMessage(null);
        setTimeout(() => sendMutation.mutate(payload), 0);
      }
    },
    onError: (err: Error) => {
      toast.error(t("person.chat.create_failed", { msg: err.message }));
      setPendingMessage(null);
    },
  });

  const sendMutation = useMutation({
    mutationFn: async (payload: SendPayload) => {
      let fileUrls: string[] = [];
      if (payload.files.length > 0) {
        const results = await Promise.all(payload.files.map((f) => api.uploadFile(f)));
        fileUrls = results.map((r) => r.url);
      }
      return api.sendMessage(activeConvId!, payload.content, fileUrls.length > 0 ? fileUrls : undefined);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["conversation", activeConvId] });
      queryClient.invalidateQueries({ queryKey: ["personConversations", personKey] });
    },
    onError: (err: Error) => {
      toast.error(t("person.chat.send_failed", { msg: err.message }));
    },
  });

  // Memory level promote / demote mutations
  const promoteMutation = useMutation({
    mutationFn: (claimId: string) => api.memoryPromote({ claim_id: claimId }),
    onSuccess: () => {
      toast.success(t("person.memory.promote_success"));
      queryClient.invalidateQueries({ queryKey: ["personCard", name] });
    },
    onError: (err: Error) => {
      toast.error(t("person.memory.promote_error", { msg: err.message }));
    },
  });

  const demoteMutation = useMutation({
    mutationFn: (claimId: string) => api.memoryDemote({ claim_id: claimId }),
    onSuccess: () => {
      toast.success(t("person.memory.demote_success"));
      queryClient.invalidateQueries({ queryKey: ["personCard", name] });
    },
    onError: (err: Error) => {
      toast.error(t("person.memory.demote_error", { msg: err.message }));
    },
  });

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [convDetail?.messages]);

  function handleSearch(e: FormEvent) {
    e.preventDefault();
    const trimmed = searchValue.trim();
    if (trimmed) {
      navigate(`/person/${encodeURIComponent(trimmed)}`);
      setSearchValue("");
    }
  }

  function handleTabChange(key: string) {
    setActiveTab(key);
    if (key === "chat" && !activeConvId && convList?.conversations?.length) {
      setActiveConvId(convList.conversations[0].id);
    }
  }

  function handleSend(payload: SendPayload) {
    if (!activeConvId) {
      setPendingMessage(payload);
      createConvMutation.mutate();
    } else {
      sendMutation.mutate(payload);
    }
  }

  const is404 = isError && error instanceof ApiError && error.status === 404;

  if (!name) {
    return <p className="text-sm text-muted-foreground">{t("person.not_found")}</p>;
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      {/* Search bar */}
      <form onSubmit={handleSearch} className="flex gap-2">
        <label htmlFor="person-search" className="sr-only">
          {t("person.search_label")}
        </label>
        <Input
          id="person-search"
          type="text"
          value={searchValue}
          onChange={(e) => setSearchValue(e.target.value)}
          placeholder={t("person.search_placeholder")}
          className="flex-1"
        />
        <Button type="submit">{t("person.view")}</Button>
      </form>

      {/* Loading */}
      {isLoading && (
        <div className="flex items-center justify-center py-16">
          <Spinner />
        </div>
      )}

      {/* Error */}
      {!isLoading && isError && (
        <div role="alert">
          {is404 ? (
            <ErrorBanner message={t("person.not_found_error", { name })} />
          ) : (
            <ErrorBanner
              message={t("person.load_error", { msg: error instanceof Error ? error.message : t("person.unknown_error") })}
              retry={() => refetch()}
            />
          )}
        </div>
      )}

      {/* API returned success: false */}
      {!isLoading && response && !response.success && (
        <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-4 text-sm text-amber-700 dark:border-amber-400/30 dark:bg-amber-400/10 dark:text-amber-400">
          {t("person.server_error", { msg: response.error ?? t("person.unknown_error") })}
        </div>
      )}

      {/* Person card content */}
      {!isLoading && response?.success && (() => {
        const card = response;
        return (
          <>
            <header className="rounded-lg border border-border bg-card p-6 shadow-sm">
              <h2 className="text-2xl font-bold tracking-tight">
                {card.display_name ?? name}
              </h2>
              {card.aliases && card.aliases.length > 0 && (
                <p className="mt-1 text-sm text-muted-foreground">
                  {t("person.aliases", { aliases: card.aliases.join(", ") })}
                </p>
              )}
              <div className="mt-4 flex gap-4 text-sm text-muted-foreground">
                <span>
                  {t("person.claims_count")} <strong className="text-foreground">{card.claim_count ?? 0}</strong>
                </span>
                <span>
                  {t("person.evidence_count")} <strong className="text-foreground">{card.evidence_count ?? 0}</strong>
                </span>
              </div>

              {/* Category suggestions */}
              {card.category_suggestions && card.category_suggestions.length > 0 && (
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <span className="text-xs font-medium text-muted-foreground">{t("person.category.filter_hint")}:</span>
                  {card.category_suggestions.map((cat) => (
                    <button
                      key={cat.entity_key}
                      type="button"
                      aria-pressed={filterCategoryEntityKey === cat.entity_key}
                      aria-label={t("person.category.filter", { name: cat.label })}
                      onClick={() => {
                        setFilterCategoryEntityKey(
                          filterCategoryEntityKey === cat.entity_key ? "" : cat.entity_key,
                        );
                        setActiveTab("claims");
                      }}
                      className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium transition-colors ${
                        filterCategoryEntityKey === cat.entity_key
                          ? "bg-primary text-primary-foreground"
                          : "bg-secondary text-secondary-foreground hover:bg-secondary/80"
                      }`}
                      title={`${cat.label} (${cat.support_claim_count ?? 0} claims, ${cat.support_evidence_count ?? 0} evidence)`}
                    >
                      {cat.label}
                      <span className="opacity-60">({cat.support_claim_count ?? 0})</span>
                    </button>
                  ))}
                </div>
              )}
            </header>

            <TabBar tabs={TABS} activeKey={activeTab} onChange={handleTabChange} />

            {activeTab === "claims" && (
              <div role="tabpanel" id="tabpanel-claims" aria-labelledby="tab-claims" className="space-y-3">
                {/* Filter controls */}
                <div
                  data-testid="person-claim-filters"
                  className="flex flex-col sm:flex-row flex-wrap items-stretch sm:items-end gap-3 rounded-lg border border-border bg-card p-3 shadow-sm"
                >
                  {/* Claim type */}
                  <div className="flex flex-col gap-1">
                    <label htmlFor="person-claim-type" className="text-xs font-medium text-muted-foreground">
                      {t("claims.filter.type")}
                    </label>
                    <Select value={filterClaimType} onValueChange={(v) => setFilterClaimType(v ?? "")}>
                      <SelectTrigger id="person-claim-type" className="w-full sm:w-[140px]" size="sm">
                        <SelectValue placeholder={t("claims.filter.all")} />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="">{t("claims.filter.all")}</SelectItem>
                        {CLAIM_TYPES.map((ct) => (
                          <SelectItem key={ct} value={ct}>{ct}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>

                  {/* Confidence range */}
                  <div className="flex w-full sm:w-auto flex-col gap-1">
                    <span className="text-xs font-medium text-muted-foreground">
                      {t("claims.filter.confidence")}
                    </span>
                    <div className="flex w-full items-center gap-1.5">
                      <Input
                        id="person-confidence-min"
                        type="number"
                        min="0"
                        max="1"
                        step="0.05"
                        placeholder="0"
                        aria-label={t("claims.filter.confidence_min")}
                        value={filterConfMin}
                        onChange={(e) => setFilterConfMin(e.target.value)}
                        className="min-h-[44px] flex-1 sm:w-16 sm:flex-none text-xs"
                      />
                      <span className="text-xs text-muted-foreground">-</span>
                      <Input
                        id="person-confidence-max"
                        type="number"
                        min="0"
                        max="1"
                        step="0.05"
                        placeholder="1"
                        aria-label={t("claims.filter.confidence_max")}
                        value={filterConfMax}
                        onChange={(e) => setFilterConfMax(e.target.value)}
                        className="min-h-[44px] flex-1 sm:w-16 sm:flex-none text-xs"
                      />
                    </div>
                  </div>

                  {/* Memory level */}
                  <div className="flex flex-col gap-1">
                    <label htmlFor="person-memory-level" className="text-xs font-medium text-muted-foreground">
                      {t("claims.filter.memory_level")}
                    </label>
                    <Select value={filterMemoryLevel} onValueChange={(v) => setFilterMemoryLevel(v ?? "")}>
                      <SelectTrigger id="person-memory-level" className="w-full sm:w-[140px]" size="sm">
                        <SelectValue placeholder={t("claims.filter.all")} />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="">{t("claims.filter.all")}</SelectItem>
                        {MEMORY_LEVELS.map((ml) => (
                          <SelectItem key={ml} value={ml}>{ml}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>

                  {/* Reset */}
                  {hasActiveFilters && (
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={resetFilters}
                      className="h-7 text-xs"
                    >
                      {t("claims.filter.reset")}
                    </Button>
                  )}
                </div>

                {/* Filtered results count */}
                {hasActiveFilters && (
                  <p className="text-xs text-muted-foreground">
                    {filteredClaims.length} / {(card.claims ?? []).length} {t("claims.list.title")}
                  </p>
                )}

                <ClaimList
                  claims={filteredClaims}
                  onPromote={(claimId) => promoteMutation.mutate(claimId)}
                  onDemote={(claimId) => demoteMutation.mutate(claimId)}
                />
              </div>
            )}
            {activeTab === "timeline" && (
              <div role="tabpanel" id="tabpanel-timeline" aria-labelledby="tab-timeline">
                <TimelineView
                  timeline={card.timeline ?? []}
                  bucketCount={card.timeline_bucket_count ?? 0}
                />
              </div>
            )}
            {activeTab === "evidence" && (
              <div role="tabpanel" id="tabpanel-evidence" aria-labelledby="tab-evidence">
                <EvidenceList evidences={card.evidences ?? []} />
              </div>
            )}
            {activeTab === "chat" && (
              <div role="tabpanel" id="tabpanel-chat" aria-labelledby="tab-chat" className="rounded-lg border border-border bg-card shadow-sm overflow-hidden">
                {convList?.conversations && convList.conversations.length > 0 && (
                  <div className="flex gap-1 border-b border-border px-3 py-2 overflow-x-auto">
                    {convList.conversations.map((conv) => (
                      <button
                        key={conv.id}
                        type="button"
                        onClick={() => setActiveConvId(conv.id)}
                        aria-label={t("person.chat.switch_conv", { title: conv.title })}
                        className={`shrink-0 rounded-lg px-3 py-1 text-xs transition-colors ${
                          conv.id === activeConvId
                            ? "bg-primary text-primary-foreground"
                            : "bg-muted text-muted-foreground hover:bg-accent"
                        }`}
                      >
                        {conv.title}
                      </button>
                    ))}
                    <button
                      type="button"
                      aria-label={t("person.chat.new_conv")}
                      onClick={() => createConvMutation.mutate()}
                      className="shrink-0 rounded-lg px-3 py-1 text-xs text-muted-foreground hover:bg-muted"
                    >
                      {t("person.chat.new_conv")}
                    </button>
                  </div>
                )}

                <div className="h-96 overflow-y-auto px-4 py-3">
                  {!activeConvId && !pendingMessage && (
                    <div className="flex h-full items-center justify-center">
                      <p className="text-sm text-muted-foreground">
                        {t("person.chat.hint", { name })}
                      </p>
                    </div>
                  )}
                  {processedPersonMessages.map(({ message: msg, toolCallResults }) => (
                    <ChatMessage
                      key={msg.id}
                      message={msg}
                      toolCallResults={toolCallResults}
                    />
                  ))}
                  {(sendMutation.isPending || createConvMutation.isPending) && (
                    <div className="flex justify-start mb-3">
                      <div className="rounded-2xl bg-card border border-border px-4 py-2.5 text-sm text-muted-foreground shadow-sm">
                        {t("person.chat.thinking")}
                      </div>
                    </div>
                  )}
                  <div ref={messagesEndRef} />
                </div>

                <ChatInput onSend={handleSend} disabled={sendMutation.isPending} />
              </div>
            )}
          </>
        );
      })()}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Timeline sub-component
// ---------------------------------------------------------------------------

function TimelineView({
  timeline,
  bucketCount,
}: {
  timeline: TimelineBucket[];
  bucketCount: number;
}) {
  const t = useT();

  if (!timeline || timeline.length === 0) {
    return (
      <div className="rounded-lg border border-border bg-card p-6 text-center shadow-sm">
        <Clock className="mx-auto h-8 w-8 text-muted-foreground/50" />
        <p className="mt-2 text-sm text-muted-foreground">{t("person.timeline.empty")}</p>
      </div>
    );
  }

  // Group by year-month if granularity is day, or just use bucket directly
  const sorted = [...timeline].sort((a, b) => (a.bucket > b.bucket ? -1 : a.bucket < b.bucket ? 1 : 0));

  return (
    <div className="rounded-lg border border-border bg-card p-4 shadow-sm">
      <div className="mb-4 flex items-center gap-2 text-sm text-muted-foreground">
        <Calendar className="h-4 w-4" />
        <span>{bucketCount} {t("person.tab.timeline")}</span>
      </div>
      <div className="relative ml-3 border-l-2 border-border pl-6">
        {sorted.map((bucket) => (
          <div key={bucket.bucket} className="relative mb-6 last:mb-0">
            {/* Dot on the timeline */}
            <div className="absolute -left-[31px] top-1 h-3 w-3 rounded-full border-2 border-primary bg-card" />

            {/* Date header */}
            <time className="text-xs font-semibold text-foreground">
              {bucket.bucket}
            </time>

            {/* Event details */}
            <div className="mt-1 flex flex-wrap gap-3 text-xs text-muted-foreground">
              {(bucket.evidence_count ?? 0) > 0 && (
                <span className="inline-flex items-center gap-1 rounded-full bg-blue-100 px-2 py-0.5 font-medium text-blue-800 dark:bg-blue-900/30 dark:text-blue-300">
                  {bucket.evidence_count} {t("person.timeline.evidence_count")}
                </span>
              )}
              {(bucket.claim_count ?? 0) > 0 && (
                <span className="inline-flex items-center gap-1 rounded-full bg-green-100 px-2 py-0.5 font-medium text-green-800 dark:bg-green-900/30 dark:text-green-300">
                  {bucket.claim_count} {t("person.timeline.claim_count")}
                </span>
              )}
              {bucket.first_captured_at && bucket.last_captured_at && bucket.first_captured_at !== bucket.last_captured_at && (
                <span className="text-muted-foreground">
                  {bucket.first_captured_at.slice(0, 10)} — {bucket.last_captured_at.slice(0, 10)}
                </span>
              )}
            </div>

            {/* Evidence IDs */}
            {bucket.evidence_ids && bucket.evidence_ids.length > 0 && (
              <div className="mt-1.5 flex flex-wrap gap-1">
                {bucket.evidence_ids.slice(0, 5).map((eid) => (
                  <span
                    key={eid}
                    className="inline-block rounded bg-muted px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground"
                  >
                    {eid.slice(0, 8)}
                  </span>
                ))}
                {bucket.evidence_ids.length > 5 && (
                  <span className="text-[10px] text-muted-foreground">
                    +{bucket.evidence_ids.length - 5}
                  </span>
                )}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
