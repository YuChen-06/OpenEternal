import { useT } from "../../lib/i18n";
import { Button } from "@/components/ui/button";
import { Trash2, ArrowUp, ArrowDown } from "lucide-react";

interface ClaimsBulkActionsProps {
  selectedCount: number;
  onPromote: () => void;
  onDemote: () => void;
  onDelete: () => void;
  onClear: () => void;
  stateDisabled: boolean;
  deleteDisabled: boolean;
}

export default function ClaimsBulkActions({
  selectedCount,
  onPromote,
  onDemote,
  onDelete,
  onClear,
  stateDisabled,
  deleteDisabled,
}: ClaimsBulkActionsProps) {
  const t = useT();

  if (selectedCount === 0) return null;

  return (
    <div className="flex items-center gap-3 rounded-lg border border-primary/30 bg-primary/5 p-3">
      <span className="text-sm font-medium text-foreground">
        {t("claims.batch.selected", { count: selectedCount })}
      </span>
      <div className="flex items-center gap-2">
        <Button
          size="sm"
          variant="outline"
          onClick={onPromote}
          disabled={stateDisabled}
          className="gap-1.5"
        >
          <ArrowUp className="h-3.5 w-3.5" />
          {t("claims.batch.promote")}
        </Button>
        <Button
          size="sm"
          variant="outline"
          onClick={onDemote}
          disabled={stateDisabled}
          className="gap-1.5"
        >
          <ArrowDown className="h-3.5 w-3.5" />
          {t("claims.batch.demote")}
        </Button>
        <Button
          size="sm"
          variant="destructive"
          onClick={onDelete}
          disabled={deleteDisabled}
          className="gap-1.5"
        >
          <Trash2 className="h-3.5 w-3.5" />
          {t("claims.batch.delete")}
        </Button>
      </div>
      <Button
        size="sm"
        variant="ghost"
        onClick={onClear}
        className="ml-auto text-xs"
      >
        {t("claims.batch.clear")}
      </Button>
    </div>
  );
}
