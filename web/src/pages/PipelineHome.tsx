import { useMemo } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useT, useLocale } from "@/lib/i18n";
import { formatRelativeTime } from "@/lib/date";
import { api } from "@/lib/api";
import ErrorBanner from "@/components/ErrorBanner";
import PipelineStageCard from "@/components/PipelineStageCard";
import { buttonVariants } from "@/components/ui/button";
import {
  Tooltip,
  TooltipTrigger,
  TooltipContent,
  TooltipProvider,
} from "@/components/ui/tooltip";
import {
  FileSearch,
  FileText,
  BrainCircuit,
  Layers,
  Moon,
  Clock,
  Zap,
  ArrowRight,
  Cpu,
  Search,
} from "lucide-react";
import type { PipelineStage } from "@/components/PipelineStageCard";

const STAGES: PipelineStage[] = [
  {
    id: "evidence",
    titleKey: "pipeline.evidence",
    icon: FileSearch,
    route: "/evidence",
    color: "text-emerald-600 dark:text-emerald-400",
    bgColor: "bg-emerald-50 dark:bg-emerald-950/30",
    borderColor: "border-emerald-200 dark:border-emerald-800",
    ctaKey: "nav.evidence",
    emptyHintKey: "pipeline.evidence.empty",
  },
  {
    id: "claims",
    titleKey: "pipeline.claims",
    icon: BrainCircuit,
    route: "/claims",
    color: "text-blue-600 dark:text-blue-400",
    bgColor: "bg-blue-50 dark:bg-blue-950/30",
    borderColor: "border-blue-200 dark:border-blue-800",
    ctaKey: "nav.extract",
    emptyHintKey: "pipeline.claims.empty",
  },
  {
    id: "memories",
    titleKey: "pipeline.memories",
    icon: Layers,
    route: "/claims",
    color: "text-violet-600 dark:text-violet-400",
    bgColor: "bg-violet-50 dark:bg-violet-950/30",
    borderColor: "border-violet-200 dark:border-violet-800",
    ctaKey: "pipeline.memories.cta",
    emptyHintKey: "pipeline.memories.empty",
  },
  {
    id: "dreams",
    titleKey: "pipeline.dreams",
    icon: Moon,
    route: "/settings",
    color: "text-amber-600 dark:text-amber-400",
    bgColor: "bg-amber-50 dark:bg-amber-950/30",
    borderColor: "border-amber-200 dark:border-amber-800",
    ctaKey: "settings.dream.title",
    emptyHintKey: "pipeline.dreams.empty",
  },
];

const QUICK_START_STEPS = [
  {
    id: "upload",
    icon: FileSearch,
    route: "/evidence",
    titleKey: "pipeline.empty.step.upload.title",
    descKey: "pipeline.empty.step.upload.desc",
    tipKey: "pipeline.empty.step.upload.tip",
    color: "text-emerald-600 dark:text-emerald-400",
    bgColor: "bg-emerald-50 dark:bg-emerald-950/30",
    borderColor: "border-emerald-200 dark:border-emerald-800",
  },
  {
    id: "extract",
    icon: BrainCircuit,
    route: "/extract",
    titleKey: "pipeline.empty.step.extract.title",
    descKey: "pipeline.empty.step.extract.desc",
    tipKey: "pipeline.empty.step.extract.tip",
    color: "text-blue-600 dark:text-blue-400",
    bgColor: "bg-blue-50 dark:bg-blue-950/30",
    borderColor: "border-blue-200 dark:border-blue-800",
  },
  {
    id: "claims",
    icon: Layers,
    route: "/claims",
    titleKey: "pipeline.empty.step.claims.title",
    descKey: "pipeline.empty.step.claims.desc",
    tipKey: "pipeline.empty.step.claims.tip",
    color: "text-violet-600 dark:text-violet-400",
    bgColor: "bg-violet-50 dark:bg-violet-950/30",
    borderColor: "border-violet-200 dark:border-violet-800",
  },
  {
    id: "graph",
    icon: Moon,
    route: "/graph",
    titleKey: "pipeline.empty.step.graph.title",
    descKey: "pipeline.empty.step.graph.desc",
    tipKey: "pipeline.empty.step.graph.tip",
    color: "text-amber-600 dark:text-amber-400",
    bgColor: "bg-amber-50 dark:bg-amber-950/30",
    borderColor: "border-amber-200 dark:border-amber-800",
  },
] as const;

function QuickStartStep({ step, index }: { step: (typeof QUICK_START_STEPS)[number]; index: number }) {
  const t = useT();
  const Icon = step.icon;

  return (
    <TooltipProvider delay={300}>
      <Tooltip>
        <TooltipTrigger
          render={
            <Link
              to={step.route}
              className={`group relative flex items-start gap-3 rounded-lg border p-3 transition-colors hover:ring-2 hover:ring-primary/20 ${step.borderColor} ${step.bgColor}`}
            />
          }
        >
            {/* Step number badge */}
            <div className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border ${step.borderColor} bg-white dark:bg-card`}>
              <span className={`text-xs font-bold ${step.color}`}>{index + 1}</span>
            </div>

            {/* Content */}
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-1.5">
                <Icon className={`h-4 w-4 ${step.color}`} />
                <h3 className="text-sm font-medium text-foreground">{t(step.titleKey)}</h3>
              </div>
              <p className="mt-0.5 text-xs text-muted-foreground leading-relaxed">{t(step.descKey)}</p>
            </div>

            {/* Arrow */}
            <ArrowRight className="mt-1 h-4 w-4 shrink-0 text-muted-foreground/50 transition-transform group-hover:translate-x-0.5 group-hover:text-primary" />
        </TooltipTrigger>
        <TooltipContent side="right" sideOffset={8}>
          <p>{t(step.tipKey)}</p>
        </TooltipContent>
      </Tooltip>
    </TooltipProvider>
  );
}

function EmptyPipelineHint() {
  const t = useT();
  return (
    <div className="rounded-2xl border border-border bg-card p-6 shadow-sm">
      {/* Header */}
      <div className="mb-5 text-center">
        <div className="mx-auto mb-2 flex h-10 w-10 items-center justify-center rounded-full bg-primary/10">
          <BrainCircuit className="h-5 w-5 text-primary" />
        </div>
        <h2 className="text-lg font-semibold text-foreground">{t("pipeline.empty.title")}</h2>
        <p className="mt-1 text-sm text-muted-foreground">{t("pipeline.empty.desc")}</p>
      </div>

      {/* Step-by-step guide */}
      <div className="relative space-y-0">
        {/* Vertical connector line */}
        <div className="absolute left-[1.375rem] top-5 bottom-5 w-px bg-border" />

        <div className="relative space-y-2">
          {QUICK_START_STEPS.map((step, i) => (
            <QuickStartStep key={step.id} step={step} index={i} />
          ))}
        </div>
      </div>

      {/* CLI hint footer */}
      <div className="mt-5 rounded-lg bg-muted/50 px-4 py-2.5 text-center">
        <p className="text-xs text-muted-foreground">
          {t("pipeline.empty.cli_hint")}
        </p>
      </div>
    </div>
  );
}

export default function PipelineHome() {
  const t = useT();
  const { locale } = useLocale();

  const {
    data: dbStatus,
    isLoading: dbLoading,
    error: dbError,
    refetch: refetchDb,
  } = useQuery({
    queryKey: ["dbStatus"],
    queryFn: () => api.dbStatus(),
    staleTime: 30_000,
    refetchInterval: 60_000,
    retry: 1,
  });

  const {
    data: claimStats,
    isLoading: statsLoading,
    error: statsError,
    refetch: refetchStats,
  } = useQuery({
    queryKey: ["claimStats"],
    queryFn: () => api.claimStats(),
    staleTime: 30_000,
    refetchInterval: 60_000,
    retry: 1,
  });

  const {
    data: dashboard,
  } = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => api.dbDashboard(),
    staleTime: 60_000,
    refetchInterval: 120_000,
    retry: 1,
  });

  const {
    data: llmHealth,
  } = useQuery({
    queryKey: ["llmHealth"],
    queryFn: () => api.llmHealth(),
    staleTime: 60_000,
    retry: 1,
  });

  const isLoading = dbLoading || statsLoading;
  const error = dbError || statsError;

  const evidenceCount = dbStatus?.counts?.evidence ?? dbStatus?.evidence_count ?? null;
  const claimsCount = dbStatus?.counts?.claim ?? dbStatus?.claim_count ?? null;

  const memoriesCount = useMemo(() => {
    if (!claimStats?.by_memory_level) return null;
    const levels = claimStats.by_memory_level;
    // Sum all levels except "raw" (which are unprocessed claims)
    return Object.entries(levels)
      .filter(([level]) => level !== "raw")
      .reduce((sum, [, count]) => sum + count, 0);
  }, [claimStats]);

  const lastDream = dashboard?.activity?.last_dream;
  const dreamsSubtext = lastDream
    ? t("pipeline.dreams.last", { time: formatRelativeTime(lastDream, locale) })
    : t("pipeline.dreams.never");

  const allEmpty = !isLoading && evidenceCount === 0 && claimsCount === 0 && (memoriesCount === null || memoriesCount === 0);

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      {/* Header */}
      <div className="relative overflow-hidden rounded-2xl border border-border bg-card px-6 py-6 text-center shadow-sm">
        <div className="absolute inset-0 bg-gradient-to-br from-primary/5 via-transparent to-primary/10 dark:from-primary/10 dark:via-transparent dark:to-primary/5" />
        <div className="relative">
          <h2 className="text-2xl font-bold tracking-tight text-foreground">{t("pipeline.title")}</h2>
          <p className="mt-1 text-sm text-muted-foreground">{t("pipeline.desc")}</p>
        </div>
      </div>

      {/* Error */}
      {error && (
        <ErrorBanner
          message={t("pipeline.load_error")}
          retry={() => {
            refetchDb();
            refetchStats();
          }}
        />
      )}

      {/* Empty state */}
      {allEmpty && <EmptyPipelineHint />}

      {/* Pipeline cards */}
      {!allEmpty && (
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
          {STAGES.map((stage, i) => {
            let count: number | null = null;
            let subtext: string | undefined;

            if (stage.id === "evidence") {
              count = evidenceCount;
            } else if (stage.id === "claims") {
              count = claimsCount;
            } else if (stage.id === "memories") {
              count = memoriesCount;
            } else if (stage.id === "dreams") {
              // Dreams is an operation, not a data store - show last run time
              count = null;
              subtext = dreamsSubtext;
            }

            return (
              <PipelineStageCard
                key={stage.id}
                stage={stage}
                count={count}
                subtext={subtext}
                isLoading={isLoading}
                isLast={i === STAGES.length - 1}
              />
            );
          })}
        </div>
      )}

      {/* Provider status + Quick actions */}
      <div className="grid gap-3 grid-cols-1 sm:grid-cols-2">
        {/* Provider status */}
        <div className="rounded-xl border border-border bg-card p-4 shadow-sm">
          <div className="flex items-center gap-2 mb-3">
            <Cpu className="h-4 w-4 text-muted-foreground" />
            <h3 className="text-sm font-medium text-card-foreground">{t("pipeline.provider.title")}</h3>
          </div>
          {llmHealth ? (
            <div className="space-y-2">
              <div className="flex items-center gap-2">
                <div className={`h-2 w-2 rounded-full ${llmHealth.configured ? "bg-green-500" : "bg-amber-500"}`} />
                <span className="text-sm text-foreground">
                  {llmHealth.configured ? t("pipeline.provider.configured") : t("pipeline.provider.not_configured")}
                </span>
              </div>
              {llmHealth.configured && llmHealth.model && (
                <p className="text-xs text-muted-foreground">
                  {t("pipeline.provider.model", { model: llmHealth.model })}
                </p>
              )}
              {!llmHealth.configured && (
                <Link
                  to="/settings"
                  className="inline-flex items-center gap-1.5 text-xs font-medium text-primary hover:underline"
                >
                  {t("pipeline.provider.setup")}
                  <ArrowRight className="h-3 w-3" />
                </Link>
              )}
            </div>
          ) : (
            <div className="flex items-center gap-2">
              <div className="h-2 w-2 rounded-full bg-muted animate-pulse" />
              <span className="text-sm text-muted-foreground">{t("pipeline.loading")}</span>
            </div>
          )}
        </div>

        {/* Quick actions */}
        <div className="rounded-xl border border-border bg-card p-4 shadow-sm">
          <div className="flex items-center gap-2 mb-3">
            <Zap className="h-4 w-4 text-muted-foreground" />
            <h3 className="text-sm font-medium text-card-foreground">{t("pipeline.quick_actions.title")}</h3>
          </div>
          <div className="flex flex-wrap gap-2">
            <Link
              to="/evidence?mode=text"
              className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-medium text-emerald-700 transition-colors hover:bg-emerald-100 dark:border-emerald-800 dark:bg-emerald-950/30 dark:text-emerald-400 dark:hover:bg-emerald-900/30"
            >
              <FileText className="h-3.5 w-3.5" />
              {t("pipeline.quick_actions.text_note")}
            </Link>
            <Link
              to="/evidence?mode=file"
              className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-muted/40 px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:bg-primary/10 hover:text-primary"
            >
              <FileSearch className="h-3.5 w-3.5" />
              {t("pipeline.quick_actions.import_file")}
            </Link>
            <Link
              to="/extract"
              className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-muted/40 px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:bg-primary/10 hover:text-primary"
            >
              <BrainCircuit className="h-3.5 w-3.5" />
              {t("pipeline.quick_actions.extract")}
            </Link>
            <Link
              to="/query"
              className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-muted/40 px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:bg-primary/10 hover:text-primary"
            >
              <Search className="h-3.5 w-3.5" />
              {t("pipeline.quick_actions.search")}
            </Link>
          </div>
        </div>
      </div>

      {/* Activity summary */}
      {dashboard?.activity && !allEmpty && (
        <div className="rounded-xl border border-border bg-card p-4 shadow-sm">
          <div className="flex items-center gap-2 mb-3">
            <Clock className="h-4 w-4 text-muted-foreground" />
            <h3 className="text-sm font-medium text-card-foreground">{t("pipeline.activity.title")}</h3>
          </div>
          <div className="grid grid-cols-2 gap-3 text-xs">
            <div className="flex items-center justify-between">
              <span className="text-muted-foreground">{t("pipeline.activity.last_extraction")}</span>
              <span className="text-foreground">
                {dashboard.activity.last_extraction
                  ? formatRelativeTime(dashboard.activity.last_extraction, locale)
                  : "--"}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-muted-foreground">{t("pipeline.activity.last_evidence")}</span>
              <span className="text-foreground">
                {dashboard.activity.last_evidence
                  ? formatRelativeTime(dashboard.activity.last_evidence, locale)
                  : "--"}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-muted-foreground">{t("pipeline.activity.last_dream")}</span>
              <span className="text-foreground">
                {dashboard.activity.last_dream
                  ? formatRelativeTime(dashboard.activity.last_dream, locale)
                  : "--"}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-muted-foreground">{t("pipeline.activity.errors_24h")}</span>
              <span
                className={`font-medium ${
                  dashboard.activity.recent_errors_24h > 0
                    ? "text-red-500"
                    : "text-emerald-500"
                }`}
              >
                {dashboard.activity.recent_errors_24h}
              </span>
            </div>
          </div>
        </div>
      )}

    </div>
  );
}
