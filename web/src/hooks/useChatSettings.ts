import { useCallback, useEffect } from "react";
import useLocalStorageState from "use-local-storage-state";

// ---------------------------------------------------------------------------
// Chat settings — persisted in localStorage, passed to streaming API
// ---------------------------------------------------------------------------

const STORAGE_KEY = "openeternal_chat_settings";

export interface ChatSettings {
  /** LLM model override (empty = use server default) */
  model: string;
  /** System prompt override (empty = use server default) */
  systemPrompt: string;
  /** Sampling temperature 0..2 */
  temperature: number;
  /** Max tokens for response generation */
  maxTokens: number;
}

const DEFAULTS: ChatSettings = {
  model: "",
  systemPrompt: "",
  temperature: 1.0,
  maxTokens: 4096,
};

function isPartialChatSettings(v: unknown): v is Partial<ChatSettings> {
  if (typeof v !== "object" || v === null || Array.isArray(v)) return false;
  if ("model" in v && typeof v.model !== "string") return false;
  if ("systemPrompt" in v && typeof v.systemPrompt !== "string") return false;
  if ("temperature" in v && typeof v.temperature !== "number") return false;
  if ("maxTokens" in v && typeof v.maxTokens !== "number") return false;
  return true;
}

export function useChatSettings() {
  const [settings, setSettings] = useLocalStorageState<ChatSettings>(STORAGE_KEY, {
    defaultValue: DEFAULTS,
  });

  // Sanitize stored value — merge with defaults and fix type mismatches
  useEffect(() => {
    if (!isPartialChatSettings(settings)) {
      setSettings({ ...DEFAULTS });
    } else if (
      settings.model !== DEFAULTS.model ||
      settings.systemPrompt !== DEFAULTS.systemPrompt ||
      settings.temperature !== DEFAULTS.temperature ||
      settings.maxTokens !== DEFAULTS.maxTokens
    ) {
      // Only merge if any default keys are missing (first load from partial stored data)
      const merged = { ...DEFAULTS, ...settings };
      if (JSON.stringify(merged) !== JSON.stringify(settings)) {
        setSettings(merged);
      }
    }
    // Run only once on mount — subsequent changes come from user actions
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const updateSettings = useCallback(
    (patch: Partial<ChatSettings>) => {
      setSettings((prev) => ({ ...prev, ...patch }));
    },
    [setSettings],
  );

  const resetSettings = useCallback(() => {
    setSettings({ ...DEFAULTS });
  }, [setSettings]);

  /** Returns a plain object suitable for sending to the API. Omits defaults. */
  const toApiPayload = useCallback((): Record<string, unknown> => {
    const payload: Record<string, unknown> = {};
    if (settings.model) payload.model = settings.model;
    if (settings.systemPrompt) payload.system_prompt = settings.systemPrompt;
    if (settings.temperature !== DEFAULTS.temperature) payload.temperature = settings.temperature;
    if (settings.maxTokens !== DEFAULTS.maxTokens) payload.max_tokens = settings.maxTokens;
    return payload;
  }, [settings]);

  return { settings, updateSettings, resetSettings, toApiPayload };
}
