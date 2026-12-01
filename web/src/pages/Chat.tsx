import { useState, useEffect, useRef, useCallback } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { VList } from "virtua";
import { api } from "../lib/api";
import { useT } from "../lib/i18n";
import type { ChatMessage as ChatMessageType, Conversation } from "../lib/types";
import ChatMessage from "../components/ChatMessage";
import ChatInput, { type SendPayload } from "../components/ChatInput";
import ErrorBanner from "../components/ErrorBanner";
import Spinner from "../components/Spinner";
import { useChatMessages } from "../hooks/useChatMessages";
import { useChatStream } from "../hooks/useChatStream";
import { useFilePipeline } from "../hooks/useFilePipeline";
import ChatSidebar, { ChatSidebarSheet } from "../components/ChatSidebar";
import StreamingIndicator from "../components/StreamingIndicator";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Button } from "@/components/ui/button";
import { Download, Sparkles, ArrowDown, Settings, MessageSquare, Menu } from "lucide-react";
import { toast } from "sonner";
import EmptyState from "../components/EmptyState";
import { downloadFile } from "../lib/utils";
import { useChatSettings } from "../hooks/useChatSettings";
import ChatSettingsPanel from "../components/ChatSettingsPanel";
import { MemoryContextBadge } from "../components/MemoryContextBadge";
import { useIsMobile } from "@/hooks/use-mobile";

export default function Chat() {
  const t = useT();
  const { id: conversationId } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const messagesContainerRef = useRef<HTMLDivElement>(null);
  const vListRef = useRef<any>(null);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [sheetOpen, setSheetOpen] = useState(false);
  const isMobile = useIsMobile();
  const [isUserScrolledUp, setIsUserScrolledUp] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const { settings, updateSettings, resetSettings, toApiPayload } = useChatSettings();

  // --- Queries ---
  const { data: convList, isLoading: listLoading } = useQuery({
    queryKey: ["conversations"],
    queryFn: () => api.listConversations({ limit: 100 }),
  });

  const {
    data: convDetail,
    isLoading: detailLoading,
    isError: detailError,
    error: detailErrorObj,
  } = useQuery({
    queryKey: ["conversation", conversationId],
    queryFn: conversationId ? () => api.getConversation(conversationId) : undefined,
    enabled: !!conversationId,
  });

  // --- Mutations ---
  const createMutation = useMutation({
    mutationFn: (body: { title: string; memory_mode?: string }) => api.createConversation(body),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ["conversations"] });
      navigate(`/chat/${data.conversation.id}`);
    },
    onError: (err: Error) => {
      toast.error(t("chat.error.create_failed", { msg: err.message }));
    },
  });

  const updateModeMutation = useMutation({
    mutationFn: (memory_mode: string) =>
      api.updateConversation(conversationId!, { memory_mode }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["conversation", conversationId] });
    },
    onError: (err: Error) => {
      toast.error(t("chat.error.update_mode_failed", { msg: err.message }));
    },
  });

  // --- Derived data ---
  const messages: ChatMessageType[] = convDetail?.messages ?? [];
  const conversation: Conversation | undefined = convDetail?.conversation;
  const processedMessages = useChatMessages(messages, conversationId);

  // --- Extracted hooks ---
  const { processingStep, processFiles } = useFilePipeline();

  const {
    streamingContent,
    isStreaming,
    streamPhase,
    streamError,
    streamingToolCalls,
    sendMessage,
    abortStream,
    clearError,
    retryLastMessage,
  } = useChatStream({
    conversationId,
    conversation,
    messageCount: messages.length,
    toApiPayload,
  });

  // --- Scroll management ---
  // Auto-scroll on new messages (only if at bottom)
  useEffect(() => {
    if (!isUserScrolledUp && vListRef.current) {
      // Scroll to the end of the virtual list
      vListRef.current.scrollToIndex(processedMessages.length - 1, { align: "end" });
    }
  }, [processedMessages.length, isUserScrolledUp]);

  const scrollToBottom = useCallback(() => {
    if (vListRef.current) {
      vListRef.current.scrollToIndex(processedMessages.length - 1, { align: "end" });
    }
    setIsUserScrolledUp(false);
  }, [processedMessages.length]);

  // Auto-scroll during streaming only if user hasn't scrolled up
  useEffect(() => {
    if (isStreaming && !isUserScrolledUp && vListRef.current) {
      vListRef.current.scrollToIndex(processedMessages.length - 1, { align: "end" });
    }
  }, [streamingContent, isStreaming, isUserScrolledUp, processedMessages.length]);

  // --- Actions ---
  function handleNew() {
    createMutation.mutate({ title: t("chat.new_dialog.title") });
  }

  const handleSend = useCallback(
    async (payload: SendPayload) => {
      if (!conversationId) return;

      let fileUrls: string[] = [];
      let extractionContext = "";

      if (payload.files.length > 0) {
        try {
          const result = await processFiles(payload.files);
          fileUrls = result.fileUrls;
          extractionContext = result.extractionContext;
        } catch (err: unknown) {
          const msg = err instanceof Error ? err.message : "File processing failed";
          toast.error(t("chat.error.send_failed", { msg }));
          return;
        }
      }

      const finalContent = payload.content + extractionContext;
      await sendMessage(finalContent, fileUrls);
    },
    [conversationId, processFiles, sendMessage, t],
  );

  const handleSendRef = useRef(handleSend);
  handleSendRef.current = handleSend;

  const handleRegenerate = useCallback(() => {
    if (!conversationId) return;
    const lastUserMsg = [...messages].reverse().find((m) => m.role === "user");
    if (!lastUserMsg) return;
    handleSendRef.current({ content: lastUserMsg.content, files: [] });
  }, [conversationId, messages]);

  const handleExport = useCallback(
    async (format: "json" | "markdown") => {
      if (!conversationId) return;
      try {
        const result = await api.exportConversation(conversationId, format);
        downloadFile(result.content, result.filename, result.mime);
        toast.success(t("chat.sidebar.export.filename", { name: result.filename }));
      } catch {
        toast.error(t("chat.sidebar.export.error"));
      }
    },
    [conversationId, t],
  );

  return (
    <>
      <div className="flex h-[calc(100vh-3rem)] overflow-hidden rounded-lg border border-border bg-card shadow-sm">
        {!isMobile && (
          <ChatSidebar
            collapsed={sidebarCollapsed}
            onToggleCollapse={() => setSidebarCollapsed((prev) => !prev)}
            onNew={handleNew}
            conversations={convList?.conversations ?? []}
            loading={listLoading}
          />
        )}

        {isMobile && (
          <ChatSidebarSheet
            open={sheetOpen}
            onOpenChange={setSheetOpen}
            onNew={handleNew}
            conversations={convList?.conversations ?? []}
            loading={listLoading}
          />
        )}

        <main aria-label="Chat" className="flex flex-1 flex-col overflow-hidden">
          {conversationId ? (
            <>
              {/* Top bar: title + actions */}
              <div className="flex flex-wrap items-center border-b border-border bg-card/80 px-4 py-2.5 backdrop-blur-sm lg:flex-nowrap">
                {isMobile && (
                  <button
                    type="button"
                    onClick={() => setSheetOpen(true)}
                    className="mr-2 shrink-0 rounded-lg p-2 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground min-h-[44px] min-w-[44px] flex items-center justify-center"
                    aria-label={t("chat.sidebar.expand")}
                  >
                    <Menu className="h-5 w-5" />
                  </button>
                )}
                <div className="min-w-0 flex-1">
                  {detailLoading ? (
                    <div className="flex items-center gap-2">
                      <div className="h-4 w-32 animate-pulse rounded bg-muted" />
                    </div>
                  ) : (
                    <>
                      <h3 className="truncate text-sm font-semibold text-foreground">
                        {conversation?.title ?? t("chat.loading")}
                      </h3>
                      <MemoryContextBadge
                        memoryMode={conversation?.memory_mode ?? null}
                        personKey={conversation?.person_key ?? null}
                        messageCount={conversation?.message_count}
                      />
                    </>
                  )}
                </div>
                {conversation && (
                  <div className="flex w-full items-center justify-end gap-2 flex-wrap lg:w-auto lg:shrink-0">
                    <Select
                      value={conversation.memory_mode}
                      onValueChange={(v) => {
                        if (v) updateModeMutation.mutate(v);
                      }}
                    >
                      <SelectTrigger className="h-7 w-auto rounded-full text-xs" aria-label={t("chat.mode.label")}>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="manual" title={t("chat.mode.tip.manual")}>{t("chat.mode.manual")}</SelectItem>
                        <SelectItem value="auto" title={t("chat.mode.tip.auto")}>{t("chat.mode.auto")}</SelectItem>
                        <SelectItem value="batch" title={t("chat.mode.tip.batch")}>{t("chat.mode.batch")}</SelectItem>
                      </SelectContent>
                    </Select>
                    <Select
                      onValueChange={(v) => {
                        if (v === "json" || v === "markdown") handleExport(v);
                      }}
                    >
                      <SelectTrigger className="h-7 w-auto rounded-full text-xs gap-1" aria-label={t("chat.sidebar.export")}>
                        <Download className="h-3 w-3" />
                        <SelectValue placeholder={t("chat.sidebar.export")} />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="json">{t("chat.sidebar.export.json")}</SelectItem>
                        <SelectItem value="markdown">{t("chat.sidebar.export.markdown")}</SelectItem>
                      </SelectContent>
                    </Select>
                    <button
                      type="button"
                      onClick={() => setShowSettings((prev) => !prev)}
                      className={`rounded-full p-1.5 transition-colors min-h-[44px] min-w-[44px] lg:min-h-0 lg:min-w-0 flex items-center justify-center ${
                        showSettings
                          ? "bg-primary text-primary-foreground"
                          : "text-muted-foreground hover:bg-muted hover:text-foreground"
                      }`}
                      aria-label={t("chat.settings.title")}
                      title={t("chat.settings.title")}
                    >
                      <Settings className="h-3.5 w-3.5" />
                    </button>
                  </div>
                )}
              </div>

              {/* Chat settings panel (toggle) */}
              {showSettings && (
                <div role="dialog" aria-label="Chat settings">
                  <ChatSettingsPanel
                    settings={settings}
                    onUpdate={updateSettings}
                    onReset={resetSettings}
                    onClose={() => setShowSettings(false)}
                  />
                </div>
              )}

              {/* Messages area */}
              <div
                ref={messagesContainerRef}
                role="log"
                aria-label="Chat messages"
                className="flex-1 overflow-y-auto px-4 py-4 scroll-smooth"
              >
                {detailLoading && (
                  <div className="flex flex-col items-center gap-3 py-12">
                    <Spinner size="md" />
                    <span className="text-sm text-muted-foreground">{t("chat.loading")}</span>
                  </div>
                )}
                {detailError && (
                  <ErrorBanner
                    message={t("person.load_error", {
                      msg: detailErrorObj instanceof Error ? detailErrorObj.message : t("person.unknown_error"),
                    })}
                  />
                )}
                {!detailLoading && messages.length === 0 && (
                  <div className="flex flex-1 flex-col items-center justify-center py-16">
                    <EmptyState
                      icon={MessageSquare}
                      title={t("chat.first_message_hint")}
                      description={t("chat.welcome.hint")}
                    />
                    <div className="mt-6 flex flex-col gap-2.5 text-xs text-muted-foreground/70">
                      <p className="font-medium text-muted-foreground/90">{t("chat.empty.hint")}</p>
                      <div className="flex items-start gap-2">
                        <span className="mt-px text-primary/60">1.</span>
                        <span>{t("chat.empty.tip.search")}</span>
                      </div>
                      <div className="flex items-start gap-2">
                        <span className="mt-px text-primary/60">2.</span>
                        <span>{t("chat.empty.tip.save")}</span>
                      </div>
                      <div className="flex items-start gap-2">
                        <span className="mt-px text-primary/60">3.</span>
                        <span>{t("chat.empty.tip.files")}</span>
                      </div>
                    </div>
                  </div>
                )}

                {/* Virtual scrolling for messages */}
                {processedMessages.length > 0 && (
                  <VList
                    ref={vListRef}
                    style={{ height: "100%" }}
                    onScroll={(offset) => {
                      // Update scroll state for auto-scroll detection
                      const container = messagesContainerRef.current;
                      if (container) {
                        const distanceFromBottom = container.scrollHeight - offset - container.clientHeight;
                        setIsUserScrolledUp(distanceFromBottom > 120);
                      }
                    }}
                  >
                    {processedMessages.map(({ message: msg, toolCallResults }, idx) => {
                      const prevMsg = idx > 0 ? processedMessages[idx - 1].message : null;
                      const isFirstInGroup = !prevMsg || prevMsg.role !== msg.role;

                      return (
                        <div key={msg.id} className="px-4 py-1">
                          <ChatMessage
                            message={msg}
                            conversationId={conversationId}
                            toolCallResults={toolCallResults}
                            onRegenerate={msg.role === "assistant" ? handleRegenerate : undefined}
                            isFirstInGroup={isFirstInGroup}
                          />
                        </div>
                      );
                    })}
                  </VList>
                )}

                {/* Sentinel element for IntersectionObserver */}
                <div className="h-1" />

                {/* Streaming indicator */}
                {isStreaming && (
                  <StreamingIndicator
                    isStreaming={isStreaming}
                    streamPhase={streamPhase}
                    streamingContent={streamingContent}
                    streamingToolCalls={streamingToolCalls}
                  />
                )}

                {/* Error banner with retry */}
                {streamError && (
                  <div className="mt-4 max-w-[85%]">
                    <ErrorBanner
                      message={streamError}
                      retry={retryLastMessage}
                      onDismiss={clearError}
                    />
                  </div>
                )}

                {/* File processing pipeline indicator */}
                {processingStep && (
                  <div aria-live="polite" className="mt-4 flex justify-start">
                    <div className="flex items-center gap-2 rounded-2xl border border-blue-200 dark:border-blue-800/50 bg-blue-50 dark:bg-blue-900/20 px-4 py-2.5 text-sm text-blue-700 dark:text-blue-300 shadow-sm rounded-bl-md">
                      <Spinner size="sm" className="border-blue-200 border-t-blue-600 dark:border-blue-700 dark:border-t-blue-300" />
                      <span>
                        {processingStep === "uploading" && t("chat.file_pipeline.uploading")}
                        {processingStep === "ingesting" && t("chat.file_pipeline.ingesting")}
                        {processingStep === "extracting" && t("chat.file_pipeline.extracting")}
                      </span>
                    </div>
                  </div>
                )}

                {/* Scroll to bottom button */}
                {isUserScrolledUp && (
                  <div className="sticky bottom-4 flex justify-center z-10">
                    <button
                      type="button"
                      onClick={scrollToBottom}
                      className="flex items-center gap-2 rounded-full border border-border bg-background/90 px-4 py-2 text-sm font-medium text-foreground shadow-lg backdrop-blur-sm transition-all hover:bg-muted hover:shadow-xl"
                      aria-label={t("chat.scroll_to_bottom")}
                    >
                      <ArrowDown className="h-4 w-4" />
                      {t("chat.scroll_to_bottom")}
                    </button>
                  </div>
                )}

              </div>

              <ChatInput
                onSend={handleSend}
                disabled={processingStep !== null}
                isStreaming={isStreaming}
              />

              {isStreaming && (
                <div className="flex justify-center border-t border-border bg-card/80 px-4 py-2 backdrop-blur-sm">
                  <Button
                    variant="destructive"
                    size="sm"
                    className="gap-1.5 text-xs shadow-md hover:shadow-lg transition-shadow"
                    onClick={abortStream}
                  >
                    <span className="relative flex h-3 w-3">
                      <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-red-400 opacity-75" />
                      <span className="relative inline-flex h-3 w-3 rounded-full bg-red-500" />
                    </span>
                    {t("chat.stop_generation")}
                  </Button>
                </div>
              )}
            </>
          ) : (
            <div className="relative flex flex-1 flex-col items-center justify-center">
              {isMobile && (
                <div className="absolute left-0 top-0 p-2">
                  <button
                    type="button"
                    onClick={() => setSheetOpen(true)}
                    className="rounded-lg p-2 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground min-h-[44px] min-w-[44px] flex items-center justify-center"
                    aria-label={t("chat.sidebar.expand")}
                  >
                    <Menu className="h-5 w-5" />
                  </button>
                </div>
              )}
              <EmptyState
                icon={Sparkles}
                title={t("chat.welcome.title")}
                description={t("chat.welcome.desc")}
                action={
                  <div className="flex flex-col items-center gap-3">
                    <Button onClick={handleNew} disabled={createMutation.isPending}>
                      {createMutation.isPending ? t("chat.new_dialog.creating") : t("chat.new_button")}
                    </Button>
                    {(convList?.conversations?.length ?? 0) > 0 && (
                      <p className="text-xs text-muted-foreground/60">
                        {t("chat.welcome.or_select")}
                      </p>
                    )}
                  </div>
                }
              />
              <p className="mt-4 text-xs text-muted-foreground/50">{t("chat.welcome.hint")}</p>
            </div>
          )}
        </main>
      </div>
    </>
  );
}
