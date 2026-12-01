import { useState, useEffect, useRef, useMemo } from "react";
import type { ChatSettings } from "../hooks/useChatSettings";
import { useT } from "../lib/i18n";
import { X, RotateCcw, Search, ChevronDown, Check } from "lucide-react";

interface Props {
  settings: ChatSettings;
  onUpdate: (patch: Partial<ChatSettings>) => void;
  onReset: () => void;
  onClose: () => void;
}

const MODEL_PRESETS = [
  { value: "", label: "Server default" },
  { value: "mimo-v2.5-pro", label: "MiMo v2.5 Pro" },
  { value: "mimo-v2.5", label: "MiMo v2.5" },
  { value: "gpt-4o", label: "GPT-4o" },
  { value: "gpt-4o-mini", label: "GPT-4o Mini" },
  { value: "gpt-4-turbo", label: "GPT-4 Turbo" },
  { value: "claude-sonnet-4-20250514", label: "Claude Sonnet 4" },
  { value: "claude-3-5-haiku-20241022", label: "Claude 3.5 Haiku" },
  { value: "deepseek-chat", label: "DeepSeek Chat" },
  { value: "deepseek-reasoner", label: "DeepSeek Reasoner" },
];

export default function ChatSettingsPanel({ settings, onUpdate, onReset, onClose }: Props) {
  const t = useT();
  const [maxTokensInput, setMaxTokensInput] = useState(String(settings.maxTokens));

  useEffect(() => {
    setMaxTokensInput(String(settings.maxTokens));
  }, [settings.maxTokens]);

  const maxTokensOutOfRange =
    parseInt(maxTokensInput, 10) < 256 || parseInt(maxTokensInput, 10) > 128000;

  return (
    <div className="w-full border-b border-border bg-card/90 px-4 py-4 backdrop-blur-sm">
      <div className="mx-auto flex max-w-2xl items-center justify-between">
        <h4 className="text-sm font-semibold text-foreground">
          {t("chat.settings.title")}
        </h4>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onReset}
            className="rounded-md p-1.5 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground min-h-[44px] min-w-[44px] lg:min-h-0 lg:min-w-0 flex items-center justify-center"
            title={t("chat.settings.reset")}
            aria-label={t("chat.settings.reset")}
          >
            <RotateCcw className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={onClose}
            className="rounded-md p-1.5 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground min-h-[44px] min-w-[44px] lg:min-h-0 lg:min-w-0 flex items-center justify-center"
            aria-label={t("chat.settings.close")}
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      <div className="mx-auto mt-3 grid max-w-2xl grid-cols-1 gap-4 sm:grid-cols-2">
        {/* Model selector */}
        <div className="space-y-1.5">
          <label className="text-xs font-medium text-muted-foreground">
            {t("chat.settings.model")}
          </label>
          <ModelSelector
            value={settings.model}
            onChange={(model) => onUpdate({ model })}
            presets={MODEL_PRESETS}
          />
        </div>

        {/* Max tokens */}
        <div className="space-y-1.5">
          <label htmlFor="settings-max-tokens" className="text-xs font-medium text-muted-foreground">
            {t("chat.settings.max_tokens")}
          </label>
          <input
            id="settings-max-tokens"
            type="number"
            min={256}
            max={128000}
            step={256}
            value={maxTokensInput}
            onChange={(e) => {
              setMaxTokensInput(e.target.value);
              const v = parseInt(e.target.value, 10);
              if (!isNaN(v) && v >= 256 && v <= 128000) {
                onUpdate({ maxTokens: v });
              }
            }}
            onBlur={() => {
              const v = parseInt(maxTokensInput, 10);
              if (isNaN(v) || v < 256) {
                onUpdate({ maxTokens: 256 });
                setMaxTokensInput("256");
              } else if (v > 128000) {
                onUpdate({ maxTokens: 128000 });
                setMaxTokensInput("128000");
              }
            }}
            className={`w-full rounded-md border bg-background px-2.5 py-1.5 text-sm text-foreground focus:outline-none focus:ring-1 focus:ring-ring min-h-[44px] lg:min-h-0 ${
              maxTokensOutOfRange ? "border-red-500" : "border-border"
            }`}
          />
        </div>

        {/* Temperature */}
        <div className="space-y-1.5">
          <div className="flex items-center justify-between">
            <label htmlFor="settings-temperature" className="text-xs font-medium text-muted-foreground">
              {t("chat.settings.temperature")}
            </label>
            <span className="text-xs tabular-nums text-muted-foreground">
              {settings.temperature.toFixed(1)}
            </span>
          </div>
          <input
            id="settings-temperature"
            type="range"
            aria-label={t("chat.settings.temperature")}
            min={0}
            max={2}
            step={0.1}
            value={settings.temperature}
            onChange={(e) => onUpdate({ temperature: parseFloat(e.target.value) })}
            className="w-full min-h-[44px] accent-primary lg:min-h-0"
          />
          <div className="flex justify-between text-[10px] text-muted-foreground/60">
            <span>0</span>
            <span>1</span>
            <span>2</span>
          </div>
        </div>

        {/* System prompt */}
        <div className="space-y-1.5 sm:col-span-2">
          <label htmlFor="settings-system-prompt" className="text-xs font-medium text-muted-foreground">
            {t("chat.settings.system_prompt")}
          </label>
          <textarea
            id="settings-system-prompt"
            value={settings.systemPrompt}
            onChange={(e) => onUpdate({ systemPrompt: e.target.value })}
            placeholder={t("chat.settings.system_prompt_placeholder")}
            rows={3}
            className="w-full resize-none rounded-md border border-border bg-background px-2.5 py-1.5 text-sm text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-ring"
          />
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// ModelSelector — searchable combobox for model selection
// ---------------------------------------------------------------------------

interface ModelSelectorProps {
  value: string;
  onChange: (value: string) => void;
  presets: Array<{ value: string; label: string }>;
}

function ModelSelector({ value, onChange, presets }: ModelSelectorProps) {
  const t = useT();
  const [isOpen, setIsOpen] = useState(false);
  const [search, setSearch] = useState("");
  const containerRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const selectedPreset = presets.find((p) => p.value === value);
  const isCustom = value && !selectedPreset;

  const filteredPresets = useMemo(() => {
    if (!search) return presets;
    const lower = search.toLowerCase();
    return presets.filter(
      (p) => p.label.toLowerCase().includes(lower) || p.value.toLowerCase().includes(lower)
    );
  }, [presets, search]);

  // Close on outside click
  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setIsOpen(false);
        setSearch("");
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const handleSelect = (presetValue: string) => {
    onChange(presetValue);
    setIsOpen(false);
    setSearch("");
  };

  return (
    <div ref={containerRef} className="relative">
      {/* Trigger button */}
      <button
        type="button"
        onClick={() => {
          setIsOpen(!isOpen);
          setTimeout(() => inputRef.current?.focus(), 0);
        }}
        className="flex w-full min-h-[44px] items-center justify-between rounded-md border border-border bg-background px-2.5 py-1.5 text-sm text-foreground hover:bg-muted/50 transition-colors focus:outline-none focus:ring-1 focus:ring-ring lg:min-h-0"
      >
        <span className="truncate">
          {selectedPreset ? selectedPreset.label : isCustom ? value : t("chat.settings.select_model")}
        </span>
        <ChevronDown className={`h-4 w-4 shrink-0 text-muted-foreground transition-transform ${isOpen ? "rotate-180" : ""}`} />
      </button>

      {/* Dropdown */}
      {isOpen && (
        <div className="absolute z-50 mt-1 w-full rounded-md border border-border bg-background shadow-lg">
          {/* Search input */}
          <div className="flex items-center gap-2 border-b border-border px-3 py-2">
            <Search className="h-4 w-4 shrink-0 text-muted-foreground" />
            <input
              ref={inputRef}
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t("chat.settings.search_model")}
              aria-label={t("chat.settings.search_model")}
              className="min-h-[44px] flex-1 bg-transparent text-sm text-foreground placeholder:text-muted-foreground focus:outline-none lg:min-h-0"
            />
          </div>

          {/* Options */}
          <div className="max-h-[200px] overflow-y-auto py-1">
            {filteredPresets.length === 0 && (
              <div className="px-3 py-2 text-xs text-muted-foreground">
                {t("chat.settings.no_models_found")}
              </div>
            )}
            {filteredPresets.map((preset) => (
              <button
                key={preset.value}
                type="button"
                onClick={() => handleSelect(preset.value)}
                className="flex min-h-[44px] w-full items-center gap-2 px-3 py-2 text-sm text-foreground hover:bg-muted/50 transition-colors lg:min-h-0"
              >
                <Check className={`h-4 w-4 shrink-0 ${value === preset.value ? "opacity-100" : "opacity-0"}`} />
                <span className="truncate">{preset.label}</span>
                {preset.value && (
                  <span className="ml-auto text-xs text-muted-foreground">{preset.value}</span>
                )}
              </button>
            ))}
          </div>

          {/* Custom model input */}
          <div className="border-t border-border px-3 py-2">
            <input
              type="text"
              value={isCustom ? value : ""}
              onChange={(e) => onChange(e.target.value)}
              placeholder={t("chat.settings.custom_model_placeholder")}
              className="w-full min-h-[44px] bg-transparent text-sm text-foreground placeholder:text-muted-foreground focus:outline-none lg:min-h-0"
            />
          </div>
        </div>
      )}
    </div>
  );
}
