import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { useT } from "../../lib/i18n";
import type { ClaimAuditResult } from "../../lib/types";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter, DialogClose } from "@/components/ui/dialog";
import { toast } from "sonner";

/** Hook that owns audit mutation + result state. Call runAudit() from toolbar. */
export function useClaimAudit() {
  const t = useT();
  const [showAudit, setShowAudit] = useState(false);
  const [auditResult, setAuditResult] = useState<ClaimAuditResult | null>(null);

  const auditMutation = useMutation({
    mutationFn: () => api.claimAudit(),
    onSuccess: (data) => {
      setAuditResult(data);
      setShowAudit(true);
    },
    onError: (err: Error) => {
      toast.error(t("claims.audit_failed", { msg: err.message }));
    },
  });

  return {
    runAudit: () => auditMutation.mutate(),
    isPending: auditMutation.isPending,
    showAudit,
    setShowAudit,
    auditResult,
  };
}

interface ClaimsAuditDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  auditResult: ClaimAuditResult | null;
}

export default function ClaimsAuditDialog({ open, onOpenChange, auditResult }: ClaimsAuditDialogProps) {
  const t = useT();

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{t("claims.audit_results.title")}</DialogTitle>
        </DialogHeader>
        {auditResult && (
          <div className="space-y-4 max-h-[60vh] overflow-y-auto">
            <div className="grid grid-cols-2 gap-3">
              <div className="rounded-lg border p-3">
                <p className="text-xs text-muted-foreground">{t("claims.audit_results.orphan_claims")}</p>
                <p className="text-2xl font-bold">{auditResult.orphan_count}</p>
              </div>
              <div className="rounded-lg border p-3">
                <p className="text-xs text-muted-foreground">{t("claims.audit_results.flagged_claims")}</p>
                <p className="text-2xl font-bold">{auditResult.flagged_summary.total_flagged}</p>
              </div>
            </div>
            {auditResult.flagged_summary.total_flagged > 0 && (
              <div className="rounded-lg border p-3 space-y-2">
                <p className="text-xs font-medium text-muted-foreground">{t("claims.audit_results.flagged_by_reason")}</p>
                {Object.entries(auditResult.flagged_summary.by_reason).map(([reason, count]) => (
                  <div key={reason} className="flex items-center justify-between text-sm">
                    <span className="text-muted-foreground">{reason}</span>
                    <span className="font-mono">{count}</span>
                  </div>
                ))}
                <p className="text-xs font-medium text-muted-foreground mt-2">{t("claims.audit_results.confidence_distribution")}</p>
                <div className="flex items-center gap-4 text-sm">
                  <span className="text-muted-foreground">{t("claims.audit_results.low")}: {auditResult.flagged_summary.confidence_distribution.low}</span>
                  <span className="text-muted-foreground">{t("claims.audit_results.mid")}: {auditResult.flagged_summary.confidence_distribution.mid}</span>
                  <span className="text-muted-foreground">{t("claims.audit_results.high")}: {auditResult.flagged_summary.confidence_distribution.high}</span>
                </div>
              </div>
            )}
            {auditResult.orphan_claims.length > 0 && (
              <div className="rounded-lg border p-3 space-y-2">
                <p className="text-xs font-medium text-muted-foreground">{t("claims.audit_results.orphan_claims_desc")}</p>
                <div className="max-h-40 overflow-y-auto space-y-1">
                  {auditResult.orphan_claims.map((o) => (
                    <div key={o.claim_id} className="text-xs font-mono truncate text-muted-foreground">
                      {o.entity_key} | {o.claim_type} | {o.content_preview}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
        <DialogFooter>
          <DialogClose render={<Button variant="outline" />}>{t("claims.close")}</DialogClose>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
