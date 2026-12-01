import { useState, useMemo, useCallback, useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { Claim } from "@/lib/types";
import { useT } from "@/lib/i18n";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { Checkbox } from "@/components/ui/checkbox";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { toast } from "sonner";
import { CheckCircle2, XCircle, AlertTriangle, ChevronDown, ChevronUp, FileText, Database, ListChecks } from "lucide-react";

interface EvidenceItem {
  id: string;
  content: string;
  source: string;
  type: string;
  captured_at: string;
  ingested_at: string;
}

export function ClaimReviewQueue() {
  const t = useT();
  const queryClient = useQueryClient();
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [showRejectDialog, setShowRejectDialog] = useState(false);
  const [showApproveDialog, setShowApproveDialog] = useState(false);
  const [entityFilter, setEntityFilter] = useState<string>("");
  // Undo state: stores previous claims so we can revert a batch action
  const [undoState, setUndoState] = useState<{
    ids: string[];
    previousState: string;
    toastId: string | number;
  } | null>(null);

  // Auto-dismiss undo bar after 5 seconds
  useEffect(() => {
    if (!undoState) return;
    const timer = setTimeout(() => setUndoState(null), 5000);
    return () => clearTimeout(timer);
  }, [undoState]);

  // Fetch all flagged claims (used for both entity dropdown derivation and display)
  const { data: flaggedClaims, isLoading } = useQuery({
    queryKey: ["claims", "flagged"],
    queryFn: () => api.listClaims({ state: "flagged", limit: 200 }),
    staleTime: 30_000,
  });

  // Derive unique entity keys from flagged claims for the filter dropdown
  const allFlaggedClaims = flaggedClaims?.claims ?? [];
  const entityOptions = useMemo(() => {
    const map = new Map<string, number>();
    for (const c of allFlaggedClaims) {
      map.set(c.entity_key, (map.get(c.entity_key) ?? 0) + 1);
    }
    return Array.from(map.entries())
      .map(([key, count]) => ({ entity_key: key, claim_count: count }))
      .sort((a, b) => b.claim_count - a.claim_count);
  }, [allFlaggedClaims]);

  const { data: auditData } = useQuery({
    queryKey: ["claims", "audit"],
    queryFn: () => api.claimAudit(),
    staleTime: 30_000,
  });

  // Apply entity filter client-side
  const claims: Claim[] = useMemo(() => {
    const all = flaggedClaims?.claims ?? [];
    if (!entityFilter) return all;
    return all.filter((c) => c.entity_key === entityFilter);
  }, [flaggedClaims, entityFilter]);
  const flaggedSummary = auditData?.flagged_summary;

  const toggleSelect = useCallback((id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }, []);

  const toggleSelectAll = useCallback(() => {
    setSelectedIds((prev) => {
      const filteredIds = claims.map((c) => c.id);
      // Check if all currently visible (filtered) claims are selected
      const allFilteredSelected = filteredIds.length > 0 && filteredIds.every((id) => prev.has(id));
      if (allFilteredSelected) {
        // Deselect only the filtered claims, keep other selections
        const next = new Set(prev);
        for (const id of filteredIds) next.delete(id);
        return next;
      }
      // Select all filtered claims
      const next = new Set(prev);
      for (const id of filteredIds) next.add(id);
      return next;
    });
  }, [claims]);

  // Clear selection when entity filter changes
  const handleEntityFilterChange = useCallback((value: string | null) => {
    setEntityFilter(!value || value === "__all__" ? "" : value);
    setSelectedIds(new Set());
    setExpandedId(null);
  }, []);

  // Collect all unique evidence IDs from all claims
  const allEvidenceIds = useMemo(() => {
    const ids = new Set<string>();
    for (const claim of claims) {
      for (const eid of claim.evidence_ids ?? []) {
        ids.add(eid);
      }
    }
    return Array.from(ids);
  }, [claims]);

  // Batch fetch all evidence
  const { data: evidenceData, isLoading: evidenceLoading } = useQuery({
    queryKey: ["evidence", "batch", allEvidenceIds.sort().join(",")],
    queryFn: () => api.evidenceBatch(allEvidenceIds),
    enabled: allEvidenceIds.length > 0,
    staleTime: 60_000,
  });

  const evidenceMap = useMemo(() => {
    const map = new Map<string, EvidenceItem>();
    for (const ev of evidenceData?.evidence ?? []) {
      map.set(ev.id, ev);
    }
    return map;
  }, [evidenceData]);

  const updateStateMutation = useMutation({
    mutationFn: ({ id, state }: { id: string; state: string }) =>
      api.updateClaimState(id, state),
    onSuccess: (_, vars) => {
      queryClient.invalidateQueries({ queryKey: ["claims", "flagged"] });
      queryClient.invalidateQueries({ queryKey: ["claims", "audit"] });
      queryClient.invalidateQueries({ queryKey: ["claims"] });
      toast.success(
        vars.state === "active"
          ? t("review.toast.approved")
          : t("review.toast.rejected"),
      );
    },
    onError: (err: Error) => {
      toast.error(t("review.toast.failed", { msg: err.message }));
    },
  });

  const batchUpdateMutation = useMutation({
    mutationFn: ({ ids, state }: { ids: string[]; state: string }) =>
      api.batchUpdateClaimState(ids, state),
    onSuccess: () => {
      setSelectedIds(new Set());
      queryClient.invalidateQueries({ queryKey: ["claims", "flagged"] });
      queryClient.invalidateQueries({ queryKey: ["claims", "audit"] });
      queryClient.invalidateQueries({ queryKey: ["claims"] });
    },
    onError: (err: Error) => {
      toast.error(t("review.toast.failed", { msg: err.message }));
    },
  });

  const performBatchUpdate = useCallback(
    (ids: string[], state: string) => {
      // Capture previous states before mutating so we can undo
      const previousClaims = allFlaggedClaims.filter((c) => ids.includes(c.id));
      const previousState = previousClaims[0]?.state ?? "flagged";

      batchUpdateMutation.mutate(
        { ids, state },
        {
          onSuccess: (_, vars) => {
            const toastId = toast.success(
              vars.state === "active"
                ? t("review.toast.batch_approved", { count: String(vars.ids.length) })
                : t("review.toast.batch_rejected", { count: String(vars.ids.length) }),
              { duration: 5000 },
            );
            // Offer undo for 5 seconds
            setUndoState({ ids: vars.ids, previousState, toastId });
          },
        },
      );
    },
    [allFlaggedClaims, batchUpdateMutation, t],
  );

  const undoBatchAction = useCallback(() => {
    if (!undoState) return;
    batchUpdateMutation.mutate(
      { ids: undoState.ids, state: undoState.previousState },
      {
        onSuccess: () => {
          setUndoState(null);
          queryClient.invalidateQueries({ queryKey: ["claims", "flagged"] });
          queryClient.invalidateQueries({ queryKey: ["claims", "audit"] });
          queryClient.invalidateQueries({ queryKey: ["claims"] });
        },
      },
    );
  }, [undoState, batchUpdateMutation, queryClient]);

  if (isLoading) {
    return (
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <AlertTriangle className="h-5 w-5" />
            {t("review.title")}
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div className="flex items-center justify-center py-8 text-muted-foreground">
            {t("review.loading")}
          </div>
        </CardContent>
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-col gap-3">
          <div className="flex items-center justify-between">
            <CardTitle className="flex items-center gap-2">
              <AlertTriangle className="h-5 w-5" />
              {t("review.title")}
              {claims.length > 0 && (
                <Badge variant="secondary">{claims.length}</Badge>
              )}
            </CardTitle>
            <div className="flex items-center gap-2">
              {flaggedSummary && (
                <span className="text-sm text-muted-foreground">
                  {t("review.total_flagged")}: {flaggedSummary.total_flagged}
                </span>
              )}
            </div>
          </div>
          {/* Entity filter + batch controls row */}
          <div className="flex flex-wrap items-center gap-2">
            {entityOptions.length > 1 && (
              <Select value={entityFilter || "__all__"} onValueChange={handleEntityFilterChange}>
                <SelectTrigger className="w-full sm:w-[200px] h-8 text-xs">
                  <SelectValue placeholder={t("review.filter_entity")} />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__all__">{t("review.all_entities")}</SelectItem>
                  {entityOptions.map((e) => (
                    <SelectItem key={e.entity_key} value={e.entity_key}>
                      <span className="truncate">{e.entity_key}</span>
                      <span className="ml-2 text-muted-foreground">({e.claim_count})</span>
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )}
            {claims.length > 0 && (
              <Button
                variant="outline"
                size="sm"
                onClick={toggleSelectAll}
                className="h-8"
              >
                <ListChecks className="mr-1 h-3.5 w-3.5" />
                {claims.every((c) => selectedIds.has(c.id)) && claims.length > 0
                  ? t("review.deselect_all")
                  : t("review.select_all")}
              </Button>
            )}
            {selectedIds.size > 0 && (
              <>
                <Badge variant="default" className="gap-1 h-6 px-2 text-xs">
                  {t("review.selected_count", { count: selectedIds.size })}
                </Badge>
                <Button
                  variant="outline"
                  size="sm"
                  className="h-8 text-green-600 border-green-200 hover:bg-green-50"
                  onClick={() => setShowApproveDialog(true)}
                  disabled={batchUpdateMutation.isPending}
                >
                  <CheckCircle2 className="mr-1 h-3.5 w-3.5" />
                  {t("review.batch_approve")}
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  className="h-8 text-red-600 border-red-200 hover:bg-red-50"
                  onClick={() => setShowRejectDialog(true)}
                  disabled={batchUpdateMutation.isPending}
                >
                  <XCircle className="mr-1 h-3.5 w-3.5" />
                  {t("review.batch_reject")}
                </Button>
              </>
            )}
          </div>
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        {claims.length === 0 ? (
          <div className="flex flex-col items-center justify-center gap-2 py-8 text-muted-foreground">
            <CheckCircle2 className="h-8 w-8 text-green-600" />
            <p>{t("review.empty")}</p>
          </div>
        ) : (
          claims.map((claim) => {
            const isExpanded = expandedId === claim.id;
            const confidencePct = Math.round((claim.confidence ?? 0) * 100);
            const confidenceColor =
              confidencePct >= 80
                ? "text-green-600"
                : confidencePct >= 50
                  ? "text-yellow-600"
                  : "text-red-600";
            const evidenceCount = claim.evidence_ids?.length ?? 0;

            // Get evidence details for this claim
            const claimEvidence = (claim.evidence_ids ?? [])
              .map((eid) => evidenceMap.get(eid))
              .filter((e): e is EvidenceItem => e !== undefined);

            return (
              <div key={claim.id} className="rounded-lg border">
                <div
                  className="flex cursor-pointer items-center gap-3 p-3"
                  role="button"
                  tabIndex={0}
                  aria-expanded={isExpanded}
                  onClick={() => setExpandedId(isExpanded ? null : claim.id)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      setExpandedId(isExpanded ? null : claim.id);
                    }
                  }}
                >
                  <Checkbox
                    checked={selectedIds.has(claim.id)}
                    onCheckedChange={() => toggleSelect(claim.id)}
                    onClick={(e) => e.stopPropagation()}
                    className="shrink-0"
                  />
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="truncate font-medium">{claim.entity_key}</span>
                      <Badge variant="outline" className="shrink-0">
                        {claim.claim_type}
                      </Badge>
                      <span className={`text-sm font-mono ${confidenceColor}`}>
                        {confidencePct}%
                      </span>
                      {evidenceCount > 0 && (
                        <Badge variant="secondary" className="shrink-0 gap-1">
                          <FileText className="h-3 w-3" />
                          {evidenceCount}
                        </Badge>
                      )}
                    </div>
                    <p className="mt-1 text-sm text-muted-foreground break-words overflow-hidden" style={{ wordBreak: "break-word" }}>
                      {claim.content}
                    </p>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <Button
                      variant="outline"
                      size="sm"
                      className="text-green-600 border-green-200 hover:bg-green-50"
                      onClick={(e) => {
                        e.stopPropagation();
                        updateStateMutation.mutate({ id: claim.id, state: "active" });
                      }}
                      disabled={updateStateMutation.isPending}
                    >
                      <CheckCircle2 className="mr-1 h-4 w-4" />
                      {t("review.approve")}
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      className="text-red-600 border-red-200 hover:bg-red-50"
                      onClick={(e) => {
                        e.stopPropagation();
                        updateStateMutation.mutate({ id: claim.id, state: "incorrect" });
                      }}
                      disabled={updateStateMutation.isPending}
                    >
                      <XCircle className="mr-1 h-4 w-4" />
                      {t("review.reject")}
                    </Button>
                    {isExpanded ? (
                      <ChevronUp className="h-4 w-4" />
                    ) : (
                      <ChevronDown className="h-4 w-4" />
                    )}
                  </div>
                </div>

                {isExpanded && (
                  <>
                    <Separator />
                    <div className="space-y-3 p-3 text-sm">
                      {/* Claim metadata */}
                      <div className="grid grid-cols-2 gap-4">
                        <div>
                          <p className="text-muted-foreground">{t("review.claim_id")}</p>
                          <p className="font-mono text-xs">{claim.id}</p>
                        </div>
                        <div>
                          <p className="text-muted-foreground">{t("review.created")}</p>
                          <p>{claim.created_at ? new Date(claim.created_at).toLocaleString() : "—"}</p>
                        </div>
                        <div>
                          <p className="text-muted-foreground">{t("review.memory_level")}</p>
                          <p>{claim.memory_level ?? "—"}</p>
                        </div>
                        <div>
                          <p className="text-muted-foreground">{t("review.evidence_count")}</p>
                          <p>{evidenceCount}</p>
                        </div>
                      </div>

                      {/* Full claim text */}
                      <div>
                        <p className="text-muted-foreground">{t("review.full_text")}</p>
                        <p className="mt-1 rounded bg-muted p-2">{claim.content}</p>
                      </div>

                      {/* Evidence source details */}
                      {evidenceCount > 0 && (
                        <div>
                          <p className="mb-2 font-medium text-muted-foreground flex items-center gap-1">
                            <Database className="h-4 w-4" />
                            {t("review.evidence_sources")} ({evidenceCount})
                          </p>
                          {claimEvidence.length > 0 ? (
                            <div className="space-y-2">
                              {claimEvidence.map((ev) => (
                                <div key={ev.id} className="rounded border bg-background p-2">
                                  <div className="flex items-center gap-2 mb-1">
                                    <Badge variant="outline" className="text-xs">
                                      {ev.type || "unknown"}
                                    </Badge>
                                    <span className="truncate text-xs font-mono text-muted-foreground">
                                      {ev.source || "—"}
                                    </span>
                                    {ev.captured_at && (
                                      <span className="text-xs text-muted-foreground ml-auto">
                                        {new Date(ev.captured_at).toLocaleDateString()}
                                      </span>
                                    )}
                                  </div>
                                  {ev.content && (
                                    <p className="text-xs text-muted-foreground line-clamp-2 break-words" style={{ wordBreak: "break-word" }}>
                                      {ev.content.length > 200
                                        ? ev.content.slice(0, 200) + "..."
                                        : ev.content}
                                    </p>
                                  )}
                                </div>
                              ))}
                            </div>
                          ) : evidenceLoading ? (
                            <p className="text-xs text-muted-foreground animate-pulse">
                              {t("review.evidence_loading")}
                            </p>
                          ) : (
                            <p className="text-xs text-muted-foreground">
                              {t("review.evidence_not_found")}
                            </p>
                          )}
                        </div>
                      )}
                    </div>
                  </>
                )}
              </div>
            );
          })
        )}
      </CardContent>

      {/* Batch Approve Confirmation Dialog */}
      <Dialog open={showApproveDialog} onOpenChange={setShowApproveDialog}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t("review.confirm_approve_title")}</DialogTitle>
            <DialogDescription>
              {t("review.confirm_approve_desc", { count: selectedIds.size })}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setShowApproveDialog(false)}>
              {t("review.cancel")}
            </Button>
            <Button
              className="bg-green-600 hover:bg-green-700 text-white"
              onClick={() => {
                performBatchUpdate(Array.from(selectedIds), "active");
                setShowApproveDialog(false);
              }}
            >
              {t("review.confirm_approve")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Batch Reject Confirmation Dialog */}
      <Dialog open={showRejectDialog} onOpenChange={setShowRejectDialog}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t("review.confirm_reject_title")}</DialogTitle>
            <DialogDescription>
              {t("review.confirm_reject_desc", { count: selectedIds.size })}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setShowRejectDialog(false)}>
              {t("review.cancel")}
            </Button>
            <Button
              variant="destructive"
              onClick={() => {
                performBatchUpdate(Array.from(selectedIds), "incorrect");
                setShowRejectDialog(false);
              }}
            >
              {t("review.confirm")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Undo Toast (floating action bar at bottom) */}
      {undoState && (
        <div className="fixed bottom-6 left-1/2 -translate-x-1/2 z-50 flex items-center gap-3 rounded-lg border bg-background p-3 shadow-lg">
          <span className="text-sm text-muted-foreground">{t("review.undo_hint")}</span>
          <Button
            size="sm"
            variant="outline"
            onClick={undoBatchAction}
            disabled={batchUpdateMutation.isPending}
          >
            {t("review.undo")}
          </Button>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => setUndoState(null)}
          >
            {t("review.undo_dismiss")}
          </Button>
        </div>
      )}
    </Card>
  );
}
