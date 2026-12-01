import { useState, useEffect, useMemo, memo } from "react";
import { useQuery, useMutation, useQueryClient, keepPreviousData } from "@tanstack/react-query";
import { api } from "../lib/api";
import { useT, type TranslationKey } from "../lib/i18n";
import type { Claim, ReviewFlagsResult, ClaimsListResult } from "../lib/types";
import { CLAIM_TYPE_COLORS } from "../lib/types";
import ClaimList from "../components/ClaimList";
import ClaimDataTable from "../components/ClaimDataTable";
import ClaimCardGrid from "../components/ClaimCardGrid";
import Spinner from "../components/Spinner";
import ErrorBanner from "../components/ErrorBanner";
import EmptyState from "../components/EmptyState";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter, DialogClose } from "@/components/ui/dialog";
import { List, Table, LayoutGrid, BarChart3, ChevronLeft, ChevronsLeft, ChevronsRight, ShieldCheck, Flag, Download, FileText, Copy, XCircle, AlertTriangle } from "lucide-react";
import EvidenceTraceBadge from "../components/EvidenceTraceBadge";
import { ClaimReviewQueue } from "../components/ClaimReviewQueue";
import { toast } from "sonner";
import { useSelection } from "../hooks/useSelection";
import { buildRemoveOpts } from "../lib/optimistic";
import ClaimsStatsSection from "../components/claims/ClaimsStatsSection";
import ClaimsAuditDialog, { useClaimAudit } from "../components/claims/ClaimsAuditDialog";
import ClaimsFilters, { DEFAULT_PAGE_SIZE } from "../components/claims/ClaimsFilters";
import ClaimsBulkActions from "../components/claims/ClaimsBulkActions";
import ClaimsExportBar from "../components/claims/ClaimsExportBar";

type ViewMode = "list" | "table" | "card";

/** Memoized claim detail content to prevent flicker on dialog close. */
const ClaimDetailContent = memo(function ClaimDetailContent({
  claim,
  t,
}: {
  claim: Claim;
  t: (key: TranslationKey, params?: Record<string, string | number>) => string;
}) {
  return (
    <div className="space-y-4 max-h-[60vh] overflow-y-auto">
      <div className="flex items-center gap-2 flex-wrap">
        <span className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium ${CLAIM_TYPE_COLORS[claim.claim_type] ?? "bg-muted text-foreground"}`}>
          {claim.claim_type}
        </span>
        {claim.state && (
          <span className="inline-block rounded-full bg-secondary px-2 py-0.5 text-xs font-medium text-secondary-foreground">
            {claim.state}
          </span>
        )}
        {claim.memory_level && (
          <span className="inline-block rounded-full bg-blue-100 px-2 py-0.5 text-xs font-medium text-blue-800 dark:bg-blue-900/30 dark:text-blue-300">
            {claim.memory_level}
          </span>
        )}
      </div>
      <div>
        <p className="text-xs text-muted-foreground">{t("claims.column.content")}</p>
        <p className="text-sm text-foreground leading-relaxed whitespace-pre-wrap break-words">{claim.content}</p>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div>
          <p className="text-xs text-muted-foreground">{t("claims.column.entity")}</p>
          <p className="text-sm font-mono text-foreground">{claim.entity_key}</p>
        </div>
        <div>
          <p className="text-xs text-muted-foreground">{t("claims.column.confidence")}</p>
          <div className="flex items-center gap-2">
            <div className="h-2 flex-1 overflow-hidden rounded-full bg-muted">
              <div className="h-full rounded-full bg-primary" style={{ width: `${claim.confidence * 100}%` }} />
            </div>
            <span className="text-sm font-medium">{Math.round(claim.confidence * 100)}%</span>
          </div>
        </div>
      </div>
      {claim.created_at && (
        <div>
          <p className="text-xs text-muted-foreground">{t("claims.detail.created")}</p>
          <p className="text-sm text-foreground">{new Date(claim.created_at).toLocaleString()}</p>
        </div>
      )}
      {claim.evidence_ids && claim.evidence_ids.length > 0 && (
        <div>
          <p className="text-xs text-muted-foreground mb-1">{t("claims.column.evidence")} ({claim.evidence_ids.length})</p>
          <EvidenceTraceBadge evidenceIds={claim.evidence_ids} compact={false} />
        </div>
      )}
      {(!claim.evidence_ids || claim.evidence_ids.length === 0) && (
        <div>
          <EvidenceTraceBadge evidenceIds={[]} compact={false} />
        </div>
      )}
      <div className="flex items-center justify-end">
        <Button
          variant="outline"
          size="sm"
          className="gap-1.5 min-h-[44px] sm:min-h-0"
          onClick={() => {
            navigator.clipboard.writeText(claim.id);
            toast.success(t("claims.detail.copy_success"));
          }}
        >
          <Copy className="h-3.5 w-3.5" />
          {t("claims.detail.copy_id")}
        </Button>
      </div>
    </div>
  );
});

export default function Claims() {
  const t = useT();
  const queryClient = useQueryClient();
  const [claimType, setClaimType] = useState("");
  const [claimState, setClaimState] = useState("");
  const [entityKey, setEntityKey] = useState("");
  const [memoryLevel, setMemoryLevel] = useState("");
  const [offset, setOffset] = useState(0);
  const [pageSize, setPageSize] = useState(DEFAULT_PAGE_SIZE);
  const [view, setView] = useState<ViewMode>("list");
  const [showStats, setShowStats] = useState(false);
  const { selectedIds, setSelectedIds, toggle, toggleAll, clearSelection } = useSelection();

  const { runAudit, isPending: auditPending, showAudit, setShowAudit, auditResult } = useClaimAudit();
  const [showReviewFlags, setShowReviewFlags] = useState(false);
  const [reviewResult, setReviewResult] = useState<ReviewFlagsResult | null>(null);
  const reviewDryRun = true;
  const reviewDismissReason = "";
  const [detailClaim, setDetailClaim] = useState<Claim | null>(null);
  const [showExport, setShowExport] = useState(false);
  const [showReviewQueue, setShowReviewQueue] = useState(false);

  // Fetch full claim detail when modal opens (includes evidence_ids)
  const { data: claimDetail } = useQuery({
    queryKey: ["claimDetail", detailClaim?.id],
    queryFn: () => api.claimDetail(detailClaim!.id),
    enabled: !!detailClaim?.id,
  });
  const enrichedClaim = claimDetail?.claim ?? detailClaim;

  // --- Bulk mutations (with optimistic updates to prevent flickering) ---
  const CLAIMS_LIST_KEY: readonly unknown[] = ["claims", "list"];

  const batchStateMutation = useMutation({
    mutationFn: ({ ids, state }: { ids: string[]; state: string }) => api.batchUpdateClaimState(ids, state),
    onMutate: ({ ids }) => buildRemoveOpts(queryClient, CLAIMS_LIST_KEY, ids).onMutate(),
    onSuccess: (data) => {
      toast.success(t("claims.batch.state_success", { count: data.updated_count }));
      setSelectedIds(new Set());
      queryClient.invalidateQueries({ queryKey: ["claims"] });
    },
    onError: (err: Error, _vars: { ids: string[]; state: string }, context) => {
      if (context?.previousData) {
        queryClient.setQueryData(CLAIMS_LIST_KEY, context.previousData);
      }
      toast.error(t("claims.batch.error", { msg: err.message }));
    },
  });

  const batchDeleteMutation = useMutation({
    mutationFn: (ids: string[]) => api.batchDeleteClaims(ids),
    onMutate: (ids) => buildRemoveOpts(queryClient, CLAIMS_LIST_KEY, ids).onMutate(),
    onSuccess: (data) => {
      toast.success(t("claims.batch.delete_success", { count: data.deleted_count }));
      setSelectedIds(new Set());
      queryClient.invalidateQueries({ queryKey: ["claims"] });
    },
    onError: (err: Error, _ids: string[], context) => {
      if (context?.previousData) {
        queryClient.setQueryData(CLAIMS_LIST_KEY, context.previousData);
      }
      toast.error(t("claims.batch.error", { msg: err.message }));
    },
  });

  // Review flags mutation
  const reviewFlagsMutation = useMutation({
    mutationFn: () =>
      api.reviewClaimFlags({
        dismiss_reason: reviewDismissReason || undefined,
        dry_run: reviewDryRun,
      }),
    onSuccess: (data) => {
      setReviewResult(data);
      setShowReviewFlags(true);
      if (!reviewDryRun) {
        queryClient.invalidateQueries({ queryKey: ["claims"] });
      }
    },
    onError: (err: Error) => {
      toast.error(t("claims.review_failed", { msg: err.message }));
    },
  });

  // Fetch top entities for the filter dropdown
  const { data: entityOptionsData } = useQuery({
    queryKey: ["claims", "entities", "all"],
    queryFn: () => api.listClaimEntities({ limit: 100 }),
  });
  const entityOptions = entityOptionsData?.entities ?? [];

  // Reset offset when filters change
  useEffect(() => {
    setOffset(0);
  }, [claimType, claimState, entityKey, memoryLevel, pageSize]);

  const filters = {
    claim_type: claimType || undefined,
    entity_key: entityKey || undefined,
    memory_level: memoryLevel || undefined,
    limit: pageSize,
    offset,
  };

  // NOTE: If the backend supports state filtering via query param, add state: claimState || undefined here.
  const { data, isFetching, isError, error } = useQuery<ClaimsListResult>({
    queryKey: ["claims", "list", filters, claimState],
    queryFn: () => api.listClaims({ ...filters, ...(claimState ? { state: claimState } : {}) }),
    placeholderData: keepPreviousData,
  });

  const claims = data?.claims ?? [];
  const totalCount = data?.total_count ?? data?.count ?? 0;

  const startIdx = totalCount > 0 ? offset + 1 : 0;
  const endIdx = Math.min(offset + claims.length, totalCount);
  const totalPages = Math.max(1, Math.ceil(totalCount / pageSize));
  const currentPage = Math.floor(offset / pageSize) + 1;

  const handlePrev = () => setOffset((o) => Math.max(0, o - pageSize));
  const maxPageOffset = Math.max(0, (totalPages - 1) * pageSize);
  const handleNext = () => setOffset((o) => Math.min(o + pageSize, maxPageOffset));
  const goToPage = (page: number) => setOffset((page - 1) * pageSize);

  // Generate page numbers to display (show max 7 pages with ellipsis)
  const visiblePages = useMemo(() => {
    const pages: (number | "...")[] = [];
    if (totalPages <= 7) {
      for (let i = 1; i <= totalPages; i++) pages.push(i);
    } else {
      pages.push(1);
      if (currentPage > 3) pages.push("...");
      const start = Math.max(2, currentPage - 1);
      const end = Math.min(totalPages - 1, currentPage + 1);
      for (let i = start; i <= end; i++) pages.push(i);
      if (currentPage < totalPages - 2) pages.push("...");
      pages.push(totalPages);
    }
    return pages;
  }, [currentPage, totalPages]);

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-2xl font-bold tracking-tight">{t("claims.title")}</h2>
          <p className="text-sm text-muted-foreground">{t("claims.desc")}</p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          <Button
            variant={showReviewQueue ? "default" : "outline"}
            size="sm"
            onClick={() => setShowReviewQueue(!showReviewQueue)}
            className="gap-1.5 min-h-[44px]"
          >
            <Flag className="h-4 w-4" />
            {t("review.title")}
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => setShowExport(!showExport)}
            className="gap-1.5 min-h-[44px]"
          >
            <Download className="h-4 w-4" />
            {t("claims.export")}
          </Button>
          <Button
            variant={showStats ? "default" : "outline"}
            size="sm"
            onClick={() => setShowStats(!showStats)}
            className="gap-1.5 min-h-[44px]"
          >
            <BarChart3 className="h-4 w-4" />
            {t("claims.stats")}
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={runAudit}
            disabled={auditPending}
            className="gap-1.5 min-h-[44px]"
          >
            <ShieldCheck className="h-4 w-4" />
            {auditPending ? t("claims.audit.pending") : t("claims.audit")}
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => reviewFlagsMutation.mutate()}
            disabled={reviewFlagsMutation.isPending}
            className="gap-1.5 min-h-[44px]"
          >
            <Flag className="h-4 w-4" />
            {reviewFlagsMutation.isPending ? t("claims.review_flags.pending") : t("claims.review_flags")}
          </Button>
          <div className="flex items-center gap-1 rounded-lg border border-border p-1">
            <Button
              variant={view === "list" ? "default" : "ghost"}
              size="sm"
              onClick={() => setView("list")}
              className="h-8 w-8 p-0 min-h-[44px]"
              aria-label={t("aria.view_list")}
            >
              <List className="h-4 w-4" />
            </Button>
            <Button
              variant={view === "table" ? "default" : "ghost"}
              size="sm"
              onClick={() => setView("table")}
              className="h-8 w-8 p-0 min-h-[44px]"
              aria-label={t("aria.view_table")}
            >
              <Table className="h-4 w-4" />
            </Button>
            <Button
              variant={view === "card" ? "default" : "ghost"}
              size="sm"
              onClick={() => setView("card")}
              className="h-8 w-8 p-0 min-h-[44px]"
              aria-label={t("aria.view_card")}
            >
              <LayoutGrid className="h-4 w-4" />
            </Button>
          </div>
        </div>
      </div>

      {/* Review Queue - collapsible section */}
      <div
        className={`transition-all duration-200 ease-in-out overflow-hidden ${showReviewQueue ? "max-h-[2000px] opacity-100" : "max-h-0 opacity-0"}`}
        aria-hidden={!showReviewQueue}
      >
        {showReviewQueue && <ClaimReviewQueue />}
      </div>

      {/* Export dropdown */}
      <ClaimsExportBar claims={claims} visible={showExport} onClose={() => setShowExport(false)} />

      {/* Stats section (compact bar + expanded card) */}
      <ClaimsStatsSection showStats={showStats} onClose={() => setShowStats(false)} />

      {/* Filters */}
      <ClaimsFilters
        claimState={claimState}
        setClaimState={setClaimState}
        claimType={claimType}
        setClaimType={setClaimType}
        entityKey={entityKey}
        setEntityKey={setEntityKey}
        memoryLevel={memoryLevel}
        setMemoryLevel={setMemoryLevel}
        pageSize={pageSize}
        setPageSize={setPageSize}
        entityOptions={entityOptions}
      />

      {/* Bulk action bar */}
      <ClaimsBulkActions
        selectedCount={selectedIds.size}
        onPromote={() => batchStateMutation.mutate({ ids: [...selectedIds], state: "active" })}
        onDemote={() => batchStateMutation.mutate({ ids: [...selectedIds], state: "superseded" })}
        onDelete={() => batchDeleteMutation.mutate([...selectedIds])}
        onClear={clearSelection}
        stateDisabled={batchStateMutation.isPending}
        deleteDisabled={batchDeleteMutation.isPending}
      />

      {/* Error state */}
      {isError && (
        <ErrorBanner message={t("claims.load_error", { msg: error instanceof Error ? error.message : t("claims.unknown_error") })} />
      )}

      {/* Loading state (only show spinner on initial load, not during refetch) */}
      {isFetching && !data && <Spinner />}

      {/* Results */}
      {!isFetching && (
        <section aria-live="polite">
          {/* Showing X-Y of Z */}
          <p className="mb-4 text-sm text-muted-foreground">
            {totalCount > 0
              ? t("claims.showing", { from: startIdx.toLocaleString(), to: endIdx.toLocaleString(), total: totalCount.toLocaleString() })
              : t("claims.total", { count: "0" })
            }
            {claimState && (
              <span className="ml-2 text-xs text-muted-foreground">
                ({t("claims.filtered_by_state", { state: claimState })})
              </span>
            )}
          </p>

          {claims.length === 0 && (
            <EmptyState
              icon={FileText}
              title={t("claims.empty")}
              description={t("claims.empty_desc")}
            />
          )}

          {view === "list" && (
            <ClaimList
              claims={claims}
              selectedIds={selectedIds}
              onToggleSelect={toggle}
              onSelectAll={(ids) => toggleAll(ids)}
              onClaimClick={setDetailClaim}
            />
          )}
          {view === "table" && (
            <ClaimDataTable
              claims={claims}
              selectedIds={selectedIds}
              onToggleSelect={toggle}
              onSelectAll={(ids) => toggleAll(ids)}
              onClaimClick={setDetailClaim}
            />
          )}
          {view === "card" && (
            <ClaimCardGrid
              claims={claims}
              selectedIds={selectedIds}
              onToggleSelect={toggle}
              onClaimClick={setDetailClaim}
            />
          )}

          {totalCount > 0 && (
            <div className="mt-4 flex flex-col sm:flex-row items-center justify-between gap-3">
              {/* Page info */}
              <span className="text-xs text-muted-foreground">
                {t("claims.pagination.page_of", { current: currentPage, total: totalPages })}
              </span>

              {/* Page number buttons */}
              <nav className="flex items-center gap-1" aria-label={t("aria.pagination")}>
                {/* First page */}
                <Button
                  variant="outline"
                  size="sm"
                  className="h-9 w-9 p-0 min-h-[44px] sm:min-h-0"
                  onClick={() => goToPage(1)}
                  disabled={currentPage === 1}
                  aria-label={t("aria.first_page")}
                >
                  <ChevronsLeft className="h-4 w-4" />
                </Button>

                {/* Previous */}
                <Button
                  variant="outline"
                  size="sm"
                  className="h-9 w-9 p-0 min-h-[44px] sm:min-h-0"
                  onClick={handlePrev}
                  disabled={currentPage === 1}
                  aria-label={t("aria.prev_page")}
                >
                  <ChevronLeft className="h-4 w-4" />
                </Button>

                {/* Page numbers */}
                {visiblePages.map((page, i) =>
                  page === "..." ? (
                    <span key={`ellipsis-${i}`} className="px-1 text-xs text-muted-foreground">
                      ...
                    </span>
                  ) : (
                    <Button
                      key={page}
                      variant={page === currentPage ? "default" : "outline"}
                      size="sm"
                      className="h-9 w-9 p-0 min-h-[44px] sm:min-h-0"
                      onClick={() => goToPage(page)}
                      aria-label={t("aria.page_number", { page })}
                      aria-current={page === currentPage ? "page" : undefined}
                    >
                      {page}
                    </Button>
                  )
                )}

                {/* Next */}
                <Button
                  variant="outline"
                  size="sm"
                  className="h-9 w-9 p-0 min-h-[44px] sm:min-h-0"
                  onClick={handleNext}
                  disabled={currentPage === totalPages}
                  aria-label={t("aria.next_page")}
                >
                  <ChevronsRight className="h-4 w-4" />
                </Button>

                {/* Last page */}
                <Button
                  variant="outline"
                  size="sm"
                  className="h-9 w-9 p-0 min-h-[44px] sm:min-h-0"
                  onClick={() => goToPage(totalPages)}
                  disabled={currentPage === totalPages}
                  aria-label={t("aria.last_page")}
                >
                  <ChevronsRight className="h-4 w-4" />
                </Button>
              </nav>
            </div>
          )}
        </section>
      )}

      {/* Audit Results Dialog */}
      <ClaimsAuditDialog open={showAudit} onOpenChange={setShowAudit} auditResult={auditResult} />

      {/* Review Flags Dialog */}
      <Dialog open={showReviewFlags} onOpenChange={setShowReviewFlags}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>{t("claims.review_flags_results.title")}</DialogTitle>
          </DialogHeader>
          {reviewResult && (
            <div className="space-y-4 max-h-[60vh] overflow-y-auto">
              <div className="grid grid-cols-2 gap-3">
                <div className="rounded-lg border p-3">
                  <p className="text-xs text-muted-foreground">{t("claims.review_flags_results.total_flagged")}</p>
                  <p className="text-2xl font-bold">{reviewResult.summary.total_flagged}</p>
                </div>
                <div className="rounded-lg border p-3">
                  <p className="text-xs text-muted-foreground">{t("claims.review_flags_results.superseded")}</p>
                  <p className="text-2xl font-bold">{reviewResult.cleanup.superseded}</p>
                </div>
              </div>
              {reviewResult.dismiss && (
                <div className="rounded-lg border p-3">
                  <p className="text-xs font-medium text-muted-foreground">{t("claims.review_flags_results.dismiss_action")}</p>
                  <div className="text-sm space-y-1 mt-1">
                    <p>{t("claims.review_flags_results.reason")} <span className="font-mono">{reviewResult.dismiss.reason_category}</span></p>
                    <p>{t("claims.review_flags_results.matched")} <span className="font-mono">{reviewResult.dismiss.matched}</span></p>
                    <p>{t("claims.review_flags_results.updated")} <span className="font-mono">{reviewResult.dismiss.updated}</span></p>
                    <p>{t("claims.review_flags_results.dry_run")} <span className="font-mono">{reviewResult.dismiss.dry_run ? t("claims.yes") : t("claims.no")}</span></p>
                  </div>
                </div>
              )}
              <div className="rounded-lg border p-3">
                <p className="text-xs font-medium text-muted-foreground">{t("claims.review_flags_results.cleanup_summary")}</p>
                <div className="text-sm space-y-1 mt-1">
                  <p>{t("claims.review_flags_results.min_confidence")} <span className="font-mono">{reviewResult.cleanup.min_confidence}</span></p>
                  <p>{t("claims.review_flags_results.dry_run")} <span className="font-mono">{reviewResult.cleanup.dry_run ? t("claims.yes") : t("claims.no")}</span></p>
                </div>
              </div>
              <div className="rounded-lg border p-3 space-y-2">
                <p className="text-xs font-medium text-muted-foreground">{t("claims.audit_results.flagged_by_reason")}</p>
                {Object.entries(reviewResult.summary.by_reason).map(([reason, count]) => (
                  <div key={reason} className="flex items-center justify-between text-sm">
                    <span className="text-muted-foreground">{reason}</span>
                    <span className="font-mono">{count}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
          <DialogFooter>
            <DialogClose render={<Button variant="outline" />}>{t("claims.close")}</DialogClose>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Claim Detail Modal */}
      <Dialog open={!!detailClaim} onOpenChange={(open) => { if (!open) setDetailClaim(null); }}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>{t("claims.detail.title")}</DialogTitle>
          </DialogHeader>
          {enrichedClaim && (
            <ClaimDetailContent claim={enrichedClaim} t={t} />
          )}
          <DialogFooter className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              {enrichedClaim?.state !== "incorrect" && (
                <Button
                  variant="destructive"
                  size="sm"
                  onClick={() => {
                    if (enrichedClaim) {
                      batchStateMutation.mutate(
                        { ids: [enrichedClaim.id], state: "incorrect" },
                        {
                          onSuccess: () => {
                            toast.success(t("claims.detail.state_changed", { state: "incorrect" }));
                            setDetailClaim(null);
                          },
                          onError: (err: Error) => {
                            toast.error(t("claims.detail.state_change_error", { msg: err.message }));
                          },
                        }
                      );
                    }
                  }}
                  className="gap-1.5"
                >
                  <XCircle className="h-3.5 w-3.5" />
                  {t("claims.detail.mark_incorrect")}
                </Button>
              )}
              {enrichedClaim?.state !== "outdated" && (
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    if (enrichedClaim) {
                      batchStateMutation.mutate(
                        { ids: [enrichedClaim.id], state: "outdated" },
                        {
                          onSuccess: () => {
                            toast.success(t("claims.detail.state_changed", { state: "outdated" }));
                            setDetailClaim(null);
                          },
                          onError: (err: Error) => {
                            toast.error(t("claims.detail.state_change_error", { msg: err.message }));
                          },
                        }
                      );
                    }
                  }}
                  className="gap-1.5"
                >
                  <AlertTriangle className="h-3.5 w-3.5" />
                  {t("claims.detail.mark_outdated")}
                </Button>
              )}
            </div>
            <DialogClose render={<Button variant="outline" />}>{t("claims.close")}</DialogClose>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
