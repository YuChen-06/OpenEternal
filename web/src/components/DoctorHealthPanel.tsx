import { useState, useRef, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useT } from "@/lib/i18n";
import type { DoctorResult } from "@/lib/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { RefreshCw, CheckCircle2, AlertTriangle, XCircle, Database, ChevronDown, ChevronUp, Clock } from "lucide-react";

interface HistoryEntry {
  timestamp: string;
  ok: boolean;
  warningCount: number;
}

const MAX_HISTORY = 5;

export function DoctorHealthPanel() {
  const t = useT();
  const [showHistory, setShowHistory] = useState(false);
  const [history, setHistory] = useState<HistoryEntry[]>([]);
  const lastDataRef = useRef<string>("");

  const { data, isLoading, refetch, isFetching } = useQuery({
    queryKey: ["db", "doctor"],
    queryFn: () => api.dbDoctor(),
    staleTime: 60_000,
  });

  // Track history entries when data changes
  useEffect(() => {
    if (!data || isLoading) return;
    const key = `${data.ok}-${(data.warnings ?? []).length}`;
    if (key === lastDataRef.current) return;
    lastDataRef.current = key;

    const entry: HistoryEntry = {
      timestamp: new Date().toLocaleString(),
      ok: data.ok && (data.warnings?.length ?? 0) === 0,
      warningCount: data.warnings?.length ?? 0,
    };
    setHistory((prev) => [entry, ...prev].slice(0, MAX_HISTORY));
  }, [data, isLoading]);

  if (isLoading) {
    return (
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Database className="h-5 w-5" />
            {t("doctor.title")}
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div className="flex items-center justify-center py-8 text-muted-foreground">
            {t("doctor.loading")}
          </div>
        </CardContent>
      </Card>
    );
  }

  const isHealthy = data?.ok && (data?.warnings?.length ?? 0) === 0;
  const warningCount = data?.warnings?.length ?? 0;
  const orphanCount = data?.consistency?.orphan_claims_count ?? 0;
  const brokenRefCount = data?.consistency?.broken_refs_count ?? 0;

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center justify-between">
          <CardTitle className="flex items-center gap-2">
            <Database className="h-5 w-5" />
            {t("doctor.title")}
            {isHealthy ? (
              <Badge variant="default" className="bg-green-600">
                <CheckCircle2 className="mr-1 h-3 w-3" />
                {t("doctor.healthy")}
              </Badge>
            ) : (
              <Badge variant="destructive">
                <AlertTriangle className="mr-1 h-3 w-3" />
                {t("doctor.has_issues")}
              </Badge>
            )}
          </CardTitle>
          <Button
            variant="outline"
            size="sm"
            onClick={() => refetch()}
            disabled={isFetching}
          >
            <RefreshCw className={`mr-1 h-4 w-4 ${isFetching ? "animate-spin" : ""}`} />
            {t("doctor.refresh")}
          </Button>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        {/* Schema & Table Summary */}
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <div className="space-y-1">
            <p className="text-sm text-muted-foreground">{t("doctor.schema_version")}</p>
            <p className="text-2xl font-bold">{data?.schema_version ?? "—"}</p>
          </div>
          <div className="space-y-1">
            <p className="text-sm text-muted-foreground">{t("doctor.evidence_count")}</p>
            <p className="text-2xl font-bold">{data?.counts?.evidence ?? 0}</p>
          </div>
          <div className="space-y-1">
            <p className="text-sm text-muted-foreground">{t("doctor.claims_count")}</p>
            <p className="text-2xl font-bold">{data?.counts?.claim ?? data?.counts?.claims ?? 0}</p>
          </div>
          <div className="space-y-1">
            <p className="text-sm text-muted-foreground">{t("doctor.person_coverage")}</p>
            <p className="text-2xl font-bold">{data?.person_coverage?.coverage_pct ?? 0}%</p>
          </div>
        </div>

        {/* Consistency Issues */}
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
          <div className="flex items-center gap-2 rounded-lg border p-3">
            {orphanCount === 0 ? (
              <CheckCircle2 className="h-5 w-5 text-green-600" />
            ) : (
              <XCircle className="h-5 w-5 text-destructive" />
            )}
            <div>
              <p className="text-sm font-medium">{t("doctor.orphan_claims")}</p>
              <p className="text-lg font-bold">{orphanCount}</p>
            </div>
          </div>
          <div className="flex items-center gap-2 rounded-lg border p-3">
            {brokenRefCount === 0 ? (
              <CheckCircle2 className="h-5 w-5 text-green-600" />
            ) : (
              <XCircle className="h-5 w-5 text-destructive" />
            )}
            <div>
              <p className="text-sm font-medium">{t("doctor.broken_refs")}</p>
              <p className="text-lg font-bold">{brokenRefCount}</p>
            </div>
          </div>
          <div className="flex items-center gap-2 rounded-lg border p-3">
            {warningCount === 0 ? (
              <CheckCircle2 className="h-5 w-5 text-green-600" />
            ) : (
              <AlertTriangle className="h-5 w-5 text-yellow-600" />
            )}
            <div>
              <p className="text-sm font-medium">{t("doctor.warnings")}</p>
              <p className="text-lg font-bold">{warningCount}</p>
            </div>
          </div>
        </div>

        {/* Warnings List */}
        {warningCount > 0 && (
          <div className="rounded-lg border border-yellow-200 bg-yellow-50 p-3 dark:border-yellow-800 dark:bg-yellow-950">
            <p className="mb-2 text-sm font-medium">{t("doctor.warnings_list")}</p>
            <ul className="space-y-1 text-sm">
              {data?.warnings?.map((w, i) => (
                <li key={i} className="flex items-start gap-2">
                  <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0 text-yellow-600" />
                  <span>{w}</span>
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Issue Summary */}
        {(orphanCount > 0 || brokenRefCount > 0 || warningCount > 0) && (
          <div className="rounded-lg border p-3">
            <p className="mb-2 text-sm font-medium">{t("doctor.issue_summary")}</p>
            <div className="flex flex-wrap gap-2">
              {orphanCount > 0 && (
                <Badge variant="destructive" className="gap-1">
                  <XCircle className="h-3 w-3" />
                  {t("doctor.orphan_claims")}: {orphanCount}
                </Badge>
              )}
              {brokenRefCount > 0 && (
                <Badge variant="destructive" className="gap-1">
                  <XCircle className="h-3 w-3" />
                  {t("doctor.broken_refs")}: {brokenRefCount}
                </Badge>
              )}
              {warningCount > 0 && (
                <Badge variant="secondary" className="gap-1 bg-yellow-100 text-yellow-800 dark:bg-yellow-900 dark:text-yellow-200">
                  <AlertTriangle className="h-3 w-3" />
                  {t("doctor.warnings")}: {warningCount}
                </Badge>
              )}
              {data?.person_coverage?.coverage_pct !== undefined && data.person_coverage.coverage_pct < 50 && (
                <Badge variant="secondary" className="gap-1 bg-orange-100 text-orange-800 dark:bg-orange-900 dark:text-orange-200">
                  <AlertTriangle className="h-3 w-3" />
                  {t("doctor.low_coverage")}: {data.person_coverage.coverage_pct}%
                </Badge>
              )}
            </div>
          </div>
        )}

        {/* History Section */}
        <div className="rounded-lg border">
          <button
            type="button"
            className="flex w-full items-center justify-between p-3 text-sm font-medium hover:bg-muted/50 transition-colors min-h-[44px]"
            onClick={() => setShowHistory((prev) => !prev)}
            aria-expanded={showHistory}
          >
            <span className="flex items-center gap-2">
              <Clock className="h-4 w-4" />
              {t("doctor.history.title")}
              {history.length > 0 && (
                <Badge variant="secondary" className="text-xs">{history.length}</Badge>
              )}
            </span>
            {showHistory ? (
              <ChevronUp className="h-4 w-4 text-muted-foreground" />
            ) : (
              <ChevronDown className="h-4 w-4 text-muted-foreground" />
            )}
          </button>
          {showHistory && (
            <div className="border-t">
              {history.length === 0 ? (
                <p className="p-3 text-sm text-muted-foreground text-center">
                  {t("doctor.history.empty")}
                </p>
              ) : (
                <div className="divide-y">
                  <div className="grid grid-cols-3 gap-2 px-3 py-2 text-xs font-medium text-muted-foreground">
                    <span>{t("doctor.history.timestamp")}</span>
                    <span>{t("doctor.history.status")}</span>
                    <span>{t("doctor.history.warnings")}</span>
                  </div>
                  {history.map((entry, i) => (
                    <div key={i} className="grid grid-cols-3 gap-2 px-3 py-2 text-sm">
                      <span className="text-xs text-muted-foreground truncate">
                        {entry.timestamp}
                      </span>
                      <span>
                        {entry.ok ? (
                          <Badge variant="default" className="bg-green-600 text-xs gap-1">
                            <CheckCircle2 className="h-3 w-3" />
                            {t("doctor.history.ok")}
                          </Badge>
                        ) : (
                          <Badge variant="destructive" className="text-xs gap-1">
                            <AlertTriangle className="h-3 w-3" />
                            {t("doctor.history.warning")}
                          </Badge>
                        )}
                      </span>
                      <span className="text-sm">{entry.warningCount}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
