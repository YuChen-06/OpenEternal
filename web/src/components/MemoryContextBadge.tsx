import { useT } from "@/lib/i18n"

interface MemoryContextBadgeProps {
  memoryMode: string | null
  personKey: string | null
  messageCount?: number
}

export function MemoryContextBadge({ memoryMode, personKey, messageCount }: MemoryContextBadgeProps) {
  const t = useT()

  const modeLabels: Record<string, string> = {
    manual: t("chat.mode.manual"),
    auto: t("chat.mode.auto"),
    batch: t("chat.mode.batch"),
  }

  if (!memoryMode && !personKey) return null

  return (
    <div className="flex items-center gap-2 text-xs text-muted-foreground">
      {memoryMode && (
        <span className="px-2 py-0.5 rounded-full bg-muted border border-border">
          {modeLabels[memoryMode] || memoryMode}
        </span>
      )}
      {personKey && (
        <span className="px-2 py-0.5 rounded-full bg-blue-50 dark:bg-blue-900/20 border border-blue-200 dark:border-blue-800 text-blue-600 dark:text-blue-400">
          {personKey}
        </span>
      )}
      {messageCount !== undefined && messageCount > 0 && (
        <span className="text-muted-foreground/70">
          {messageCount} {messageCount === 1 ? t("chat.sidebar.messages_one") : t("chat.sidebar.messages", { count: messageCount })}
        </span>
      )}
    </div>
  )
}
