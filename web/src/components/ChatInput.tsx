import { useState, useRef, useEffect, useCallback, useMemo } from "react";
import { useDropzone } from "react-dropzone";
import { Button } from "./ui/button";
import { Paperclip, X } from "lucide-react";
import { useT } from "@/lib/i18n";
import { formatFileSize } from "@/lib/utils";
import { toast } from "sonner";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface SendPayload {
  content: string;
  files: File[];
}

interface Props {
  onSend: (payload: SendPayload) => void;
  disabled?: boolean;
  isStreaming?: boolean;
}

// ---------------------------------------------------------------------------
// Auto-grow constants
// ---------------------------------------------------------------------------
const MIN_ROWS = 1;
const MAX_ROWS = 6;
// Approximate line-height in px for text-sm with py-2.5 (tailwind text-sm = 14px, line-height ~1.25rem = 20px, + padding)
const LINE_HEIGHT_PX = 22;

const ACCEPT: Record<string, string[]> = {
  "image/*": [".jpg", ".jpeg", ".png", ".gif", ".webp"],
  "application/pdf": [".pdf"],
  "text/plain": [".txt"],
  "text/markdown": [".md"],
};

const ACCEPTED_EXTENSIONS = new Set([".jpg", ".jpeg", ".png", ".gif", ".webp", ".pdf", ".txt", ".md"]);
const MAX_FILE_SIZE = 10 * 1024 * 1024; // 10 MB

function fileExtension(name: string): string {
  const idx = name.lastIndexOf(".");
  return idx >= 0 ? name.slice(idx).toLowerCase() : "";
}

function isImageFile(file: File): boolean {
  return file.type.startsWith("image/");
}

const MAX_CHARS = 10000;

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

export default function ChatInput({ onSend, disabled, isStreaming }: Props) {
  const t = useT();
  const [value, setValue] = useState("");
  const [pendingFiles, setPendingFiles] = useState<File[]>([]);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
      const maxPx = MAX_ROWS * LINE_HEIGHT_PX;
      textareaRef.current.style.height = `${Math.min(textareaRef.current.scrollHeight, maxPx)}px`;
    }
  }, [value]);

  // ---- stable object URLs for image previews (avoids createObjectURL leak) ----

  const fileUrls = useMemo(
    () => pendingFiles.map((f) => (isImageFile(f) ? URL.createObjectURL(f) : null)),
    [pendingFiles],
  );

  useEffect(() => {
    return () => {
      for (const url of fileUrls) {
        if (url) URL.revokeObjectURL(url);
      }
    };
  }, [fileUrls]);

  // ---- file management ----

  const addFiles = useCallback((incoming: File[]) => {
    const valid: File[] = [];
    for (const file of incoming) {
      const ext = fileExtension(file.name);
      if (!ACCEPTED_EXTENSIONS.has(ext)) {
        toast.warning(t("chatinput.file_rejected_type", { name: file.name }));
        continue;
      }
      if (file.size > MAX_FILE_SIZE) {
        toast.warning(t("chatinput.file_rejected_size", { name: file.name }));
        continue;
      }
      valid.push(file);
    }
    if (valid.length > 0) {
      setPendingFiles((prev) => [...prev, ...valid]);
    }
  }, [t]);

  const removeFile = useCallback((index: number) => {
    setPendingFiles((prev) => prev.filter((_, i) => i !== index));
  }, []);

  // ---- react-dropzone (used for the hidden input + paperclip trigger) ----

  const { getRootProps, getInputProps, open: openFilePicker } = useDropzone({
    onDrop: addFiles,
    accept: ACCEPT,
    maxSize: MAX_FILE_SIZE,
    multiple: true,
    noClick: true, // we handle clicks via the paperclip button
    noKeyboard: true,
  });

  // ---- clipboard paste for images ----

  const handlePaste = useCallback(
    (e: React.ClipboardEvent) => {
      const items = Array.from(e.clipboardData.items);
      const imageFiles: File[] = [];
      for (const item of items) {
        if (item.type.startsWith("image/")) {
          const file = item.getAsFile();
          if (file) {
            imageFiles.push(file);
          }
        }
      }
      if (imageFiles.length > 0) {
        e.preventDefault();
        addFiles(imageFiles);
      }
    },
    [addFiles],
  );

  // ---- send ----

  const handleSend = useCallback(() => {
    const trimmed = value.trim();
    if ((!trimmed && pendingFiles.length === 0) || disabled || value.length > MAX_CHARS) return;
    onSend({ content: trimmed, files: pendingFiles });
    setValue("");
    setPendingFiles([]);
  }, [value, disabled, onSend, pendingFiles]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  return (
    <div className="border-t border-border bg-card/80 px-4 py-3 backdrop-blur-sm">
      {/* File chips */}
      {pendingFiles.length > 0 && (
        <div className="mb-3 flex flex-wrap gap-1.5">
          {pendingFiles.map((file, idx) => (
            <div
              key={`${file.name}-${idx}`}
              className="flex items-center gap-1.5 rounded-full border border-border bg-muted/50 px-2.5 py-1 text-xs transition-colors hover:bg-muted"
            >
              {isImageFile(file) ? (
                <img
                  src={fileUrls[idx] ?? ""}
                  alt={file.name}
                  className="size-5 rounded-full object-cover ring-1 ring-border"
                />
              ) : (
                <Paperclip className="size-3 text-muted-foreground" />
              )}
              <span className="max-w-[100px] truncate font-medium">{file.name}</span>
              <span className="text-[10px] text-muted-foreground/70">{formatFileSize(file.size)}</span>
              <button
                type="button"
                onClick={() => removeFile(idx)}
                className="ml-0.5 rounded-full p-1.5 text-muted-foreground transition-colors hover:bg-destructive/10 hover:text-destructive min-h-[32px] min-w-[32px]"
                aria-label={t("chatinput.remove_file", { name: file.name })}
              >
                <X className="size-3" />
              </button>
            </div>
          ))}
        </div>
      )}

      {/* Input row */}
      <div className="flex min-w-0 items-end gap-2.5">
        {/* Hidden dropzone wrapper for drag-over visual feedback */}
        <div {...getRootProps()} className="hidden">
          <input {...getInputProps()} />
        </div>

        {/* Paperclip button */}
        <button
          type="button"
          onClick={openFilePicker}
          disabled={disabled}
          className="mb-0.5 rounded-lg p-2.5 text-muted-foreground transition-all hover:bg-muted hover:text-foreground disabled:opacity-50 min-h-[44px] min-w-[44px]"
          aria-label={t("aria.attach_file")}
          title={t("chatinput.tip.attach")}
        >
          <Paperclip className="size-4" />
        </button>

        <div className="min-w-0 flex-1 flex flex-col gap-1">
          <textarea
            ref={textareaRef}
            value={value}
            onChange={(e) => setValue(e.target.value)}
            onKeyDown={handleKeyDown}
            onPaste={handlePaste}
            placeholder={disabled ? t("chatinput.placeholder.disabled") : t("chatinput.placeholder")}
            aria-label={t("chatinput.label")}
            disabled={disabled}
            rows={MIN_ROWS}
            className={`resize-none rounded-2xl border bg-background px-4 py-2.5 text-sm shadow-sm placeholder:text-muted-foreground transition-shadow focus:border-ring focus:outline-none focus:ring-2 focus:ring-ring/30 focus:shadow-md disabled:opacity-50 ${
              isStreaming
                ? "border-amber-300 dark:border-amber-600"
                : "border-input"
            }`}
          />
          {/* Character count + keyboard hints */}
          <div className="flex items-center justify-between px-1">
            <span className="text-[10px] text-muted-foreground/60">
              {value.length > 0 && (
                <span className={value.length > MAX_CHARS ? "text-destructive font-medium" : ""}>
                  {value.length.toLocaleString()} / {MAX_CHARS.toLocaleString()}
                </span>
              )}
            </span>
            <span className="hidden sm:inline text-[10px] text-muted-foreground/50">
              <kbd className="rounded border border-border/60 bg-muted/40 px-1 py-px font-mono text-[9px]">Enter</kbd>
              {" "}{t("chatinput.hint.send")}{" · "}
              <kbd className="rounded border border-border/60 bg-muted/40 px-1 py-px font-mono text-[9px]">Shift</kbd>+<kbd className="rounded border border-border/60 bg-muted/40 px-1 py-px font-mono text-[9px]">Enter</kbd>
              {" "}{t("chatinput.hint.newline")}
            </span>
          </div>
        </div>

        <Button
          onClick={handleSend}
          disabled={disabled || (!value.trim() && pendingFiles.length === 0) || value.length > MAX_CHARS}
          className="mb-0.5 rounded-2xl px-5 py-2.5 shadow-sm transition-all hover:shadow-md min-h-[44px]"
        >
          {t("chatinput.send")}
        </Button>
      </div>
    </div>
  );
}
