import { useCallback } from "react";
import { useT } from "../../lib/i18n";
import type { Claim } from "../../lib/types";
import { Button } from "@/components/ui/button";
import { FileText } from "lucide-react";
import { toast } from "sonner";
import { downloadFile } from "../../lib/utils";

interface ClaimsExportBarProps {
  claims: Claim[];
  visible: boolean;
  onClose: () => void;
}

export default function ClaimsExportBar({ claims, visible, onClose }: ClaimsExportBarProps) {
  const t = useT();

  const handleExport = useCallback((format: "csv" | "json") => {
    if (!claims.length) {
      toast.info(t("claims.export_empty"));
      return;
    }
    let content: string;
    let filename: string;
    let mimeType: string;
    if (format === "json") {
      content = JSON.stringify(claims, null, 2);
      filename = "claims-export.json";
      mimeType = "application/json";
    } else {
      const headers = ["id", "claim_type", "entity_key", "content", "confidence", "state", "memory_level", "created_at"] as const;
      const rows = claims.map((row: Claim) =>
        headers.map((h) => {
          const val = row[h] ?? "";
          return `"${String(val).replace(/"/g, '""')}"`;
        }).join(","),
      );
      content = [headers.join(","), ...rows].join("\n");
      filename = "claims-export.csv";
      mimeType = "text/csv";
    }
    downloadFile(content, filename, mimeType);
    toast.success(t("claims.export_success", { count: claims.length, format: format.toUpperCase() }));
    onClose();
  }, [claims, onClose, t]);

  if (!visible) return null;

  return (
    <div className="flex items-center gap-2 rounded-lg border border-border bg-card p-3 shadow-sm">
      <span className="text-sm text-muted-foreground">{t("claims.export_filtered", { count: claims.length })}</span>
      <Button size="sm" variant="outline" onClick={() => handleExport("csv")} className="gap-1.5">
        <FileText className="h-3.5 w-3.5" />
        CSV
      </Button>
      <Button size="sm" variant="outline" onClick={() => handleExport("json")} className="gap-1.5">
        <FileText className="h-3.5 w-3.5" />
        JSON
      </Button>
      <Button size="sm" variant="ghost" onClick={onClose} className="ml-auto text-xs">
        {t("claims.cancel")}
      </Button>
    </div>
  );
}
