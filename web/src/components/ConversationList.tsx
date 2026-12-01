import { useState, useMemo, useCallback } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { Conversation } from "../lib/types";
import { api } from "../lib/api";
import { useT, useLocale } from "@/lib/i18n";
import { formatRelativeTime } from "@/lib/date";
import { MessageSquare, Plus, Trash2, Search, Hash, Pin } from "lucide-react";
import { toast } from "sonner";

interface Props {
  conversations: Conversation[];
  loading?: boolean;
  onNew: () => void;
}

// ---------------------------------------------------------------------------
// Time-range grouping helpers
// ---------------------------------------------------------------------------

type GroupLabel = "today" | "yesterday" | "week" | "older";

const GROUP_LABEL_I18N_KEY: Record<GroupLabel, import("../lib/i18n").TranslationKey> = {
  today: "chat.sidebar.group.today",
  yesterday: "chat.sidebar.group.yesterday",
  week: "chat.sidebar.group.week",
  older: "chat.sidebar.group.older",
};

interface TimeGroup {
  label: GroupLabel;
  items: Conversation[];
}

function startOfDay(d: Date): Date {
  const r = new Date(d);
  r.setHours(0, 0, 0, 0);
  return r;
}

function classifyDate(iso: string): GroupLabel {
  const d = new Date(iso);
  const now = new Date();
  const todayStart = startOfDay(now);
  const yesterdayStart = new Date(todayStart);
  yesterdayStart.setDate(yesterdayStart.getDate() - 1);
  const weekStart = new Date(todayStart);
  weekStart.setDate(weekStart.getDate() - 7);

  if (d >= todayStart) return "today";
  if (d >= yesterdayStart) return "yesterday";
  if (d >= weekStart) return "week";
  return "older";
}

function groupConversations(convs: Conversation[]): TimeGroup[] {
  const buckets: Record<GroupLabel, Conversation[]> = {
    today: [],
    yesterday: [],
    week: [],
    older: [],
  };
  for (const c of convs) {
    buckets[classifyDate(c.updated_at)].push(c);
  }
  const order: GroupLabel[] = ["today", "yesterday", "week", "older"];
  return order
    .filter((k) => buckets[k].length > 0)
    .map((k) => ({ label: k, items: buckets[k] }));
}

export default function ConversationList({ conversations, loading, onNew }: Props) {
  const { id: activeId } = useParams();
  const t = useT();
  const { locale } = useLocale();
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editValue, setEditValue] = useState("");

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.deleteConversation(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["conversations"] });
    },
    onError: (err: Error) => {
      toast.error(err.message);
    },
  });

  const renameMutation = useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) =>
      api.updateConversation(id, { title }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["conversations"] });
    },
    onError: (err: Error) => {
      toast.error(err.message);
    },
  });

  const pinMutation = useMutation({
    mutationFn: ({ id, is_pinned }: { id: string; is_pinned: boolean }) =>
      api.updateConversation(id, { is_pinned }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["conversations"] });
    },
    onError: (err: Error) => {
      toast.error(err.message);
    },
  });

  const filtered = useMemo(() =>
    conversations.filter((c) =>
      c.title.toLowerCase().includes(search.toLowerCase()),
    ),
    [conversations, search],
  );

  // Escape key to clear search
  const handleSearchKeyDown = useCallback((e: React.KeyboardEvent) => {
    if (e.key === "Escape") {
      setSearch("");
    }
  }, []);

  const groups = useMemo(() => groupConversations(filtered), [filtered]);

  function handleRenameStart(conv: Conversation) {
    setEditingId(conv.id);
    setEditValue(conv.title);
  }

  function handleRenameSave(id: string) {
    const trimmed = editValue.trim();
    if (trimmed && trimmed !== conversations.find((c) => c.id === id)?.title) {
      renameMutation.mutate({ id, title: trimmed });
    }
    setEditingId(null);
    setEditValue("");
  }

  function handleRenameKeyDown(e: React.KeyboardEvent, id: string) {
    if (e.key === "Enter") {
      e.preventDefault();
      handleRenameSave(id);
    } else if (e.key === "Escape") {
      setEditingId(null);
      setEditValue("");
    }
  }

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between px-3 py-2">
        <span className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
          {t("chat.sidebar.title")}
        </span>
        <button
          type="button"
          onClick={onNew}
          className="rounded-lg p-1 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground min-h-[44px] min-w-[44px] lg:min-h-0 lg:min-w-0"
          aria-label={t("chat.sidebar.new")}
        >
          <Plus className="h-4 w-4" />
        </button>
      </div>

      {/* Search filter */}
      <div className="px-3 pb-2">
        <div className="relative">
          <Search className="absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={handleSearchKeyDown}
            placeholder={t("chat.sidebar.search")}
            className="w-full rounded-md border border-border bg-background py-1.5 pl-7 pr-2 text-xs text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-ring"
          />
        </div>
      </div>

      <div className="flex-1 overflow-y-auto scrollbar-thin-styled">
        {loading && (
          <div className="px-3 py-2 text-xs text-muted-foreground">{t("chat.sidebar.loading")}</div>
        )}
        {!loading && filtered.length === 0 && (
          <div className="flex flex-col items-center gap-3 px-3 py-10 text-center">
            <div className="rounded-full bg-muted/60 p-3">
              <MessageSquare className="h-6 w-6 text-muted-foreground/40" />
            </div>
            <div>
              <p className="text-xs font-medium text-muted-foreground">
                {search ? t("chat.sidebar.no_results") : t("chat.sidebar.empty")}
              </p>
              {!search && (
                <p className="mt-1 text-[10px] text-muted-foreground/60">
                  {t("chat.sidebar.empty_hint")}
                </p>
              )}
            </div>
          </div>
        )}
        {groups.map((group) => (
          <div key={group.label}>
            <div className="px-3 pt-3 pb-1 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground/70">
              {t(GROUP_LABEL_I18N_KEY[group.label])}
            </div>
            {group.items.map((conv) => {
              const active = conv.id === activeId;
              const isEditing = editingId === conv.id;
              return (
                <div key={conv.id} className="group relative">
                  <Link
                    to={`/chat/${conv.id}`}
                    className={`block px-3 py-2.5 text-sm transition-colors ${
                      active
                        ? "bg-primary text-primary-foreground"
                        : "text-foreground hover:bg-muted/80 active:bg-muted"
                    }`}
                    onClick={(e) => {
                      if (isEditing) e.preventDefault();
                    }}
                  >
                    <div className="flex items-center gap-1">
                      {isEditing ? (
                        <input
                          type="text"
                          value={editValue}
                          onChange={(e) => setEditValue(e.target.value)}
                          onBlur={() => handleRenameSave(conv.id)}
                          onKeyDown={(e) => handleRenameKeyDown(e, conv.id)}
                          autoFocus
                          className="min-w-0 flex-1 rounded border border-ring bg-background px-1 py-0.5 text-xs text-foreground focus:outline-none"
                          onClick={(e) => e.preventDefault()}
                        />
                      ) : (
                        <>
                          <div
                            className="min-w-0 flex-1 truncate font-medium"
                            onDoubleClick={(e) => {
                              e.preventDefault();
                              e.stopPropagation();
                              handleRenameStart(conv);
                            }}
                          >
                            {conv.is_pinned && <Pin className="mr-1 inline h-3 w-3 text-primary" />}
                            {conv.title}
                          </div>
                        </>
                      )}
                      <button
                        type="button"
                        onClick={(e) => {
                          e.preventDefault();
                          e.stopPropagation();
                          pinMutation.mutate({ id: conv.id, is_pinned: !conv.is_pinned });
                        }}
                        className={`shrink-0 rounded p-1 transition-opacity min-h-[44px] min-w-[44px] ${
                          active
                            ? "text-primary-foreground/70 hover:text-primary-foreground"
                            : "text-muted-foreground opacity-0 group-hover:opacity-100 hover:text-primary"
                        }`}
                        aria-label={conv.is_pinned ? t("chat.sidebar.unpin") : t("chat.sidebar.pin")}
                        title={conv.is_pinned ? t("chat.sidebar.unpin") : t("chat.sidebar.pin")}
                      >
                        <Pin className={`h-3.5 w-3.5 ${conv.is_pinned ? "fill-current" : ""}`} />
                      </button>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.preventDefault();
                          e.stopPropagation();
                          if (window.confirm(t("chat.sidebar.confirm_delete"))) {
                            deleteMutation.mutate(conv.id);
                          }
                        }}
                        className={`shrink-0 rounded p-1 transition-opacity min-h-[44px] min-w-[44px] ${
                          active
                            ? "text-primary-foreground/70 hover:text-primary-foreground"
                            : "text-muted-foreground opacity-0 group-hover:opacity-100 hover:text-destructive"
                        }`}
                        aria-label={t("chat.sidebar.delete")}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                    <div className="mt-0.5 flex items-center gap-2 text-xs text-muted-foreground">
                      {conv.person_key && (
                        <span className="truncate">{conv.person_key}</span>
                      )}
                      {conv.message_count != null && conv.message_count > 0 && (
                        <span className="flex items-center gap-0.5 shrink-0" title={t("chat.sidebar.messages", { count: conv.message_count })}>
                          <Hash className="h-3 w-3" />
                          {conv.message_count}
                        </span>
                      )}
                      <span className="ml-auto shrink-0">{formatRelativeTime(conv.updated_at, locale)}</span>
                    </div>
                    {conv.last_message_preview && (
                      <div className="mt-0.5 truncate text-[11px] text-muted-foreground/70 italic">
                        {conv.last_message_preview}
                      </div>
                    )}
                  </Link>
                </div>
              );
            })}
          </div>
        ))}
      </div>
    </div>
  );
}
