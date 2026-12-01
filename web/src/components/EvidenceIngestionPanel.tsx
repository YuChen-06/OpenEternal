import { useState, useCallback } from "react";
import { useDropzone } from "react-dropzone";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useT } from "@/lib/i18n";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { toast } from "sonner";
import { Upload, Terminal, FileText, CheckCircle2, XCircle, Loader2, RotateCcw, Trash2, Type } from "lucide-react";

type FileStatus = "pending" | "uploading" | "uploaded" | "ingesting" | "done" | "error";

interface FileEntry {
  id: string;
  file: File;
  status: FileStatus;
  path?: string;
  error?: string;
}

let nextId = 0;
function makeId(): string {
  return `file-${++nextId}`;
}

export function EvidenceIngestionPanel({ initialMode }: { initialMode?: "file" | "text" } = {}) {
  const t = useT();
  const queryClient = useQueryClient();
  const [files, setFiles] = useState<FileEntry[]>([]);
  const [isProcessing, setIsProcessing] = useState(false);
  const [mode, setMode] = useState<"file" | "text">(initialMode ?? "file");
  const [textInput, setTextInput] = useState("");
  const [isSubmittingText, setIsSubmittingText] = useState(false);

  /** Process all pending files sequentially: upload one by one, then batch ingest. */
  const processFiles = useCallback(async (ids: string[]) => {
    setIsProcessing(true);
    const uploadedPaths: string[] = [];

    // Phase 1: Upload files sequentially
    for (const id of ids) {
      // Read current state to get the entry
      let entry: FileEntry | undefined;
      setFiles((prev) => {
        entry = prev.find((f) => f.id === id);
        return prev;
      });
      if (!entry || entry.status !== "pending") continue;

      setFiles((prev) => prev.map((f) => f.id === id ? { ...f, status: "uploading" as FileStatus, error: undefined } : f));
      try {
        const result = await api.uploadFile(entry.file);
        const path = result.url ?? result.stored_name ?? "";
        setFiles((prev) => prev.map((f) => f.id === id ? { ...f, status: "uploaded" as FileStatus, path } : f));
        uploadedPaths.push(path);
      } catch (err) {
        setFiles((prev) => prev.map((f) => f.id === id ? { ...f, status: "error" as FileStatus, error: String(err) } : f));
      }
    }

    // Phase 2: Batch ingest all uploaded files
    if (uploadedPaths.length > 0) {
      // Mark all uploaded files as ingesting
      const pathSet = new Set(uploadedPaths);
      setFiles((prev) => prev.map((f) =>
        f.path && pathSet.has(f.path) ? { ...f, status: "ingesting" as FileStatus } : f,
      ));

      try {
        const response = await api.batchIngestFiles(uploadedPaths);
        // Update each file based on batch response results
        for (const result of response.results) {
          setFiles((prev) => prev.map((f) => {
            if (f.path === result.file_path) {
              return {
                ...f,
                status: result.success ? "done" as FileStatus : "error" as FileStatus,
                error: result.error,
              };
            }
            return f;
          }));
        }
        queryClient.invalidateQueries({ queryKey: ["evidence"] });

        if (response.failure_count > 0) {
          toast.error(t("ingest.toast.batch_partial", { done: response.success_count, failed: response.failure_count }));
        } else {
          toast.success(t("ingest.toast.batch_success", { count: response.success_count }));
        }
      } catch (err) {
        // Mark all ingesting files as error
        setFiles((prev) => prev.map((f) =>
          f.status === "ingesting" ? { ...f, status: "error" as FileStatus, error: String(err) } : f,
        ));
        toast.error(t("ingest.toast.batch_failed", { msg: String(err) }));
      }
    }

    setIsProcessing(false);
  }, [queryClient, t]);

  const onDrop = useCallback((acceptedFiles: File[]) => {
    if (acceptedFiles.length === 0) return;

    if (acceptedFiles.length > 20) {
      toast.error(t("ingest.toast.batch_too_many"));
      return;
    }

    const newIds: string[] = [];
    setFiles((prev) => {
      const newEntries = acceptedFiles.map((file) => {
        const id = makeId();
        newIds.push(id);
        return { id, file, status: "pending" as FileStatus };
      });
      return [...prev, ...newEntries];
    });

    // Kick off sequential processing
    processFiles(newIds);
  }, [processFiles, t]);

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: {
      "text/plain": [".txt"],
      "text/markdown": [".md"],
      "image/*": [".jpg", ".jpeg", ".png", ".gif", ".webp"],
      "application/pdf": [".pdf"],
    },
    multiple: true,
  });

  const retryFailed = useCallback(() => {
    const retryIds: string[] = [];
    setFiles((prev) => prev.map((f) => {
      if (f.status === "error") {
        retryIds.push(f.id);
        return { ...f, status: "pending" as FileStatus, error: undefined };
      }
      return f;
    }));
    if (retryIds.length > 0) {
      processFiles(retryIds);
    }
  }, [processFiles]);

  const clearCompleted = useCallback(() => {
    setFiles((prev) => prev.filter((f) => f.status !== "done"));
  }, []);

  const handleTextSubmit = useCallback(async () => {
    if (!textInput.trim()) return;
    setIsSubmittingText(true);
    try {
      await api.addEvidenceText(textInput);
      toast.success(t("ingest.text_success"));
      setTextInput("");
      queryClient.invalidateQueries({ queryKey: ["evidence"] });
    } catch (err) {
      toast.error(t("ingest.text_error", { msg: String(err) }));
    } finally {
      setIsSubmittingText(false);
    }
  }, [textInput, queryClient, t]);

  const doneCount = files.filter((f) => f.status === "done").length;
  const errorCount = files.filter((f) => f.status === "error").length;
  const pendingCount = files.filter((f) => ["pending", "uploading", "uploaded", "ingesting"].includes(f.status)).length;
  const progressPct = files.length > 0 ? Math.round((doneCount / files.length) * 100) : 0;

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center justify-between">
          <CardTitle className="flex items-center gap-2">
            <Upload className="h-5 w-5" />
            {t("ingest.title")}
          </CardTitle>
          {files.length > 0 && (
            <div className="flex gap-2">
              {doneCount > 0 && <Badge variant="default" className="bg-green-600">{doneCount} {t("ingest.status.done")}</Badge>}
              {pendingCount > 0 && <Badge variant="secondary">{pendingCount} {t("ingest.status.pending")}</Badge>}
              {errorCount > 0 && <Badge variant="destructive">{errorCount} {t("ingest.status.error")}</Badge>}
            </div>
          )}
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        {/* Mode Toggle */}
        <div className="flex items-center gap-2">
          <Button
            variant={mode === "file" ? "default" : "outline"}
            size="sm"
            onClick={() => setMode("file")}
            className="gap-1.5"
          >
            <Upload className="h-4 w-4" />
            {t("ingest.file_tab")}
          </Button>
          <Button
            variant={mode === "text" ? "default" : "outline"}
            size="sm"
            onClick={() => setMode("text")}
            className="gap-1.5"
          >
            <Type className="h-4 w-4" />
            {t("ingest.text_tab")}
          </Button>
        </div>

        {/* Text Input Mode */}
        {mode === "text" && (
          <div className="space-y-2">
            <Label>{t("ingest.text_label")}</Label>
            <textarea
              value={textInput}
              onChange={(e) => setTextInput(e.target.value)}
              placeholder={t("ingest.text_placeholder")}
              className="w-full min-h-[120px] rounded-md border border-input bg-background px-3 py-2 text-sm ring-offset-background placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
              maxLength={100_000}
            />
            <div className="flex items-center justify-between">
              <p className="text-xs text-muted-foreground">
                {textInput.length.toLocaleString()} / 100,000
              </p>
              <Button
                size="sm"
                onClick={handleTextSubmit}
                disabled={!textInput.trim() || isSubmittingText}
              >
                {isSubmittingText ? (
                  <Loader2 className="mr-1 h-4 w-4 animate-spin" />
                ) : (
                  <FileText className="mr-1 h-4 w-4" />
                )}
                {t("ingest.text_submit")}
              </Button>
            </div>
          </div>
        )}

        {/* File Upload Mode */}
        {mode === "file" && (
          <div className="space-y-4">
            <div className="space-y-2">
              <Label>{t("ingest.upload_label")}</Label>
              <div
                {...getRootProps()}
                className={`border-2 border-dashed rounded-lg p-8 text-center cursor-pointer transition-colors ${
                  isDragActive ? "border-primary bg-primary/5" : "border-muted-foreground/25 hover:border-muted-foreground/50"
                }`}
              >
                <input {...getInputProps()} />
                <Upload className={`mx-auto h-8 w-8 mb-2 ${isDragActive ? "text-primary" : "text-muted-foreground"}`} />
                {isDragActive ? (
                  <p className="text-sm font-medium text-primary">{t("ingest.dropzone_active")}</p>
                ) : (
                  <p className="text-sm text-muted-foreground">{t("ingest.dropzone_idle")}</p>
                )}
              </div>
              <p className="text-xs text-muted-foreground">
                {t("ingest.upload_hint_multi")}
              </p>
            </div>

            {/* Progress Bar */}
            {files.length > 0 && (
              <div className="space-y-1">
                <div className="flex items-center justify-between text-xs text-muted-foreground">
                  <span>{t("ingest.progress", { done: doneCount, total: files.length })}</span>
                  <span>{progressPct}%</span>
                </div>
                <div className="h-2 w-full rounded-full bg-muted overflow-hidden">
                  <div
                    className="h-full rounded-full bg-green-600 transition-all duration-300"
                    style={{ width: `${progressPct}%` }}
                  />
                </div>
              </div>
            )}

            {/* Action Buttons */}
            {files.length > 0 && (
              <div className="flex gap-2">
                {errorCount > 0 && !isProcessing && (
                  <Button variant="outline" size="sm" onClick={retryFailed}>
                    <RotateCcw className="mr-1 h-4 w-4" />
                    {t("ingest.retry_failed")}
                  </Button>
                )}
                {doneCount > 0 && (
                  <Button variant="outline" size="sm" onClick={clearCompleted}>
                    <Trash2 className="mr-1 h-4 w-4" />
                    {t("ingest.clear_completed")}
                  </Button>
                )}
              </div>
            )}

            {/* File Status List */}
            {files.length > 0 && (
              <div className="space-y-2">
                {files.map((entry) => (
                  <div key={entry.id} className="flex items-center gap-2 rounded border p-2 text-sm">
                    {entry.status === "done" && <CheckCircle2 className="h-4 w-4 shrink-0 text-green-600" />}
                    {entry.status === "error" && <XCircle className="h-4 w-4 shrink-0 text-red-600" />}
                    {["pending", "uploading", "uploaded", "ingesting"].includes(entry.status) && (
                      <Loader2 className="h-4 w-4 shrink-0 animate-spin text-blue-600" />
                    )}
                    <span className="truncate flex-1">{entry.file.name}</span>
                    <Badge variant="outline" className="shrink-0 text-xs">
                      {t(`ingest.status.${entry.status}`)}
                    </Badge>
                    {entry.error && (
                      <span className="text-xs text-red-600 truncate max-w-[200px]">{entry.error}</span>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* CLI Import Instructions */}
        <div className="rounded-lg border bg-muted/50 p-3">
          <div className="flex items-center gap-2 mb-2">
            <Terminal className="h-4 w-4" />
            <span className="text-sm font-medium">{t("ingest.cli_title")}</span>
          </div>
          <div className="space-y-2 text-sm">
            <p className="text-muted-foreground">{t("ingest.cli_desc")}</p>
            <div className="rounded bg-background p-2 font-mono text-xs">
              <p>{t("ingest.cli_single")}</p>
              <p>openeternal ingest /path/to/file.txt</p>
              <p className="mt-1">{t("ingest.cli_directory")}</p>
              <p>openeternal ingest /path/to/dir/</p>
              <p className="mt-1">{t("ingest.cli_wechat")}</p>
              <p>openeternal ingest --source wechat /path/to/wechat/export</p>
            </div>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
