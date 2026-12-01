import { useT } from "@/lib/i18n";
import type { Conversation } from "@/lib/types";
import ConversationList from "./ConversationList";
import { PanelLeftClose, PanelLeft } from "lucide-react";
import { useIsMobile } from "@/hooks/use-mobile";
import {
  Sheet,
  SheetContent,
} from "@/components/ui/sheet";

// ---------------------------------------------------------------------------
// ChatSidebar — collapsible conversation sidebar
// ---------------------------------------------------------------------------

export default function ChatSidebar({
  collapsed,
  onToggleCollapse,
  onNew,
  conversations,
  loading,
}: {
  collapsed: boolean;
  onToggleCollapse: () => void;
  onNew: () => void;
  conversations: Conversation[];
  loading: boolean;
}) {
  const t = useT();
  const isMobile = useIsMobile();

  // On mobile, render collapsed rail only; expanded state is handled via Sheet
  if (isMobile) {
    return (
      <aside
        aria-label="Conversations"
        className="shrink-0 w-12 border-r border-border bg-muted/50 dark:bg-muted/30 overflow-hidden"
      >
        <div className="flex flex-col items-center gap-2 py-2">
          <button
            type="button"
            onClick={onToggleCollapse}
            className="rounded-lg p-2 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            aria-label={t("chat.sidebar.expand")}
          >
            <PanelLeft className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={onNew}
            className="rounded-lg p-2 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            aria-label={t("chat.sidebar.new")}
          >
            <svg
              className="h-4 w-4"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth={2}
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M12 5v14M5 12h14" />
            </svg>
          </button>
        </div>
      </aside>
    );
  }

  // Desktop: inline collapsible sidebar
  return (
    <aside
      aria-label="Conversations"
      className={`shrink-0 border-r border-border bg-muted/50 dark:bg-muted/30 transition-all duration-200 ease-in-out overflow-hidden ${
        collapsed ? "w-12" : "w-60"
      }`}
    >
      {collapsed ? (
        <div className="flex flex-col items-center gap-2 py-2">
          <button
            type="button"
            onClick={onToggleCollapse}
            className="rounded-lg p-2 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            aria-label={t("chat.sidebar.expand")}
          >
            <PanelLeft className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={onNew}
            className="rounded-lg p-2 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            aria-label={t("chat.sidebar.new")}
          >
            <svg
              className="h-4 w-4"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth={2}
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M12 5v14M5 12h14" />
            </svg>
          </button>
        </div>
      ) : (
        <div className="flex h-full flex-col">
          <div className="flex items-center justify-end px-3 py-2">
            <button
              type="button"
              onClick={onToggleCollapse}
              className="rounded-lg p-1 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
              aria-label={t("chat.sidebar.collapse")}
            >
              <PanelLeftClose className="h-4 w-4" />
            </button>
          </div>
          <div className="flex-1 overflow-hidden">
            <ConversationList
              conversations={conversations}
              loading={loading}
              onNew={onNew}
            />
          </div>
        </div>
      )}
    </aside>
  );
}

// ---------------------------------------------------------------------------
// ChatSidebarSheet — mobile Sheet overlay wrapper
// ---------------------------------------------------------------------------

export function ChatSidebarSheet({
  open,
  onOpenChange,
  onNew,
  conversations,
  loading,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onNew: () => void;
  conversations: Conversation[];
  loading: boolean;
}) {
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="left" className="w-72 p-0 pr-14 lg:pr-0">
        <div className="flex h-full flex-col pt-4">
          <div className="flex-1 overflow-hidden">
            <ConversationList
              conversations={conversations}
              loading={loading}
              onNew={() => {
                onNew();
                onOpenChange(false);
              }}
            />
          </div>
        </div>
      </SheetContent>
    </Sheet>
  );
}
