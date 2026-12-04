import React, { useState, useCallback, useRef, useEffect, useMemo, type ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import hljs from "highlight.js";
import { toast } from "sonner";
import { copyText } from "../lib/clipboard";
import type { ChatMessage as ChatMessageType } from "../lib/types";
import { api } from "../lib/api";
import { useT, useLocale } from "../lib/i18n";
import { formatRelativeTime, formatDateTime } from "../lib/date";
import ToolCallDisplay from "./ToolCallDisplay";
import { User, Bot, Copy, Check, RefreshCw, X } from "lucide-react";

interface Props {
  message: ChatMessageType;
  conversationId?: string;
  toolCallResults?: Array<{ name: string; arguments: Record<string, unknown>; result: string }>;
  onRegenerate?: () => void;
  isFirstInGroup?: boolean;
}

// Matches markdown image syntax pointing to /api/files/
const MD_IMAGE_RE = /!\[.*?\]\((\/api\/files\/[^)]+)\)/g;

// ---------------------------------------------------------------------------
// Code block with copy button
// ---------------------------------------------------------------------------

interface CodeBlockProps {
  children: ReactNode;
  className?: string;
}

function useClipboardCopy(text: string) {
  const t = useT();
  const [copied, setCopied] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>();
  const attempt = useRef(0);

  useEffect(() => () => {
    attempt.current++;
    clearTimeout(timer.current);
  }, []);

  const handleCopy = useCallback(async () => {
    const active = ++attempt.current;
    const success = await copyText(text);
    if (attempt.current !== active) return;
    clearTimeout(timer.current);
    setCopied(success);
    if (success) {
      timer.current = setTimeout(() => setCopied(false), 2000);
    } else {
      toast.error(t("clipboard.failed"));
    }
  }, [text, t]);

  return { copied, handleCopy };
}

function CodeBlock({ children, className }: CodeBlockProps) {
  const t = useT();
  const text = extractText(children);
  const { copied, handleCopy } = useClipboardCopy(text);
  const lang = className?.match(/(?:^|\s)language-([^\s]+)/)?.[1] ?? "";
  // Only the highlighter's escaped output is marked as HTML; unsupported languages
  // use React's ordinary text rendering.
  const highlighted = useMemo(
    () => lang && hljs.getLanguage(lang) ? hljs.highlight(text, { language: lang }).value : null,
    [text, lang],
  );

  return (
    <div className="group/code relative my-2">
      {lang && (
        <div className="flex items-center justify-between rounded-t-lg border border-b-0 border-border bg-muted/80 px-4 py-1.5 text-xs text-muted-foreground">
          <span>{lang}</span>
        </div>
      )}
      <pre className={`overflow-x-auto border border-border bg-muted/50 p-4 text-sm ${lang ? "rounded-b-lg" : "rounded-lg"}`}>
        {highlighted === null ? (
          <code className={`text-foreground ${className ?? ""}`}>{text}</code>
        ) : (
          <code className={`text-foreground ${className ?? ""}`} dangerouslySetInnerHTML={{ __html: highlighted }} />
        )}
      </pre>
      <button
        type="button"
        onClick={handleCopy}
        className="absolute top-2 right-2 rounded-md border border-border bg-background px-2 py-1 text-xs text-muted-foreground opacity-0 shadow-sm transition-all hover:bg-muted group-hover/code:opacity-100 focus-visible:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring min-h-[44px] min-w-[44px] flex items-center justify-center"
        aria-label={t("aria.copy_code")}
      >
        {copied ? (
          <span className="flex items-center gap-1"><Check className="h-3 w-3 text-green-500" /> {t("codeblock.copied")}</span>
        ) : (
          <span className="flex items-center gap-1"><Copy className="h-3 w-3" /> {t("codeblock.copy")}</span>
        )}
      </button>
    </div>
  );
}

/** Recursively extract text from React children for clipboard. */
function extractText(children: ReactNode): string {
  if (typeof children === "string") return children;
  if (typeof children === "number") return String(children);
  if (Array.isArray(children)) return children.map(extractText).join("");
  if (React.isValidElement(children)) {
    return extractText(children.props.children ?? "");
  }
  return "";
}

/**
 * Renders attached file URLs as image thumbnails above the message content.
 */
function AttachedImages({ files }: { files: string[] }) {
  const t = useT();
  const imageFiles = files.filter((f) => /\.(jpg|jpeg|png|gif|webp)$/i.test(f));
  if (imageFiles.length === 0) return null;

  return (
    <div className="mb-2 flex flex-wrap gap-2">
      {imageFiles.map((url) => (
        <img
          key={url}
          src={url}
          alt={t("chatmsg.attached")}
          className="max-h-48 rounded-xl border border-border object-contain shadow-sm"
        />
      ))}
    </div>
  );
}

/**
 * Custom markdown renderer that converts /api/files/ image references into
 * rendered <img> tags instead of markdown image syntax.
 */
function ImageAwareMarkdown({ content }: { content: string }) {
  const t = useT();
  const processed = content.replace(MD_IMAGE_RE, "![]($1)");
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      components={{
        img: ({ src, alt }) => {
          if (src && src.startsWith("/api/files/")) {
            return (
              <img
                src={src}
                alt={alt || t("chatmsg.attached")}
                className="max-h-64 rounded-lg border border-border object-contain"
              />
            );
          }
          return <img src={src} alt={alt || ""} />;
        },
        pre: ({ children }) => {
          const parts = React.Children.toArray(children);
          const code = parts[0];
          if (parts.length === 1 && React.isValidElement<{ className?: string; children?: ReactNode }>(code)) {
            return <CodeBlock className={code.props.className}>{code.props.children}</CodeBlock>;
          }
          return <CodeBlock>{children}</CodeBlock>;
        },
        code: ({ className, children }) => {
          // Inline code (no language class = inline)
          if (!className) {
            return (
              <code className="rounded bg-muted px-1.5 py-0.5 text-sm text-foreground">
                {children}
              </code>
            );
          }
          // Fenced code block (has language class) — rendered inside <pre>
          return <code className={className}>{children}</code>;
        },
      }}
    >
      {processed}
    </ReactMarkdown>
  );
}

export default React.memo(function ChatMessage({
  message,
  conversationId,
  toolCallResults,
  onRegenerate,
  isFirstInGroup = true,
}: Props) {
  const t = useT();
  const { locale } = useLocale();
  const isUser = message.role === "user";
  const isTool = message.role === "tool";
  const [regenerating, setRegenerating] = useState(false);
  const { copied, handleCopy } = useClipboardCopy(message.content);

  const handleRegenerate = useCallback(async () => {
    if (!conversationId || regenerating) return;
    setRegenerating(true);
    try {
      if (onRegenerate) {
        onRegenerate();
      } else {
        await api.sendMessage(conversationId, message.content);
      }
    } catch {
      // silently fail - parent will handle query invalidation
    } finally {
      setRegenerating(false);
    }
  }, [conversationId, regenerating, onRegenerate, message.content]);

  if (isTool) return null;

  return (
    <div className={`flex ${isUser ? "justify-end" : "justify-start"} ${isFirstInGroup ? "mt-4" : "mt-1"} group`}>
      <div className={`max-w-[85%] sm:max-w-[75%] space-y-1 ${isUser ? "items-end" : "items-start"} flex flex-col`}>
        {/* Avatar + role label row */}
        {isFirstInGroup && (
          <div className={`flex items-center gap-2 ${isUser ? "flex-row-reverse" : "flex-row"}`}>
            <div className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full shadow-sm ${
              isUser
                ? "bg-primary text-primary-foreground"
                : "bg-gradient-to-br from-muted to-muted/70 text-muted-foreground border border-border/80"
            }`}>
              {isUser ? (
                <User className="h-3.5 w-3.5" />
              ) : (
                <Bot className="h-3.5 w-3.5" />
              )}
            </div>
            <span className="text-[11px] font-medium text-muted-foreground">
              {isUser ? t("chatmsg.you") : t("chatmsg.ai")}
            </span>
          </div>
        )}

        {/* Message bubble */}
        <div
          className={`rounded-2xl px-4 py-2.5 text-sm leading-relaxed transition-shadow ${
            isUser
              ? "bg-primary text-primary-foreground rounded-br-md shadow-md"
              : "bg-card text-foreground border border-border/60 shadow-sm hover:shadow-md rounded-bl-md"
          }`}
        >
          {message.tool_calls && message.tool_calls.length > 0 && (
            <ToolCallDisplay
              toolCalls={message.tool_calls}
              toolResults={toolCallResults}
            />
          )}

          {message.files && message.files.length > 0 && (
            <AttachedImages files={message.files} />
          )}

          {message.content && (
            <div className={`prose prose-sm dark:prose-invert max-w-none break-words ${isUser ? "prose-p:my-0" : ""}`}>
              <ImageAwareMarkdown content={message.content} />
            </div>
          )}
        </div>

        {/* Timestamp + action bar */}
        <div className={`flex items-center gap-2 ${isUser ? "flex-row-reverse" : "flex-row"}`}>
          <span
            className="text-[10px] text-muted-foreground/60"
            title={formatDateTime(message.created_at, locale)}
          >
            {formatRelativeTime(message.created_at, locale)}
          </span>

          {/* Action pill */}
          <div className="flex items-center gap-0.5 rounded-full border border-border bg-background/90 px-1.5 py-0.5 shadow-sm opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 transition-opacity">
            <button
              type="button"
              onClick={handleCopy}
              className="rounded-full p-2 hover:bg-muted transition-colors min-h-[44px] min-w-[44px]"
              aria-label={t("chatmsg.copy")}
              title={copied ? t("chatmsg.copied") : t("chatmsg.copy")}
            >
              {copied ? (
                <Check className="h-3.5 w-3.5 text-green-500" />
              ) : (
                <Copy className="h-3.5 w-3.5 text-muted-foreground" />
              )}
            </button>
            {!isUser && conversationId && (
              <button
                type="button"
                onClick={handleRegenerate}
                disabled={regenerating}
                className="rounded-full p-2 hover:bg-muted transition-colors disabled:opacity-50 min-h-[44px] min-w-[44px]"
                aria-label={t("chatmsg.regenerate")}
                title={t("chatmsg.regenerate")}
              >
                <RefreshCw className={`h-3.5 w-3.5 text-muted-foreground ${regenerating ? "animate-spin" : ""}`} />
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
});
