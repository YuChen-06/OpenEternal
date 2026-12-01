import { useT } from "../../lib/i18n";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";

const CLAIM_TYPES = ["", "fact", "preference", "identity", "relation", "event", "opinion"] as const;
const CLAIM_STATES = ["", "active", "superseded", "flagged", "incorrect", "outdated"] as const;
const MEMORY_LEVELS = ["", "session", "working", "long_term"] as const;

export const PAGE_SIZE_OPTIONS = [10, 20, 50, 100] as const;
export const DEFAULT_PAGE_SIZE = 50;

interface EntityOption {
  entity_key: string;
  claim_count: number;
}

interface ClaimsFiltersProps {
  claimState: string;
  setClaimState: (v: string) => void;
  claimType: string;
  setClaimType: (v: string) => void;
  entityKey: string;
  setEntityKey: (v: string) => void;
  memoryLevel: string;
  setMemoryLevel: (v: string) => void;
  pageSize: number;
  setPageSize: (v: number) => void;
  entityOptions: EntityOption[];
}

export default function ClaimsFilters({
  claimState,
  setClaimState,
  claimType,
  setClaimType,
  entityKey,
  setEntityKey,
  memoryLevel,
  setMemoryLevel,
  pageSize,
  setPageSize,
  entityOptions,
}: ClaimsFiltersProps) {
  const t = useT();

  return (
    <div className="flex flex-col sm:flex-row sm:flex-wrap items-stretch sm:items-end gap-3 sm:gap-4 rounded-lg border border-border bg-card p-3 sm:p-4">
      <div className="flex flex-col gap-1">
        <label htmlFor="claim-state" className="text-xs font-medium text-muted-foreground">
          {t("claims.filter.state")}
        </label>
        <Select value={claimState || "__all__"} onValueChange={(v) => setClaimState(v && v !== "__all__" ? v : "")}>
          <SelectTrigger className="w-full sm:w-[160px] min-h-[44px]" aria-label={t("claims.filter.state")}>
            <SelectValue placeholder={t("claims.filter.all")} />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="__all__">{t("claims.filter.all")}</SelectItem>
            {CLAIM_STATES.filter(Boolean).map((s) => (
              <SelectItem key={s} value={s}>{s}</SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor="claim-type" className="text-xs font-medium text-muted-foreground">
          {t("claims.filter.type")}
        </label>
        <Select value={claimType || "__all__"} onValueChange={(v) => setClaimType(v && v !== "__all__" ? v : "")}>
          <SelectTrigger className="w-full sm:w-[160px] min-h-[44px]" aria-label={t("claims.filter.type")}>
            <SelectValue placeholder={t("claims.filter.all")} />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="__all__">{t("claims.filter.all")}</SelectItem>
            {CLAIM_TYPES.filter(Boolean).map((ct) => (
              <SelectItem key={ct} value={ct}>{ct}</SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor="entity-key" className="text-xs font-medium text-muted-foreground">
          {t("claims.filter.entity")}
        </label>
        <Select value={entityKey || "__all__"} onValueChange={(v) => setEntityKey(v && v !== "__all__" ? v : "")}>
          <SelectTrigger className="w-full sm:w-[160px] min-h-[44px]" aria-label={t("claims.filter.entity")}>
            <SelectValue placeholder={t("claims.filter.all")} />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="__all__">{t("claims.filter.all")}</SelectItem>
            {entityOptions.map((e) => (
              <SelectItem key={e.entity_key} value={e.entity_key}>
                <span className="truncate">{e.entity_key}</span>
                <span className="ml-2 text-muted-foreground">({e.claim_count})</span>
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor="memory-level" className="text-xs font-medium text-muted-foreground">
          {t("claims.filter.memory_level")}
        </label>
        <Select value={memoryLevel || "__all__"} onValueChange={(v) => setMemoryLevel(v && v !== "__all__" ? v : "")}>
          <SelectTrigger className="w-full sm:w-[160px] min-h-[44px]" aria-label={t("claims.filter.memory_level")}>
            <SelectValue placeholder={t("claims.filter.all")} />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="__all__">{t("claims.filter.all")}</SelectItem>
            {MEMORY_LEVELS.filter(Boolean).map((l) => (
              <SelectItem key={l} value={l}>{l}</SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor="page-size" className="text-xs font-medium text-muted-foreground">
          {t("claims.filter.page_size")}
        </label>
        <Select value={String(pageSize)} onValueChange={(v) => setPageSize(Number(v) || DEFAULT_PAGE_SIZE)}>
          <SelectTrigger className="w-full sm:w-[100px] min-h-[44px]" aria-label={t("claims.filter.page_size")}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {PAGE_SIZE_OPTIONS.map((n) => (
              <SelectItem key={n} value={String(n)}>{n}</SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
    </div>
  );
}
