import { useState, useCallback, useRef, useEffect, type KeyboardEvent, type ChangeEvent } from "react";
import { useQuery, useMutation, useQueryClient, keepPreviousData } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { useT, useLocale, type TranslationKey } from "../lib/i18n";
import EvidenceCard from "../components/EvidenceCard";
import type { Evidence, EvidenceListItem, EvidenceListResult } from "../lib/types";
import { SOURCE_COLORS, SOURCE_TYPES } from "../lib/types";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import ErrorBanner from "@/components/ErrorBanner";
import Spinner from "@/components/Spinner";
import SourceFilePath from "../components/SourceFilePath";
import { Search, List, Trash2, Calendar, FileSearch, FolderOpenIcon, Terminal, Zap, Eye, Upload } from "lucide-react";
import { EvidenceIngestionPanel } from "../components/EvidenceIngestionPanel";
import { useNavigate } from "react-router-dom";
import EmptyState from "@/components/EmptyState";
import { toast } from "sonner";
import { useSelection } from "../hooks/useSelection";
import { buildRemoveOpts } from "../lib/optimistic";
import { formatDate } from "@/lib/date";
import { getBadgeClass, extractFilePath } from "@/lib/utils";

const PAGE_SIZE = 20;
type ViewMode = "search" | "browse";

type SearchType = "keyword" | "vector";

/** Check if a string looks like an evidence UUID (e.g., 01907b52-3c7a-4c5e-8f2b-1a2b3c4d5e6f). */
function isEvidenceId(value: string): boolean {
  return /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value.trim());
}

export default function EvidenceSearch() {
  const t = useT();
  const { locale } = useLocale();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const [mode, setMode] = useState<ViewMode>("search");
  const [searchType, setSearchType] = useState<SearchType>("keyword");
  const [query, setQuery] = useState("");
  const [sourceType, setSourceType] = useState("");
  const [offset, setOffset] = useState(0);
  // Use state instead of ref for query key (React Query tracks state changes)
  const [committedQuery, setCommittedQuery] = useState("");
  const [committedSourceType, setCommittedSourceType] = useState("");
  const { selectedIds, setSelectedIds, toggle, toggleAll, clearSelection } = useSelection();

  // --- Evidence ID direct lookup (from URL param q=) ---
  const urlQuery = searchParams.get("q") ?? "";
  const isDirectLookup = isEvidenceId(urlQuery);
  const directEvidenceId = isDirectLookup ? urlQuery.trim() : null;

  const {
    data: directEvidence,
    isFetching: directFetching,
    isError: directIsError,
    error: directError,
  } = useQuery({
    queryKey: ["evidence", "detail", directEvidenceId],
    queryFn: () => api.evidenceDetail(directEvidenceId!),
    enabled: directEvidenceId !== null,
    retry: 1,
  });

  // --- Search mode state (must come before useEffect that uses refetch) ---
  const { data, isFetching, refetch, isError, error } = useQuery({
    queryKey: ["evidence", "search", committedQuery, committedSourceType, offset],
    queryFn: () =>
      api.searchEvidence(committedQuery, {
        source_type: committedSourceType || undefined,
        limit: PAGE_SIZE,
        offset,
      }),
    enabled: !!committedQuery,
    refetchOnWindowFocus: true, // Re-fetch when user returns after adding evidence
  });

  // Populate search input from URL q= param for non-ID queries
  useEffect(() => {
    if (!isDirectLookup && urlQuery) {
      setQuery(urlQuery);
      setCommittedQuery(urlQuery);
      setCommittedSourceType("");
    }
  }, [urlQuery, isDirectLookup]);

  // --- Ingestion panel ---
  const urlMode = searchParams.get("mode");
  const validModes = ["text", "file"];
  const initialIngestMode = validModes.includes(urlMode ?? "") ? urlMode as "text" | "file" : undefined;
  const [showIngest, setShowIngest] = useState(validModes.includes(urlMode ?? ""));

  // --- Vector search state ---
  const [vectorResults, setVectorResults] = useState<Evidence[]>([]);
  const [vectorSearched, setVectorSearched] = useState(false);
  const [vectorFetching, setVectorFetching] = useState(false);
  const [vectorError, setVectorError] = useState<string | null>(null);

  // Reset vector search state when switching search type
  useEffect(() => {
    if (searchType === "keyword") {
      setVectorResults([]);
      setVectorSearched(false);
      setVectorError(null);
    }
  }, [searchType]);

  const doVectorSearch = useCallback(async (q: string) => {
    setVectorFetching(true);
    setVectorError(null);
    setVectorSearched(true);
    try {
      const res = await api.evidenceVectorSearch(q, 20);
      const mapped: Evidence[] = (res.results ?? []).map((r) => ({
        id: r.id,
        content: r.content,
        type: "vector",
        source: r.source,
        created_at: r.captured_at ?? "",
        captured_at: r.captured_at,
        score: r.score,
      }));
      setVectorResults(mapped);
    } catch (err: unknown) {
      setVectorError(err instanceof Error ? err.message : t("evidence.vector_unavailable"));
      setVectorResults([]);
    } finally {
      setVectorFetching(false);
    }
  }, [t]);

  // --- Browse mode state ---
  const [browseSourceType, setBrowseSourceType] = useState("");
  const [dateSince, setDateSince] = useState("");
  const [dateUntil, setDateUntil] = useState("");
  const [browseOffset, setBrowseOffset] = useState(0);

  const { data: browseData, isFetching: browseFetching, isError: browseIsError, error: browseError } = useQuery<EvidenceListResult>({
    queryKey: ["evidence", "list", browseSourceType, dateSince, dateUntil, browseOffset],
    queryFn: () =>
      api.evidenceList({
        source_type: browseSourceType || undefined,
        since: dateSince || undefined,
        until: dateUntil || undefined,
        limit: PAGE_SIZE,
        offset: browseOffset,
      }),
    enabled: mode === "browse",
    placeholderData: keepPreviousData,
    refetchOnWindowFocus: true, // Re-fetch when user returns after adding evidence
  });

  // --- Delete mutations (with optimistic update to prevent flickering) ---
  const EV_LIST_KEY: readonly unknown[] = ["evidence", "list"];

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.deleteEvidence(id),
    onMutate: (id) => buildRemoveOpts(queryClient, EV_LIST_KEY, [id]).onMutate(),
    onSuccess: () => {
      toast.success(t("evidence.delete_success"));
      queryClient.invalidateQueries({ queryKey: EV_LIST_KEY });
    },
    onError: (err: Error, _id: string, context) => {
      if (context?.previousData) {
        queryClient.setQueryData(EV_LIST_KEY, context.previousData);
      }
      toast.error(t("evidence.delete_error", { msg: err.message }));
    },
  });

  const batchDeleteMutation = useMutation({
    mutationFn: (ids: string[]) => api.batchDeleteEvidence(ids),
    onMutate: (ids) => buildRemoveOpts(queryClient, EV_LIST_KEY, ids).onMutate(),
    onSuccess: (data) => {
      toast.success(t("evidence.batch_delete_success", { count: data.deleted_count }));
      setSelectedIds(new Set());
      queryClient.invalidateQueries({ queryKey: EV_LIST_KEY });
    },
    onError: (err: Error, _ids: string[], context) => {
      if (context?.previousData) {
        queryClient.setQueryData(EV_LIST_KEY, context.previousData);
      }
      toast.error(t("evidence.delete_error", { msg: err.message }));
    },
  });

  const doSearch = useCallback(
    (q: string, st: string, off: number) => {
      setCommittedQuery(q);
      setCommittedSourceType(st);
      setOffset(off);
    },
    [],
  );

  const handleSearch = useCallback(() => {
    const trimmed = query.trim();
    if (!trimmed) return;
    if (searchType === "vector") {
      doVectorSearch(trimmed);
    } else {
      doSearch(trimmed, sourceType, 0);
    }
  }, [query, sourceType, searchType, doSearch, doVectorSearch]);

  const handleKeyDown = useCallback(
    (e: KeyboardEvent) => {
      if (e.key === "Enter") handleSearch();
    },
    [handleSearch],
  );

  const handlePrev = () => {
    const newOffset = Math.max(0, offset - PAGE_SIZE);
    doSearch(committedQuery, committedSourceType, newOffset);
  };

  const handleNext = () => {
    doSearch(committedQuery, committedSourceType, offset + PAGE_SIZE);
  };

  // Search mode results
  const searchResults: Evidence[] = data?.results ?? [];
  const searchCount: number = data?.count ?? 0;
  const searchHasMore: boolean = data?.has_more ?? false;
  const hasSearched = data !== undefined;
  const totalCount = searchHasMore ? offset + searchCount + 1 : offset + searchCount;
  const startIdx = searchCount > 0 ? offset + 1 : 0;
  const endIdx = offset + searchCount;

  // Browse mode results
  const browseResults: EvidenceListItem[] = browseData?.evidence ?? [];
  const browseCount: number = browseData?.count ?? 0;
  const browseHasMore: boolean = browseData?.has_more ?? false;
  const browseTotal: number = browseData?.total ?? 0;
  const browseStartIdx = browseCount > 0 ? browseOffset + 1 : 0;
  const browseEndIdx = browseOffset + browseCount;

  const handleModeChange = (newMode: ViewMode) => {
    setMode(newMode);
    setOffset(0);
    setBrowseOffset(0);
    setSelectedIds(new Set());
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold tracking-tight">{t("evidence.title")}</h2>
        <p className="text-sm text-muted-foreground">{t("evidence.desc")}</p>
      </div>

      {/* Import button */}
      <div className="flex items-center gap-2">
        <Button
          variant={showIngest ? "default" : "outline"}
          size="sm"
          onClick={() => setShowIngest(!showIngest)}
          className="gap-1.5"
        >
          <Upload className="h-4 w-4" />
          {t("ingest.title")}
        </Button>
      </div>

      {/* Ingestion panel */}
      {showIngest && <EvidenceIngestionPanel initialMode={initialIngestMode} />}

      {/* Mode toggle */}
      <div className="flex items-center gap-1 rounded-lg border border-border p-1 w-fit">
        <Button
          variant={mode === "search" ? "default" : "ghost"}
          size="sm"
          onClick={() => handleModeChange("search")}
          className="gap-1.5"
        >
          <Search className="h-4 w-4" />
          {t("evidence.mode.search")}
        </Button>
        <Button
          variant={mode === "browse" ? "default" : "ghost"}
          size="sm"
          onClick={() => handleModeChange("browse")}
          className="gap-1.5"
        >
          <List className="h-4 w-4" />
          {t("evidence.mode.browse")}
        </Button>
      </div>

      {/* ---- Direct evidence ID lookup (from URL q= param) ---- */}
      {isDirectLookup && (
        <>
          {directFetching && (
            <div className="flex items-center justify-center gap-2 py-12 text-muted-foreground">
              <Spinner size="sm" />
              {t("evidence.loading")}
            </div>
          )}
          {directIsError && (
            <ErrorBanner message={t("evidence.error", { msg: directError instanceof Error ? directError.message : t("evidence.unknown_error") })} />
          )}
          {directEvidence && directEvidence.evidence && (
            <section aria-live="polite">
              <p className="mb-4 text-sm text-muted-foreground">
                {t("evidence.result_count", { count: 1 })}
              </p>
              <EvidenceCard
                item={{
                  id: directEvidence.evidence.id,
                  content: directEvidence.evidence.content,
                  type: directEvidence.evidence.type,
                  source: directEvidence.evidence.source,
                  created_at: directEvidence.evidence.captured_at,
                  captured_at: directEvidence.evidence.captured_at,
                }}
              />
            </section>
          )}
          {!directFetching && !directIsError && !directEvidence && (
            <EmptyState
              icon={FileSearch}
              title={t("evidence.not_found")}
              description={t("evidence.not_found_desc", { id: directEvidenceId ?? "" })}
            />
          )}
        </>
      )}

      {/* ---- Search mode ---- */}
      {mode === "search" && (
        <>
          {/* Search type toggle */}
          <div className="flex items-center gap-1 rounded-lg border border-border p-1 w-fit">
            <Button
              variant={searchType === "keyword" ? "default" : "ghost"}
              size="sm"
              onClick={() => setSearchType("keyword")}
              className="gap-1.5"
            >
              {t("evidence.search_type.keyword")}
            </Button>
            <Button
              variant={searchType === "vector" ? "default" : "ghost"}
              size="sm"
              onClick={() => setSearchType("vector")}
              className="gap-1.5"
            >
              {t("evidence.search_type.vector")}
            </Button>
          </div>

          <div className="flex gap-2">
            <label htmlFor="evidence-search" className="sr-only">
              {t("evidence.search_label")}
            </label>
            <Input
              id="evidence-search"
              type="text"
              value={query}
              onChange={(e: ChangeEvent<HTMLInputElement>) => setQuery(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder={t("evidence.search_placeholder")}
              className="flex-1 h-auto py-2.5"
            />
            <Button onClick={handleSearch} disabled={isFetching || vectorFetching || !query.trim()}>
              {isFetching || vectorFetching ? t("evidence.searching") : t("evidence.search_button")}
            </Button>
          </div>

          <div className="flex flex-wrap items-end gap-3 sm:gap-4 rounded-lg border border-border bg-card p-3 sm:p-4">
            <div className="flex flex-col gap-1">
              <label htmlFor="source-type" className="text-xs font-medium text-muted-foreground">
                {t("evidence.filter.source_type")}
              </label>
              <Select
                value={sourceType || "__all__"}
                onValueChange={(val) => setSourceType(val && val !== "__all__" ? val : "")}
              >
                <SelectTrigger id="source-type" className="w-auto">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__all__">{t("evidence.filter.all")}</SelectItem>
                  {SOURCE_TYPES.map((st) => (
                    <SelectItem key={st} value={st}>{st}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>

          {isError && (
            <ErrorBanner message={t("evidence.error", { msg: error instanceof Error ? error.message : t("evidence.unknown_error") })} />
          )}

          {vectorError && (
            <ErrorBanner message={vectorError} />
          )}

          {(isFetching || vectorFetching) && (
            <div className="flex items-center justify-center gap-2 py-12 text-muted-foreground">
              <Spinner size="sm" />
              {t("evidence.loading")}
            </div>
          )}

          {!isFetching && !vectorFetching && searchType === "keyword" && hasSearched && (
            <section aria-live="polite">
              <p className="mb-4 text-sm text-muted-foreground">
                {t("evidence.result_count", { count: totalCount })}
                {searchCount > 0 && (
                  <span className="ml-2 text-muted-foreground">
                    {t("evidence.result_range", { start: startIdx, end: endIdx })}
                  </span>
                )}
              </p>
              {searchResults.length === 0 ? (
                <EmptyState
                  icon={FileSearch}
                  title={t("evidence.empty_search.title")}
                  description={t("evidence.empty_search.desc")}
                />
              ) : (
                <div className="flex flex-col gap-3">
                  {searchResults.map((item) => (
                    <EvidenceCard key={item.id} item={item} />
                  ))}
                </div>
              )}
              {(offset > 0 || searchHasMore) && (
                <div className="mt-4 flex items-center justify-between">
                  <Button variant="outline" onClick={handlePrev} disabled={offset === 0} aria-label={t("evidence.pagination.prev")}>
                    {t("evidence.pagination.prev")}
                  </Button>
                  <Button variant="outline" onClick={handleNext} disabled={!searchHasMore} aria-label={t("evidence.pagination.next")}>
                    {t("evidence.pagination.next")}
                  </Button>
                </div>
              )}
            </section>
          )}

          {!vectorFetching && searchType === "vector" && vectorSearched && (
            <section aria-live="polite">
              <p className="mb-4 text-sm text-muted-foreground">
                {t("evidence.result_count", { count: vectorResults.length })}
              </p>
              {vectorResults.length === 0 ? (
                <EmptyState
                  icon={FileSearch}
                  title={t("evidence.empty_search.title")}
                  description={t("evidence.empty_search.desc")}
                />
              ) : (
                <div className="flex flex-col gap-3">
                  {vectorResults.map((item) => (
                    <EvidenceCard key={item.id} item={item} />
                  ))}
                </div>
              )}
            </section>
          )}

          {!hasSearched && !vectorSearched && !isFetching && !vectorFetching && (
            <EmptyState
              icon={Terminal}
              title={t("evidence.empty_state.title")}
              description={t("evidence.empty_state.desc")}
              action={
                <div className="flex flex-col items-center gap-3">
                  <code className="rounded-md border border-border bg-muted px-3 py-1.5 text-sm font-mono text-foreground">
                    {t("evidence.empty_state.cli_hint")}
                  </code>
                  <div className="flex flex-wrap items-center justify-center gap-2">
                    <Button size="sm" variant="default" className="gap-1.5" onClick={() => navigate("/extract")}>
                      <Zap className="h-3.5 w-3.5" />
                      {t("evidence.cta.run_extraction")}
                    </Button>
                    <Button size="sm" variant="outline" className="gap-1.5" onClick={() => navigate("/claims")}>
                      <Eye className="h-3.5 w-3.5" />
                      {t("evidence.cta.view_claims")}
                    </Button>
                  </div>
                </div>
              }
            />
          )}
        </>
      )}

      {/* ---- Browse mode ---- */}
      {mode === "browse" && (
        <>
          <div className="flex flex-wrap items-end gap-3 sm:gap-4 rounded-lg border border-border bg-card p-3 sm:p-4">
            <div className="flex flex-col gap-1">
              <label htmlFor="browse-source-type" className="text-xs font-medium text-muted-foreground">
                {t("evidence.filter.source_type")}
              </label>
              <Select
                value={browseSourceType || "__all__"}
                onValueChange={(val) => { setBrowseSourceType(val && val !== "__all__" ? val : ""); setBrowseOffset(0); }}
              >
                <SelectTrigger id="browse-source-type" className="w-auto">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__all__">{t("evidence.filter.all")}</SelectItem>
                  {SOURCE_TYPES.map((st) => (
                    <SelectItem key={st} value={st}>{st}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="flex flex-col gap-1">
              <label htmlFor="date-since" className="text-xs font-medium text-muted-foreground">
                <Calendar className="inline h-3 w-3 mr-1" />
                {t("evidence.filter.date_from")}
              </label>
              <Input
                id="date-since"
                type="date"
                value={dateSince}
                onChange={(e) => { setDateSince(e.target.value); setBrowseOffset(0); }}
                className="w-auto"
              />
            </div>
            <div className="flex flex-col gap-1">
              <label htmlFor="date-until" className="text-xs font-medium text-muted-foreground">
                <Calendar className="inline h-3 w-3 mr-1" />
                {t("evidence.filter.date_to")}
              </label>
              <Input
                id="date-until"
                type="date"
                value={dateUntil}
                onChange={(e) => { setDateUntil(e.target.value); setBrowseOffset(0); }}
                className="w-auto"
              />
            </div>
          </div>

          {browseIsError && (
            <ErrorBanner message={t("evidence.error", { msg: browseError instanceof Error ? browseError.message : t("evidence.unknown_error") })} />
          )}

          {browseFetching && (
            <div className="flex items-center justify-center gap-2 py-12 text-muted-foreground">
              <Spinner size="sm" />
              {t("evidence.loading")}
            </div>
          )}

          {!browseFetching && (
            <section aria-live="polite">
              {/* Bulk action bar */}
              {selectedIds.size > 0 && (
                <div className="mb-4 flex items-center gap-3 rounded-lg border border-primary/30 bg-primary/5 p-3">
                  <span className="text-sm font-medium text-foreground">
                    {t("evidence.batch_selected", { count: selectedIds.size })}
                  </span>
                  <Button
                    size="sm"
                    variant="destructive"
                    onClick={() => batchDeleteMutation.mutate([...selectedIds])}
                    disabled={batchDeleteMutation.isPending}
                    className="gap-1.5"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    {t("evidence.batch_delete")}
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={clearSelection}
                    className="ml-auto text-xs"
                  >
                    {t("evidence.batch_clear")}
                  </Button>
                </div>
              )}

              <p className="mb-4 text-sm text-muted-foreground">
                {t("evidence.browse.total", { count: browseTotal.toLocaleString() })}
                {browseCount > 0 && (
                  <span className="ml-2 text-muted-foreground">
                    ({browseStartIdx.toLocaleString()}–{browseEndIdx.toLocaleString()})
                  </span>
                )}
              </p>

              {browseResults.length === 0 ? (
                browseTotal === 0 && !browseSourceType && !dateSince && !dateUntil ? (
                  <EmptyState
                    icon={Terminal}
                    title={t("evidence.empty_state.title")}
                    description={t("evidence.empty_state.desc")}
                    action={
                      <div className="flex flex-col items-center gap-3">
                        <code className="rounded-md border border-border bg-muted px-3 py-1.5 text-sm font-mono text-foreground">
                          {t("evidence.empty_state.cli_hint")}
                        </code>
                        <div className="flex flex-wrap items-center justify-center gap-2">
                          <Button size="sm" variant="default" className="gap-1.5" onClick={() => navigate("/extract")}>
                            <Zap className="h-3.5 w-3.5" />
                            {t("evidence.cta.run_extraction")}
                          </Button>
                          <Button size="sm" variant="outline" className="gap-1.5" onClick={() => navigate("/claims")}>
                            <Eye className="h-3.5 w-3.5" />
                            {t("evidence.cta.view_claims")}
                          </Button>
                        </div>
                      </div>
                    }
                  />
                ) : (
                  <EmptyState
                    icon={FolderOpenIcon}
                    title={t("evidence.browse.empty")}
                    description={t("evidence.empty_browse.desc")}
                  />
                )
              ) : (
                <>
                  {/* Select all */}
                  <div className="mb-2 flex items-center gap-2">
                    <input
                      type="checkbox"
                      className="h-4 w-4 rounded border-border accent-primary"
                      checked={browseResults.length > 0 && browseResults.every((item) => selectedIds.has(item.id))}
                      onChange={() => toggleAll(browseResults.map((item) => item.id))}
                      aria-label={t("evidence.select_all")}
                    />
                    <span className="text-xs text-muted-foreground">{t("evidence.select_all")}</span>
                  </div>
                  <div className="flex flex-col gap-3">
                    {browseResults.map((item) => {
                      const badgeClass = getBadgeClass(SOURCE_COLORS, item.type, "bg-muted text-foreground");
                      const wechatMatch = item.source?.match(/^wechat:[^:]+:([^:]+)/);
                      const filePath = item.source ? extractFilePath(item.source, item.type) : null;
                      return (
                        <BrowseEvidenceCard
                          key={item.id}
                          item={item}
                          badgeClass={badgeClass}
                          wechatMatch={wechatMatch}
                          filePath={filePath}
                          selected={selectedIds.has(item.id)}
                          onToggleSelect={toggle}
                          onDelete={deleteMutation.mutate}
                          isDeleting={deleteMutation.isPending}
                          t={t}
                          locale={locale}
                        />
                      );
                    })}
                  </div>
                </>
              )}

              {(browseOffset > 0 || browseHasMore) && (
                <div className="mt-4 flex items-center justify-between">
                  <Button
                    variant="outline"
                    onClick={() => setBrowseOffset((o) => Math.max(0, o - PAGE_SIZE))}
                    disabled={browseOffset === 0}
                    aria-label={t("evidence.pagination.prev")}
                  >
                    {t("evidence.pagination.prev")}
                  </Button>
                  <Button
                    variant="outline"
                    onClick={() => setBrowseOffset((o) => o + PAGE_SIZE)}
                    disabled={!browseHasMore}
                    aria-label={t("evidence.pagination.next")}
                  >
                    {t("evidence.pagination.next")}
                  </Button>
                </div>
              )}
            </section>
          )}
        </>
      )}
    </div>
  );
}

function BrowseEvidenceCard({
  item,
  badgeClass,
  wechatMatch,
  filePath,
  selected,
  onToggleSelect,
  onDelete,
  isDeleting,
  t,
  locale,
}: {
  item: EvidenceListItem;
  badgeClass: string;
  wechatMatch: RegExpMatchArray | null;
  filePath: string | null;
  selected: boolean;
  onToggleSelect: (id: string) => void;
  onDelete: (id: string) => void;
  isDeleting: boolean;
  t: (key: TranslationKey, params?: Record<string, string | number>) => string;
  locale: string;
}) {
  return (
    <article
      className={`rounded-lg border p-4 shadow-sm hover:shadow-md transition-shadow ${
        selected ? "border-primary/50 bg-primary/5" : "border-border bg-card"
      }`}
    >
      <div className="flex items-center justify-between gap-2 mb-2">
        <div className="flex min-w-0 flex-1 items-center gap-2">
          <input
            type="checkbox"
            className="h-4 w-4 rounded border-border accent-primary"
            checked={selected}
            onChange={() => onToggleSelect(item.id)}
            aria-label={`Select evidence ${item.id}`}
          />
          <span className={`inline-block rounded-full px-2.5 py-0.5 text-xs font-medium ${badgeClass}`}>
            {item.type}
          </span>
          {item.source && (
            <span className="text-xs text-muted-foreground truncate max-w-[200px]">
              {wechatMatch
                ? `${t("evidence.source.wechat_chat")} ${wechatMatch[1]}`
                : item.source}
            </span>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <span className="text-xs text-muted-foreground">{formatDate(item.captured_at, locale)}</span>
          <Button
            variant="ghost"
            size="sm"
            className="h-[44px] w-[44px] p-0 text-destructive hover:text-destructive hover:bg-destructive/10 sm:h-7 sm:w-7"
            onClick={() => onDelete(item.id)}
            disabled={isDeleting}
            title={t("evidence.delete")}
          >
            <Trash2 className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>
      <p className="text-sm text-foreground leading-relaxed line-clamp-3">{item.content}</p>

      {/* Source file lineage toggle */}
      {filePath && <SourceFilePath filePath={filePath} />}
    </article>
  );
}
