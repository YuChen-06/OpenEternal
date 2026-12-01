import React, { Suspense } from "react";
import { Routes, Route, Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useT, useLocale } from "./lib/i18n";
import { formatRelativeTime } from "./lib/date";
import Layout from "./components/Layout";
import { LocaleProvider } from "./components/LocaleProvider";
import ErrorBoundary from "./components/ErrorBoundary";
import Spinner from "./components/Spinner";
import { buttonVariants } from "./components/ui/button";
import { api } from "./lib/api";
import { Users, MessageSquare, GitBranch, Settings as SettingsIcon, Search, FileText, ScrollText, Cpu, BrainCircuit, FileSearch, Activity, TrendingUp, Clock, Zap, AlertTriangle, CheckCircle2 } from "lucide-react";

const PersonCard = React.lazy(() => import("./pages/PersonCard"));
const PersonList = React.lazy(() => import("./pages/PersonList"));
const EvidenceSearch = React.lazy(() => import("./pages/EvidenceSearch"));
const Claims = React.lazy(() => import("./pages/Claims"));
const Chat = React.lazy(() => import("./pages/Chat"));
const Settings = React.lazy(() => import("./pages/Settings"));
const Graph = React.lazy(() => import("./pages/Graph"));
const Logs = React.lazy(() => import("./pages/Logs"));
const Extract = React.lazy(() => import("./pages/Extract"));
const PipelineHome = React.lazy(() => import("./pages/PipelineHome"));
const QueryPage = React.lazy(() => import("./pages/QueryPage"));

function NotFound() {
  const t = useT();
  return (
    <div className="space-y-4">
      <h2 className="text-2xl font-bold tracking-tight">404</h2>
      <p className="text-sm text-muted-foreground">{t("notfound.message")}</p>
      <Link to="/" className={buttonVariants()}>
        {t("notfound.back")}
      </Link>
    </div>
  );
}

function Home() {
  const t = useT();
  const { locale } = useLocale();
  const cards = [
    { to: "/person/self", icon: Users, titleKey: "home.person.title" as const, descKey: "home.person.desc" as const },
    { to: "/chat", icon: MessageSquare, titleKey: "home.chat.title" as const, descKey: "home.chat.desc" as const },
    { to: "/claims", icon: FileText, titleKey: "home.claims.title" as const, descKey: "home.claims.desc" as const },
    { to: "/evidence", icon: Search, titleKey: "home.evidence.title" as const, descKey: "home.evidence.desc" as const },
    { to: "/graph", icon: GitBranch, titleKey: "home.graph.title" as const, descKey: "home.graph.desc" as const },
    { to: "/extract", icon: Cpu, titleKey: "home.extract.title" as const, descKey: "home.extract.desc" as const },
    { to: "/logs", icon: ScrollText, titleKey: "home.logs.title" as const, descKey: "home.logs.desc" as const },
    { to: "/settings", icon: SettingsIcon, titleKey: "home.settings.title" as const, descKey: "home.settings.desc" as const },
  ];

  const { data: dbStatus } = useQuery({
    queryKey: ["dbStatus"],
    queryFn: () => api.dbStatus(),
    staleTime: 30_000,
    refetchInterval: 60_000,
    retry: 1,
  });

  const { data: dashboard } = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => api.dbDashboard(),
    staleTime: 60_000,
    refetchInterval: 120_000,
    retry: 1,
  });

  const stats = dbStatus
    ? [
        { label: t("home.stats.claims"), value: dbStatus.claim_count, icon: BrainCircuit, color: "text-blue-500 dark:text-blue-400" },
        { label: t("home.stats.evidence"), value: dbStatus.evidence_count, icon: FileSearch, color: "text-emerald-500 dark:text-emerald-400" },
        { label: t("home.stats.persons"), value: dbStatus.person_count, icon: Users, color: "text-violet-500 dark:text-violet-400" },
        { label: t("home.stats.relations"), value: dbStatus.relation_count, icon: Activity, color: "text-amber-500 dark:text-amber-400" },
      ]
    : null;

  const quality = dashboard?.quality;
  const activity = dashboard?.activity;

  return (
    <div className="mx-auto max-w-3xl space-y-8">
      {/* Header with subtle gradient */}
      <div className="relative overflow-hidden rounded-2xl border border-border bg-card px-6 py-8 text-center shadow-sm">
        <div className="absolute inset-0 bg-gradient-to-br from-primary/5 via-transparent to-primary/10 dark:from-primary/10 dark:via-transparent dark:to-primary/5" />
        <div className="relative">
          <h2 className="text-3xl font-bold tracking-tight text-foreground">{t("home.title")}</h2>
          <p className="mt-2 text-sm text-muted-foreground">
            {t("home.desc")}
          </p>
        </div>
      </div>

      {/* Stats bar */}
      {stats && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {stats.map(({ label, value, icon: Icon, color }) => (
            <div
              key={label}
              className="flex items-center gap-3 rounded-xl border border-border bg-card px-4 py-3 shadow-sm"
            >
              <Icon className={`h-5 w-5 shrink-0 ${color}`} />
              <div>
                <p className="text-xl font-bold leading-none text-foreground">{value?.toLocaleString() ?? "—"}</p>
                <p className="mt-0.5 text-xs text-muted-foreground">{label}</p>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Dashboard: Quality + Activity */}
      {dashboard && (
        <div className="grid gap-3 grid-cols-1 sm:grid-cols-2">
          {/* Extraction Quality */}
          <div className="rounded-xl border border-border bg-card p-4 shadow-sm">
            <div className="flex items-center gap-2 mb-3">
              <TrendingUp className="h-4 w-4 text-blue-500 dark:text-blue-400" />
              <h3 className="text-sm font-medium text-card-foreground">{t("home.dashboard.quality")}</h3>
            </div>
            {quality && (
              <div className="space-y-2.5">
                <div className="flex items-center justify-between text-xs">
                  <span className="text-muted-foreground">{t("home.dashboard.avg_confidence")}</span>
                  <span className="font-medium text-foreground">{(quality.avg_confidence * 100).toFixed(1)}%</span>
                </div>
                <div className="flex gap-1.5">
                  {Object.entries(quality.claim_type_distribution).map(([type, count]) => (
                    <div key={type} className="flex-1 rounded-lg bg-muted/60 px-2 py-1.5 text-center">
                      <p className="text-xs font-bold text-foreground">{count}</p>
                      <p className="text-[10px] text-muted-foreground capitalize">{type}</p>
                    </div>
                  ))}
                </div>
                <div className="flex items-center gap-2 text-[11px]">
                  <span className="flex items-center gap-1 text-emerald-600 dark:text-emerald-400">
                    <CheckCircle2 className="h-3 w-3" /> {quality.confidence_distribution.high} {t("home.dashboard.high")}
                  </span>
                  <span className="flex items-center gap-1 text-amber-600 dark:text-amber-400">
                    <AlertTriangle className="h-3 w-3" /> {quality.confidence_distribution.medium} {t("home.dashboard.medium")}
                  </span>
                  <span className="flex items-center gap-1 text-red-500 dark:text-red-400">
                    <AlertTriangle className="h-3 w-3" /> {quality.confidence_distribution.low} {t("home.dashboard.low")}
                  </span>
                </div>
              </div>
            )}
          </div>

          {/* Recent Activity */}
          <div className="rounded-xl border border-border bg-card p-4 shadow-sm">
            <div className="flex items-center gap-2 mb-3">
              <Clock className="h-4 w-4 text-violet-500 dark:text-violet-400" />
              <h3 className="text-sm font-medium text-card-foreground">{t("home.dashboard.activity")}</h3>
            </div>
            {activity && (
              <div className="space-y-2">
                <div className="flex items-center justify-between text-xs">
                  <span className="text-muted-foreground">{t("home.dashboard.last_extraction")}</span>
                  <span className="text-foreground">
                    {activity.last_extraction ? formatRelativeTime(activity.last_extraction, locale) : "—"}
                  </span>
                </div>
                <div className="flex items-center justify-between text-xs">
                  <span className="text-muted-foreground">{t("home.dashboard.last_evidence")}</span>
                  <span className="text-foreground">
                    {activity.last_evidence ? formatRelativeTime(activity.last_evidence, locale) : "—"}
                  </span>
                </div>
                <div className="flex items-center justify-between text-xs">
                  <span className="text-muted-foreground">{t("home.dashboard.last_dream")}</span>
                  <span className="text-foreground">
                    {activity.last_dream ? formatRelativeTime(activity.last_dream, locale) : "—"}
                  </span>
                </div>
                <div className="flex items-center justify-between text-xs">
                  <span className="text-muted-foreground">{t("home.dashboard.errors_24h")}</span>
                  <span className={`font-medium ${activity.recent_errors_24h > 0 ? "text-red-500" : "text-emerald-500"}`}>
                    {activity.recent_errors_24h}
                  </span>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Quick Actions */}
      {dashboard && (
        <div className="rounded-xl border border-border bg-card p-4 shadow-sm">
          <div className="flex items-center gap-2 mb-3">
            <Zap className="h-4 w-4 text-amber-500 dark:text-amber-400" />
            <h3 className="text-sm font-medium text-card-foreground">{t("home.dashboard.quick_actions")}</h3>
          </div>
          <div className="flex flex-wrap gap-2">
            <Link
              to="/extract"
              className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-muted/40 px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:bg-primary/10 hover:text-primary"
            >
              <Cpu className="h-3.5 w-3.5" />
              {t("home.dashboard.run_extraction")}
            </Link>
            <Link
              to="/logs"
              className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-muted/40 px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:bg-primary/10 hover:text-primary"
            >
              <ScrollText className="h-3.5 w-3.5" />
              {t("home.dashboard.view_logs")}
            </Link>
            <Link
              to="/settings"
              className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-muted/40 px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:bg-primary/10 hover:text-primary"
            >
              <SettingsIcon className="h-3.5 w-3.5" />
              {t("home.dashboard.memory_maintain")}
            </Link>
          </div>
        </div>
      )}

      {/* Navigation cards */}
      <div className="grid gap-3 grid-cols-1 sm:grid-cols-2 lg:grid-cols-4">
        {cards.map(({ to, icon: Icon, titleKey, descKey }) => (
          <Link
            key={to}
            to={to}
            className="group flex flex-col items-start rounded-xl border border-border bg-card p-4 shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:border-primary/40 hover:shadow-md hover:shadow-primary/5 active:scale-[0.98]"
          >
            <div className="mb-2.5 rounded-lg bg-muted/60 p-2 transition-colors group-hover:bg-primary/10">
              <Icon className="h-4 w-4 text-muted-foreground transition-colors group-hover:text-primary" />
            </div>
            <h3 className="text-sm font-medium text-card-foreground transition-colors group-hover:text-primary">{t(titleKey)}</h3>
            <p className="mt-1 text-xs text-muted-foreground leading-relaxed">{t(descKey)}</p>
          </Link>
        ))}
      </div>
    </div>
  );
}

export default function App() {
  return (
    <LocaleProvider>
      <ErrorBoundary>
        <Suspense fallback={<div className="flex h-[50vh] items-center justify-center"><Spinner size="lg" /></div>}>
          <Routes>
          <Route element={<Layout />}>
            <Route path="/" element={<ErrorBoundary><PipelineHome /></ErrorBoundary>} />
            <Route path="/home" element={<ErrorBoundary><Home /></ErrorBoundary>} />
            <Route path="/persons" element={<ErrorBoundary><PersonList /></ErrorBoundary>} />
            <Route path="/person/:name" element={<ErrorBoundary><PersonCard /></ErrorBoundary>} />
            <Route path="/evidence" element={<ErrorBoundary><EvidenceSearch /></ErrorBoundary>} />
            <Route path="/claims" element={<ErrorBoundary><Claims /></ErrorBoundary>} />
            <Route path="/chat/:id?" element={<ErrorBoundary><Chat /></ErrorBoundary>} />
            <Route path="/settings" element={<ErrorBoundary><Settings /></ErrorBoundary>} />
            <Route path="/graph" element={<ErrorBoundary><Graph /></ErrorBoundary>} />
            <Route path="/logs" element={<ErrorBoundary><Logs /></ErrorBoundary>} />
            <Route path="/extract" element={<ErrorBoundary><Extract /></ErrorBoundary>} />
            <Route path="/query" element={<ErrorBoundary><QueryPage /></ErrorBoundary>} />
            <Route path="*" element={<NotFound />} />
          </Route>
          </Routes>
        </Suspense>
      </ErrorBoundary>
    </LocaleProvider>
  );
}
