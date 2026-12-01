import { useState, useEffect, useRef, useMemo } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useT } from "@/lib/i18n";
import EmptyState from "@/components/EmptyState";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Label } from "@/components/ui/label";
import { RefreshCw, Pause, Play, Download, Search, ScrollText, Terminal, Trash2, FolderOpen, FileText } from "lucide-react";
import { toast } from "sonner";
import { formatFileSize, downloadFile } from "@/lib/utils";
import Spinner from "@/components/Spinner";

/**
 * Detect log level from a loguru-style log line.
 * Pattern: ... | LEVEL | ...
 */
function detectLogLevel(line: string): string | null {
  const match = line.match(/\|\s*(DEBUG|INFO|WARNING|ERROR|CRITICAL|SUCCESS)\s*\|/i);
  if (!match) return null;
  const level = match[1].toUpperCase();
  if (level === "CRITICAL") return "ERROR";
  if (level === "SUCCESS") return "INFO";
  return level;
}

function logLevelClasses(level: string | null): string {
  switch (level) {
    case "ERROR":
      return "bg-destructive/10 border-l-2 border-destructive text-destructive font-medium";
    case "WARNING":
      return "bg-amber-500/10 border-l-2 border-amber-500 text-amber-700 dark:text-amber-400";
    case "DEBUG":
      return "text-muted-foreground/50";
    default:
      return "";
  }
}

const LIMIT_OPTIONS = [50, 100, 500, 1000] as const;
const LEVEL_OPTIONS = ["ALL", "DEBUG", "INFO", "WARNING", "ERROR"] as const;
const POLL_INTERVAL_OPTIONS = [1000, 2000, 5000] as const;
const POLL_INTERVAL_LABELS: Record<number, string> = {
  1000: "1s",
  2000: "2s",
  5000: "5s",
};

export default function Logs() {
  const t = useT();
  const queryClient = useQueryClient();
  const [limit, setLimit] = useState<number>(100);
  const [level, setLevel] = useState<string>("ALL");
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [tailMode, setTailMode] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [autoScroll, setAutoScroll] = useState(true);
  const [pollInterval, setPollInterval] = useState<number>(2000);
  const scrollRef = useRef<HTMLDivElement>(null);
  const prevLineCountRef = useRef(0);

  // --- Log file management ---
  const { data: logFilesResult, refetch: refetchFiles } = useQuery({
    queryKey: ["logFiles"],
    queryFn: () => api.listLogFiles(),
  });

  const clearLogMutation = useMutation({
    mutationFn: () => api.clearLog(),
    onSuccess: (data) => {
      toast.success(data.message);
      queryClient.invalidateQueries({ queryKey: ["logs"] });
      queryClient.invalidateQueries({ queryKey: ["logFiles"] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const deleteLogFileMutation = useMutation({
    mutationFn: (filename: string) => api.deleteLogFile(filename),
    onSuccess: (data) => {
      toast.success(data.message);
      refetchFiles();
      queryClient.invalidateQueries({ queryKey: ["logs"] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const handleOpenLogFolder = () => {
    const logDir = logFilesResult?.log_dir;
    if (!logDir) return;
    // Convert absolute path to relative path within data dir
    const dataDirPrefix = logDir.split(".openeternal")[0] + ".openeternal/";
    const relative = logDir.replace(dataDirPrefix, "").replace(/\\/g, "/");
    api.openFile(relative).catch((err: Error) => toast.error(err.message));
  };

  const { data: logsResult, isLoading, error, refetch } = useQuery({
    queryKey: ["logs", limit, level],
    queryFn: async () => {
      const params: { limit: number; level?: string } = { limit };
      if (level !== "ALL") params.level = level;
      return api.getLogs(params);
    },
    refetchInterval: tailMode ? pollInterval : autoRefresh ? pollInterval : false,
  });

  const lines = logsResult?.lines ?? [];
  const total = logsResult?.total ?? 0;
  const logPath = logsResult?.path ?? "";
  const errorMsg = error instanceof Error ? error.message : null;

  // Reset new line counter when level or limit changes
  useEffect(() => {
    prevLineCountRef.current = 0;
  }, [level, limit]);

  // Filter lines by search query
  const filteredLines = useMemo(() => {
    if (!searchQuery.trim()) return lines;
    const q = searchQuery.toLowerCase();
    return lines.filter((line) => line.toLowerCase().includes(q));
  }, [lines, searchQuery]);

  // Track new lines in tail mode
  const newLineCount = useMemo(() => {
    if (!tailMode) return 0;
    const count = filteredLines.length;
    return Math.max(0, count - prevLineCountRef.current);
  }, [filteredLines.length, tailMode]);

  // Update prevLineCountRef after render (not in useMemo)
  useEffect(() => {
    prevLineCountRef.current = filteredLines.length;
  }, [filteredLines.length]);

  // Auto-scroll to bottom when new lines arrive
  useEffect(() => {
    if (autoScroll && scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [filteredLines.length, autoScroll]);

  // Download filtered logs as .txt
  const handleDownload = () => {
    if (!filteredLines.length) {
      toast.info(t("logs.download_empty"));
      return;
    }
    const content = filteredLines.join("\n");
    downloadFile(content, `logs-${new Date().toISOString().slice(0, 10)}.txt`, "text/plain");
    toast.success(t("logs.download_success", { count: filteredLines.length }));
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div className="flex items-center gap-2">
        <RefreshCw className="h-5 w-5 shrink-0" />
        <h2 className="text-2xl font-bold tracking-tight">{t("logs.title")}</h2>
      </div>

      {/* Log file management */}
      <Card>
        <CardHeader>
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
            <div>
              <CardTitle className="text-base">{t("logs.files.title")}</CardTitle>
              <CardDescription>{t("logs.files.desc")}</CardDescription>
            </div>
            <div className="flex items-center gap-2 flex-wrap">
              <Button
                variant="outline"
                size="sm"
                onClick={handleOpenLogFolder}
                className="gap-1.5 min-h-[44px] sm:min-h-0"
              >
                <FolderOpen className="h-3.5 w-3.5" />
                {t("logs.files.open_folder")}
              </Button>
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  if (window.confirm(t("logs.files.clear_confirm"))) {
                    clearLogMutation.mutate();
                  }
                }}
                disabled={clearLogMutation.isPending}
                className="gap-1.5 min-h-[44px] sm:min-h-0"
              >
                <Trash2 className="h-3.5 w-3.5" />
                {t("logs.files.clear")}
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => refetchFiles()}
                className="min-h-[44px] sm:min-h-0"
              >
                <RefreshCw className="h-3.5 w-3.5" />
              </Button>
            </div>
          </div>
        </CardHeader>
        <CardContent>
          {logFilesResult?.files && logFilesResult.files.length > 0 ? (
            <div className="space-y-2">
              {logFilesResult.files.map((file) => (
                <div
                  key={file.name}
                  className="flex items-center justify-between rounded-lg border border-border bg-muted/50 px-3 py-2"
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <FileText className="h-4 w-4 shrink-0 text-muted-foreground" />
                    <span className="text-sm font-mono truncate">{file.name}</span>
                    <span className="text-xs text-muted-foreground whitespace-nowrap">
                      {formatFileSize(file.size_bytes)}
                    </span>
                    <span className="text-xs text-muted-foreground whitespace-nowrap">
                      {new Date(file.modified_at * 1000).toLocaleDateString()}
                    </span>
                  </div>
                  <div className="flex items-center gap-1 shrink-0">
                    <Button
                      variant="ghost"
                      size="sm"
                      className="h-[44px] w-[44px] p-0 text-destructive hover:text-destructive hover:bg-destructive/10 sm:h-7 sm:w-7"
                      onClick={() => {
                        if (window.confirm(t("logs.files.delete_confirm", { name: file.name }))) {
                          deleteLogFileMutation.mutate(file.name);
                        }
                      }}
                      disabled={deleteLogFileMutation.isPending}
                      title={t("logs.files.delete")}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-sm text-muted-foreground text-center py-4">{t("logs.files.empty")}</p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
            <div className="min-w-0">
              <CardTitle>{t("logs.viewer.title")}</CardTitle>
              <CardDescription className="min-w-0 break-all">
                {t("logs.viewer.desc")}
                {logPath && (
                  <span data-testid="logs-path" className="ml-1 text-xs break-all">
                    ({logPath})
                  </span>
                )}
              </CardDescription>
            </div>
            <div className="flex items-center gap-2 flex-wrap">
              <Button
                variant={tailMode ? "default" : "outline"}
                size="sm"
                onClick={() => {
                  const next = !tailMode;
                  setTailMode(next);
                  if (next) {
                    setAutoRefresh(false);
                    prevLineCountRef.current = filteredLines.length;
                  }
                }}
                className="gap-1 min-h-[44px] sm:min-h-0"
              >
                <Terminal className="h-3 w-3" />
                {tailMode ? t("logs.tail.on") : t("logs.tail")}
              </Button>
              <Button
                variant={autoRefresh ? "default" : "outline"}
                size="sm"
                onClick={() => setAutoRefresh(!autoRefresh)}
                disabled={tailMode}
                className="min-h-[44px] sm:min-h-0"
              >
                {autoRefresh ? (
                  <>
                    <Pause className="mr-1 h-3 w-3" />
                    {t("logs.auto_refresh.on")}
                  </>
                ) : (
                  <>
                    <Play className="mr-1 h-3 w-3" />
                    {t("logs.auto_refresh.off")}
                  </>
                )}
              </Button>
              <Button variant="outline" size="sm" onClick={() => refetch()} disabled={isLoading} className="min-h-[44px] sm:min-h-0">
                <RefreshCw className={`mr-1 h-3 w-3 ${isLoading ? "animate-spin" : ""}`} />
                {t("logs.refresh")}
              </Button>
              <Button
                variant={autoScroll ? "default" : "outline"}
                size="sm"
                onClick={() => setAutoScroll(!autoScroll)}
                className="min-h-[44px] sm:min-h-0"
              >
                {autoScroll ? t("logs.auto_scroll.on") : t("logs.auto_scroll.off")}
              </Button>
              <Button variant="outline" size="sm" onClick={handleDownload} disabled={!filteredLines.length} className="min-h-[44px] sm:min-h-0">
                <Download className="mr-1 h-3 w-3" />
                {t("logs.download")}
              </Button>
            </div>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          {/* Filter controls */}
          <div className="flex flex-col sm:flex-row sm:flex-wrap sm:items-end gap-4">
            <div className="space-y-1 flex-1 min-w-0 sm:min-w-[200px]">
              <Label htmlFor="logs-search">{t("logs.search")}</Label>
              <div className="relative">
                <Search className="absolute left-2 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground" />
                <Input
                  id="logs-search"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder={t("logs.search_placeholder")}
                  className="pl-7 h-9 min-h-[44px] sm:min-h-0"
                />
              </div>
            </div>

            <div className="space-y-1">
              <Label htmlFor="logs-level">{t("logs.filter.level")}</Label>
              <Select value={level} onValueChange={(v) => { if (v) setLevel(v); }}>
                <SelectTrigger id="logs-level" className="w-full sm:w-[120px] min-h-[44px]">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {LEVEL_OPTIONS.map((lv) => (
                    <SelectItem key={lv} value={lv}>{lv}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1">
              <Label htmlFor="logs-limit">{t("logs.filter.limit")}</Label>
              <Select value={String(limit)} onValueChange={(v) => { if (v) setLimit(Number(v)); }}>
                <SelectTrigger id="logs-limit" className="w-full sm:w-[100px] min-h-[44px]">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {LIMIT_OPTIONS.map((n) => (
                    <SelectItem key={n} value={String(n)}>{n}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1">
              <Label htmlFor="logs-poll-interval">{t("logs.poll_interval")}</Label>
              <Select value={String(pollInterval)} onValueChange={(v) => { if (v) setPollInterval(Number(v)); }}>
                <SelectTrigger id="logs-poll-interval" className="w-full sm:w-[80px] min-h-[44px]">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {POLL_INTERVAL_OPTIONS.map((ms) => (
                    <SelectItem key={ms} value={String(ms)}>{POLL_INTERVAL_LABELS[ms]}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="ml-auto text-sm text-muted-foreground">
              {searchQuery
                ? t("logs.filtered_of_total", { filtered: filteredLines.length, total })
                : t("logs.total", { total })}
            </div>
          </div>

          {/* Log content */}
          {errorMsg && (
            <div className="rounded-lg border border-destructive/50 bg-destructive/10 p-3 text-sm text-destructive">
              {errorMsg}
            </div>
          )}

          <div
            ref={scrollRef}
            role="log"
            aria-label={t("logs.viewer.title")}
            className="h-[500px] overflow-auto rounded-lg border border-border bg-muted p-4 font-mono text-xs leading-relaxed scrollbar-thin-styled"
          >
            {isLoading && lines.length === 0 ? (
              <div className="flex items-center justify-center gap-2 py-8 text-muted-foreground">
                <Spinner size="sm" />
                {t("logs.loading")}
              </div>
            ) : lines.length === 0 ? (
              <EmptyState
                icon={ScrollText}
                title={t("logs.empty")}
                description={t("logs.empty_desc")}
              />
            ) : filteredLines.length === 0 ? (
              <EmptyState
                icon={Search}
                title={t("logs.no_matching")}
                description={t("logs.no_matching_desc", { query: searchQuery })}
              />
            ) : (
              filteredLines.map((line, i) => {
                const level = detectLogLevel(line);
                const cls = logLevelClasses(level);
                const isNew = tailMode && newLineCount > 0 && i >= filteredLines.length - newLineCount;
                return (
                  <div
                    key={`${line}-${i}`}
                    className={`flex whitespace-pre-wrap break-all px-1 py-0.5 ${cls} ${isNew ? "animate-fade-in bg-primary/5" : ""}`}
                  >
                    <span className="inline-block w-10 shrink-0 text-right pr-2 text-muted-foreground/40 select-none border-r border-border/50 mr-2">
                      {i + 1}
                    </span>
                    <span className="flex-1">{line}</span>
                  </div>
                );
              })
            )}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
