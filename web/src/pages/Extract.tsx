import { useT, useLocale, type TranslationKey } from "../lib/i18n";
import {
  Card,
  CardHeader,
  CardTitle,
  CardDescription,
  CardContent,
} from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { NumberInput } from "@/components/ui/number-input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Tooltip,
  TooltipTrigger,
  TooltipContent,
  TooltipProvider,
} from "@/components/ui/tooltip";
import Spinner from "../components/Spinner";
import ErrorBanner from "../components/ErrorBanner";
import {
  Square,
  Zap,
  Eye,
  Clock,
  CheckCircle2,
  AlertTriangle,
  History,
  ChevronDown,
  ChevronUp,
  HelpCircle,
} from "lucide-react";
import type { ExtractResponse } from "../lib/types";
import { SOURCE_TYPES } from "../lib/types";
import { formatRelativeTime } from "@/lib/date";
import { useExtractForm } from "@/hooks/useExtractForm";
import { useExtractStream, formatDuration } from "@/hooks/useExtractStream";
import { useExtractHistory } from "@/hooks/useExtractHistory";

// ---------------------------------------------------------------------------
// ParamLabel — helper for form field labels with tooltips
// ---------------------------------------------------------------------------

function ParamLabel({
  htmlFor,
  labelKey,
  tooltipKey,
  t,
}: {
  htmlFor: string;
  labelKey: TranslationKey;
  tooltipKey: TranslationKey;
  t: (key: TranslationKey, params?: Record<string, string | number>) => string;
}) {
  return (
    <div className="flex items-center gap-1.5">
      <label htmlFor={htmlFor} className="text-xs font-medium text-muted-foreground">
        {t(labelKey)}
      </label>
      <Tooltip>
        <TooltipTrigger>
          <HelpCircle className="h-3.5 w-3.5 text-muted-foreground/60" />
        </TooltipTrigger>
        <TooltipContent side="top">{t(tooltipKey)}</TooltipContent>
      </Tooltip>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Extract — page component (thin orchestrator)
// ---------------------------------------------------------------------------

export default function Extract() {
  const t = useT();
  const { locale } = useLocale();

  // --- Hooks ---
  const form = useExtractForm();
  const history = useExtractHistory();
  const stream = useExtractStream(t, history.addHistoryEntry);

  // --- Actions ---
  const handleRunClick = () => stream.handleStart(form.buildRequestBody());
  const handlePreviewClick = () => stream.handlePreview(form.buildRequestBody());

  return (
    <TooltipProvider delay={300}>
    <div className="space-y-6">
      {/* Header + Quick Extract hero */}
      <div className="rounded-lg border border-border bg-muted/30 p-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-2xl font-bold tracking-tight">{t("extract.title")}</h2>
            <p className="mt-1 text-sm text-muted-foreground">{t("extract.desc")}</p>
          </div>
          <div className="flex items-center gap-2">
            {stream.running ? (
              <Button variant="destructive" size="lg" onClick={stream.handleStop}>
                <Square className="mr-1.5 h-4 w-4" />
                {t("extract.action.stop")}
              </Button>
            ) : (
              <Button size="lg" onClick={handleRunClick} className="min-w-[160px]">
                <Zap className="mr-1.5 h-4 w-4" />
                {t("extract.run")}
              </Button>
            )}
          </div>
        </div>
      </div>

      {/* Config card - essential params */}
      <Card>
        <CardHeader>
          <CardTitle>{t("extract.config.title")}</CardTitle>
          <CardDescription>{t("extract.config.desc")}</CardDescription>
        </CardHeader>
        <CardContent>
          <div className="flex flex-wrap items-end gap-6">
            {/* Limit */}
            <div className="flex flex-col gap-1.5">
              <ParamLabel
                htmlFor="extract-limit"
                labelKey="extract.config.limit"
                tooltipKey="extract.tooltip.limit"
                t={t}
              />
              <NumberInput
                id="extract-limit"
                value={form.limit}
                onChange={form.setLimit}
                min={1}
                max={5000}
                step={10}
                disabled={stream.running}
              />
            </div>

            {/* Source type */}
            <div className="flex flex-col gap-1.5">
              <ParamLabel
                htmlFor="extract-source-type"
                labelKey="extract.config.source_type"
                tooltipKey="extract.tooltip.source_type"
                t={t}
              />
              <Select
                value={form.sourceType}
                onValueChange={(v) => form.setSourceType(v ?? "")}
                disabled={stream.running}
              >
                <SelectTrigger id="extract-source-type" className="w-32">
                  <SelectValue placeholder={t("extract.config.all")} />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="">{t("extract.config.all")}</SelectItem>
                  {SOURCE_TYPES.filter(Boolean).map((st) => (
                    <SelectItem key={st} value={st}>
                      {st}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            {/* Conversation selector */}
            <div className="flex flex-col gap-1.5">
              <ParamLabel
                htmlFor="extract-conversation"
                labelKey="extract.config.conversation"
                tooltipKey="extract.tooltip.conversation"
                t={t}
              />
              <Select
                value={form.conversationId}
                onValueChange={(v) => form.setConversationId(v ?? "")}
                disabled={stream.running}
              >
                <SelectTrigger id="extract-conversation" className="w-40">
                  <SelectValue placeholder={t("extract.config.all")} />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="">{t("extract.config.all")}</SelectItem>
                  {form.conversationsData?.conversations?.map((conv) => (
                    <SelectItem key={conv.id} value={conv.id}>
                      {conv.title}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            {/* Preview button */}
            <Button
              variant="outline"
              onClick={handlePreviewClick}
              disabled={stream.running || stream.previewLoading}
            >
              {stream.previewLoading ? (
                <Spinner size="sm" />
              ) : (
                <Eye className="mr-1.5 h-4 w-4" />
              )}
              {t("extract.action.preview")}
            </Button>
          </div>

          {/* Advanced settings toggle */}
          <div className="mt-4 border-t border-border pt-4">
            <button
              type="button"
              onClick={() => form.setShowAdvanced(!form.showAdvanced)}
              className="flex items-center gap-2 text-sm font-medium text-muted-foreground hover:text-foreground transition-colors"
            >
              {form.showAdvanced ? (
                <ChevronUp className="h-4 w-4" />
              ) : (
                <ChevronDown className="h-4 w-4" />
              )}
              {t("extract.advanced")}
            </button>

            {form.showAdvanced && (
              <div className="mt-4 flex flex-wrap items-end gap-6">
                {/* Context window */}
                <div className="flex flex-col gap-1.5">
                  <ParamLabel
                    htmlFor="extract-context-window"
                    labelKey="extract.config.context_window"
                    tooltipKey="extract.tooltip.context_window"
                    t={t}
                  />
                  <NumberInput
                    id="extract-context-window"
                    value={form.contextWindow}
                    onChange={form.setContextWindow}
                    min={0}
                    max={50}
                    step={1}
                    disabled={stream.running}
                  />
                </div>

                {/* Auto group by person */}
                <label className="flex items-center gap-2 text-sm">
                  <Checkbox
                    checked={form.autoGroupByPerson}
                    onCheckedChange={(checked) => form.setAutoGroupByPerson(checked)}
                    disabled={stream.running}
                  />
                  {t("extract.config.auto_group")}
                  <Tooltip>
                    <TooltipTrigger>
                      <HelpCircle className="h-3.5 w-3.5 text-muted-foreground/60" />
                    </TooltipTrigger>
                    <TooltipContent side="top">{t("extract.tooltip.auto_group")}</TooltipContent>
                  </Tooltip>
                </label>
              </div>
            )}
          </div>
        </CardContent>
      </Card>

      {/* Preview error */}
      {stream.previewError && (
        <ErrorBanner message={stream.previewError} retry={() => stream.setPreviewError(null)} />
      )}

      {/* Extraction error */}
      {stream.error && <ErrorBanner message={stream.error} retry={() => stream.setError(null)} />}

      {/* Stream errors */}
      {stream.streamErrors.length > 0 && (
        <Card className="border-destructive/50">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-destructive">
              <AlertTriangle className="h-4 w-4" />
              {t("extract.errors.title", { count: stream.streamErrors.length })}
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="max-h-32 space-y-1 overflow-y-auto">
              {stream.streamErrors.map((msg, i) => (
                <p key={i} className="text-xs text-muted-foreground">{msg}</p>
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      {/* Evidence Preview */}
      {stream.previewData && !stream.running && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Eye className="h-4 w-4" />
              {t("extract.preview.title")}
              <span className="text-sm font-normal text-muted-foreground">
                ({stream.previewData.length} {t("extract.preview.items")})
              </span>
            </CardTitle>
            <CardDescription>{t("extract.preview.desc")}</CardDescription>
          </CardHeader>
          <CardContent>
            <div className="max-h-64 space-y-2 overflow-y-auto">
              {stream.previewData.map((item) => (
                <div
                  key={item.id}
                  className="rounded-md border border-border bg-muted/30 p-3"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2 text-xs text-muted-foreground">
                        <span className="inline-block rounded bg-primary/10 px-1.5 py-0.5 font-medium text-primary">
                          {item.type}
                        </span>
                        <span>{item.source}</span>
                        <span>{item.content_length} chars</span>
                        {item.captured_at && (
                          <span>
                            {new Date(item.captured_at).toLocaleDateString()}
                          </span>
                        )}
                      </div>
                      <p className="mt-1 line-clamp-2 text-sm">{item.content_preview}</p>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      {/* Streaming progress */}
      {stream.running && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Zap className="h-4 w-4 animate-pulse text-primary" />
              {t("extract.progress.title")}
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="space-y-4">
              {/* Main progress bar */}
              {stream.progressPct !== null && (
                <div>
                  <div className="mb-1 flex justify-between text-xs text-muted-foreground">
                    <span>
                      {stream.streamProgress?.completed ?? 0} / {stream.streamProgress?.total ?? 0}
                    </span>
                    <div className="flex items-center gap-3">
                      {stream.eta && (
                        <span className="flex items-center gap-1">
                          <Clock className="h-3 w-3" />
                          {t("extract.progress.eta", { time: stream.eta })}
                        </span>
                      )}
                      <span>{stream.progressPct}%</span>
                    </div>
                  </div>
                  <div
                    role="progressbar"
                    aria-valuenow={stream.progressPct}
                    aria-valuemin={0}
                    aria-valuemax={100}
                    className="h-3 overflow-hidden rounded-full bg-muted"
                  >
                    <div
                      className="h-full rounded-full bg-primary transition-all duration-300"
                      style={{ width: `${stream.progressPct}%` }}
                    />
                  </div>
                </div>
              )}

              {/* Claims counter */}
              {stream.streamProgress?.claims_so_far != null && (
                <div className="flex items-center gap-4 text-sm">
                  <span className="text-muted-foreground">
                    {t("extract.progress.claims", { count: stream.streamProgress.claims_so_far })}
                  </span>
                  {stream.claimEvents.length > 0 && (
                    <span className="text-xs text-muted-foreground">
                      ({stream.claimEvents.length} {t("extract.progress.claim_events")})
                    </span>
                  )}
                </div>
              )}

              {/* Current entity */}
              {stream.streamProgress?.entity_key && (
                <p className="text-xs text-muted-foreground">
                  {t("extract.progress.entity", { name: stream.streamProgress.entity_key })}
                </p>
              )}

              {/* Waiting state */}
              {stream.progressPct === null && (
                <div className="flex items-center gap-2 text-sm text-muted-foreground">
                  <Spinner size="sm" />
                  {t("extract.progress.waiting")}
                </div>
              )}

              {/* Live claim feed */}
              {stream.claimEvents.length > 0 && (
                <div className="rounded-md border border-border bg-muted/20 p-3">
                  <p className="mb-2 text-xs font-medium text-muted-foreground">
                    {t("extract.progress.live_feed")}
                  </p>
                  <div className="max-h-32 space-y-1 overflow-y-auto">
                    {stream.claimEvents.slice(-8).map((evt, i) => (
                      <div key={i} className="flex items-center gap-2 text-xs">
                        <CheckCircle2 className="h-3 w-3 shrink-0 text-green-500" />
                        <span className="truncate font-medium">{evt.entity_key}</span>
                        <span className="truncate text-muted-foreground">{evt.content}</span>
                        {evt.confidence != null && (
                          <span className="shrink-0 text-muted-foreground">
                            {(evt.confidence * 100).toFixed(0)}%
                          </span>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </CardContent>
        </Card>
      )}

      {/* Sync result (fallback) */}
      {stream.syncResult && (
        <ResultCard result={stream.syncResult} t={t} />
      )}

      {/* Stream completion event */}
      {!stream.running && stream.streamEvents.some((e) => e.type === "complete") && (
        <Card>
          <CardHeader>
            <CardTitle>{t("extract.result.title")}</CardTitle>
          </CardHeader>
          <CardContent>
            {(() => {
              const complete = stream.streamEvents.find((e) => e.type === "complete");
              if (!complete) return null;
              return (
                <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                  <StatItem
                    label={t("extract.result.evidence_processed")}
                    value={complete.evidence_processed ?? 0}
                  />
                  <StatItem
                    label={t("extract.result.claims_extracted")}
                    value={complete.claims_extracted ?? 0}
                  />
                  <StatItem
                    label={t("extract.result.claims_merged")}
                    value={complete.claims_merged ?? 0}
                  />
                  <StatItem
                    label={t("extract.result.claims_blocked")}
                    value={complete.claims_blocked ?? 0}
                  />
                  <StatItem
                    label={t("extract.result.claims_flagged")}
                    value={complete.claims_flagged ?? 0}
                  />
                  <StatItem
                    label={t("extract.result.llm_failures")}
                    value={complete.llm_failures ?? 0}
                  />
                  <StatItem
                    label={t("extract.result.duration")}
                    value={formatDuration(complete.duration_seconds ?? 0)}
                  />
                </div>
              );
            })()}
          </CardContent>
        </Card>
      )}

      {/* Extraction History */}
      {history.history.length > 0 && (
        <Card>
          <CardHeader
            className="cursor-pointer select-none"
            onClick={() => history.setHistoryExpanded(!history.historyExpanded)}
          >
            <CardTitle className="flex items-center gap-2">
              <History className="h-4 w-4" />
              {t("extract.history.title")}
              <span className="text-sm font-normal text-muted-foreground">
                ({history.history.length})
              </span>
              <span className="ml-auto">
                {history.historyExpanded ? (
                  <ChevronUp className="h-4 w-4" />
                ) : (
                  <ChevronDown className="h-4 w-4" />
                )}
              </span>
            </CardTitle>
          </CardHeader>
          {history.historyExpanded && (
            <CardContent>
              <div className="space-y-3">
                {history.history.map((entry) => (
                  <div
                    key={entry.id}
                    className="rounded-md border border-border bg-muted/20 p-3"
                  >
                    <div className="flex items-center justify-between text-xs text-muted-foreground">
                      <span>{formatRelativeTime(new Date(entry.timestamp).toISOString(), locale)}</span>
                      {entry.result && (
                        <span>
                          {entry.result.claims_extracted} claims /{" "}
                          {entry.result.evidence_processed} evidence /{" "}
                          {formatDuration(entry.result.duration_seconds)}
                        </span>
                      )}
                    </div>
                    <div className="mt-1 flex flex-wrap gap-2 text-xs">
                      <span className="rounded bg-muted px-1.5 py-0.5">
                        limit={entry.request.limit}
                      </span>
                      {entry.request.source_type && (
                        <span className="rounded bg-muted px-1.5 py-0.5">
                          type={entry.request.source_type}
                        </span>
                      )}
                      {entry.request.auto_group_by_person && (
                        <span className="rounded bg-muted px-1.5 py-0.5">
                          auto-group
                        </span>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </CardContent>
          )}
        </Card>
      )}
    </div>
    </TooltipProvider>
  );
}

// ---------------------------------------------------------------------------
// ResultCard / StatItem — presentational helpers
// ---------------------------------------------------------------------------

function ResultCard({
  result,
  t,
}: {
  result: ExtractResponse;
  t: (key: TranslationKey, params?: Record<string, string | number>) => string;
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("extract.result.title")}</CardTitle>
      </CardHeader>
      <CardContent>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <StatItem
            label={t("extract.result.evidence_processed")}
            value={result.evidence_processed}
          />
          <StatItem
            label={t("extract.result.claims_extracted")}
            value={result.claims_extracted}
          />
          <StatItem
            label={t("extract.result.claims_merged")}
            value={result.claims_merged}
          />
          <StatItem
            label={t("extract.result.claims_blocked")}
            value={result.claims_blocked}
          />
          <StatItem
            label={t("extract.result.claims_flagged")}
            value={result.claims_flagged}
          />
          <StatItem
            label={t("extract.result.llm_failures")}
            value={result.llm_failures}
          />
          <StatItem
            label={t("extract.result.persons_processed")}
            value={result.persons_processed}
          />
          <StatItem
            label={t("extract.result.duration")}
            value={formatDuration(result.duration_seconds)}
          />
        </div>
      </CardContent>
    </Card>
  );
}

function StatItem({ label, value }: { label: string; value: number | string }) {
  return (
    <div className="rounded-lg border border-border bg-muted/30 p-3">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="mt-1 text-lg font-semibold">{value}</p>
    </div>
  );
}
