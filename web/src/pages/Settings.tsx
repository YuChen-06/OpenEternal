import { useState, useEffect, useCallback, memo } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useT, useLocale } from "@/lib/i18n";
import type { LLMProviderConfig, LLMSettings, DreamSettings } from "@/lib/types";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { NumberInput } from "@/components/ui/number-input";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Separator } from "@/components/ui/separator";
import { toast } from "sonner";
import { Settings as SettingsIcon, Cpu, Database, FolderOpen, Activity, HardDrive } from "lucide-react";
import { DoctorHealthPanel } from "@/components/DoctorHealthPanel";
import ErrorBanner from "@/components/ErrorBanner";
import Spinner from "@/components/Spinner";

export default function Settings() {
  const t = useT();
  const queryClient = useQueryClient();

  const { data: llmSettings, isLoading: llmLoading, isError: llmError } = useQuery({
    queryKey: ["settings", "llm"],
    queryFn: () => api.getLLMSettings(),
  });

  const { data: dreamSettings, isLoading: dreamLoading, isError: dreamError } = useQuery({
    queryKey: ["settings", "dream"],
    queryFn: () => api.getDreamSettings(),
  });

  const updateLLMMutation = useMutation({
    mutationFn: (body: LLMSettings) => api.updateLLMSettings(body),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["settings", "llm"] });
      toast.success(t("settings.toast.llm_saved"));
    },
    onError: (err: Error) => {
      toast.error(t("settings.toast.save_failed", { msg: err.message }));
    },
  });

  const updateDreamMutation = useMutation({
    mutationFn: (body: DreamSettings) => api.updateDreamSettings(body),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["settings", "dream"] });
      toast.success(t("settings.toast.dream_saved"));
    },
    onError: (err: Error) => {
      toast.error(t("settings.toast.save_failed", { msg: err.message }));
    },
  });

  if (llmLoading || dreamLoading) {
    return (
      <div className="mx-auto max-w-2xl space-y-6">
        <div className="flex items-center gap-2">
          <SettingsIcon className="h-5 w-5" />
          <h2 className="text-2xl font-bold tracking-tight">{t("settings.title")}</h2>
        </div>
        <div className="flex items-center justify-center py-16">
          <Spinner size="sm" />
        </div>
      </div>
    );
  }

  if (llmError || dreamError) {
    return (
      <div className="mx-auto max-w-2xl space-y-6">
        <div className="flex items-center gap-2">
          <SettingsIcon className="h-5 w-5" />
          <h2 className="text-2xl font-bold tracking-tight">{t("settings.title")}</h2>
        </div>
        <ErrorBanner message={t("settings.error.load")} />
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <div className="flex items-center gap-2">
        <SettingsIcon className="h-5 w-5" />
        <h2 className="text-2xl font-bold tracking-tight">{t("settings.title")}</h2>
      </div>

      <LLMSettingsCard
        settings={llmSettings ?? { default_provider: "ollama", providers: {} }}
        onSave={(body) => updateLLMMutation.mutate(body)}
        saving={updateLLMMutation.isPending}
      />

      <DreamSettingsCard
        settings={dreamSettings}
        onSave={(body) => updateDreamMutation.mutate(body)}
        saving={updateDreamMutation.isPending}
      />

      <DoctorHealthPanel />

      <DataDirCard />

      <SystemInfoCard />

      <LanguageCard />

      <TomlViewerCard />
    </div>
  );
}

const LLMSettingsCard = memo(function LLMSettingsCard({
  settings,
  onSave,
  saving,
}: {
  settings: LLMSettings;
  onSave: (body: LLMSettings) => void;
  saving: boolean;
}) {
  const t = useT();
  const [defaultProvider, setDefaultProvider] = useState(settings.default_provider);
  const [providers, setProviders] = useState(settings.providers);
  const [selectedProvider, setSelectedProvider] = useState(
    Object.keys(settings.providers)[0] ?? "",
  );

  useEffect(() => {
    if (settings) {
      setDefaultProvider(settings.default_provider);
      setProviders(settings.providers);
      setSelectedProvider(settings.default_provider);
    }
  }, [settings]);

  const isTestProvider = defaultProvider === "test_provider";

  function updateProvider(name: string, field: keyof LLMProviderConfig, value: string | number | null) {
    setProviders((prev) => ({
      ...prev,
      [name]: { ...prev[name], [field]: value },
    }));
  }

  function handleSave() {
    onSave({ default_provider: defaultProvider, providers });
  }

  function handleResetToDefaults() {
    const defaults: LLMSettings = {
      default_provider: "ollama",
      providers: {
        ollama: {
          base_url: "http://localhost:11434",
          model: "llama3",
          api_key: null,
          temperature: 0.7,
          extra_body: null,
        },
      },
    };
    setDefaultProvider(defaults.default_provider);
    setProviders(defaults.providers);
    setSelectedProvider("ollama");
    onSave(defaults);
  }

  const currentProvider = providers[selectedProvider];

  return (
    <Card>
      <CardHeader>
        <div className="flex min-w-0 flex-col items-start gap-2 sm:flex-row sm:items-center sm:justify-between">
          <div className="min-w-0">
            <CardTitle>{t("settings.llm.title")}</CardTitle>
            <CardDescription>{t("settings.llm.desc")}</CardDescription>
          </div>
          <Badge variant="secondary" className="shrink-0">
            {t("settings.llm.providers_count", { count: Object.keys(providers).length })}
          </Badge>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        {isTestProvider && (
          <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-sm text-amber-700 dark:border-amber-400/30 dark:bg-amber-400/10 dark:text-amber-400">
            <p className="font-medium">{t("settings.llm.test_provider_warning")}</p>
            <Button
              variant="outline"
              size="sm"
              className="mt-2"
              onClick={handleResetToDefaults}
            >
              {t("settings.llm.reset_defaults")}
            </Button>
          </div>
        )}

        <div className="space-y-2">
          <Label htmlFor="llm-provider">{t("settings.llm.provider")}</Label>
          <Select value={defaultProvider} onValueChange={(v) => { if (v) setDefaultProvider(v); }}>
            <SelectTrigger id="llm-provider">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {Object.keys(providers).map((name) => (
                <SelectItem key={name} value={name}>
                  {name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <Separator />

        <div className="space-y-2">
          <Label id="llm-edit-provider-label">{t("settings.llm.edit_provider")}</Label>
          <div className="flex gap-2 flex-wrap">
            {Object.keys(providers).map((name) => (
              <Button
                key={name}
                variant={name === selectedProvider ? "default" : "outline"}
                size="sm"
                onClick={() => setSelectedProvider(name)}
              >
                {name}
              </Button>
            ))}
          </div>
        </div>

        {currentProvider && (
          <div className="space-y-3 rounded-lg border border-border p-4">
            <div className="space-y-2">
              <Label htmlFor="llm-base-url">{t("settings.llm.base_url")}</Label>
              <Input
                id="llm-base-url"
                value={currentProvider.base_url}
                onChange={(e) => updateProvider(selectedProvider, "base_url", e.target.value)}
                placeholder="https://api.deepseek.com"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="llm-model">{t("settings.llm.model")}</Label>
              <Input
                id="llm-model"
                value={currentProvider.model}
                onChange={(e) => updateProvider(selectedProvider, "model", e.target.value)}
                placeholder="deepseek-chat"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="llm-api-key">{t("settings.llm.api_key")}</Label>
              <Input
                id="llm-api-key"
                type="password"
                value={currentProvider.api_key ?? ""}
                onChange={(e) => updateProvider(selectedProvider, "api_key", e.target.value || null)}
                placeholder={t("settings.llm.api_key.placeholder")}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="llm-temperature">{t("settings.llm.temperature")}</Label>
              <NumberInput
                id="llm-temperature"
                min={0}
                max={2}
                step={0.1}
                value={currentProvider.temperature ?? 0.7}
                onChange={(v) => updateProvider(selectedProvider, "temperature", v)}
              />
            </div>
          </div>
        )}

        <div className="flex gap-2">
          <Button onClick={handleSave} disabled={saving} className="flex-1 min-h-[44px]" aria-label={t("settings.llm.save")}>
            {saving ? t("settings.llm.saving") : t("settings.llm.save")}
          </Button>
          <Button
            variant="outline"
            onClick={async () => {
              try {
                const result = await api.testLLMConnection(selectedProvider);
                if (result.success) {
                  toast.success(t("settings.llm.test_success", { provider: result.provider, model: result.model, latency: result.latency_ms ?? 0 }));
                } else {
                  toast.error(t("settings.llm.test_failed", { error: result.error ?? "Unknown error" }));
                }
              } catch (err) {
                toast.error(t("settings.llm.test_failed", { error: String(err) }));
              }
            }}
            className="min-h-[44px]"
          >
            {t("settings.llm.test_connection")}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
});

const DreamSettingsCard = memo(function DreamSettingsCard({
  settings,
  onSave,
  saving,
}: {
  settings: DreamSettings | undefined;
  onSave: (body: DreamSettings) => void;
  saving: boolean;
}) {
  const t = useT();
  const [form, setForm] = useState<DreamSettings>(
    settings ?? { trigger_mode: "manual", idle_minutes: 30, cron: "0 3 * * *", halflife_days: 180 }
  );

  useEffect(() => {
    if (settings) {
      setForm(settings);
    }
  }, [settings]);

  if (!settings) return null;

  function handleSave() {
    onSave(form);
  }

  return (
    <Card>
      <CardHeader>
        <div className="flex min-w-0 flex-col items-start gap-2 sm:flex-row sm:items-center sm:justify-between">
          <div className="min-w-0">
            <CardTitle>{t("settings.dream.title")}</CardTitle>
            <CardDescription>{t("settings.dream.desc")}</CardDescription>
          </div>
          <Badge variant="secondary" className="shrink-0">{form.trigger_mode}</Badge>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="space-y-2">
          <Label htmlFor="dream-trigger">{t("settings.dream.trigger")}</Label>
          <Select
            value={form.trigger_mode}
            onValueChange={(v) => { if (v) setForm((p) => ({ ...p, trigger_mode: v })); }}
          >
            <SelectTrigger id="dream-trigger">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="manual">{t("settings.dream.manual")}</SelectItem>
              <SelectItem value="auto">{t("settings.dream.auto")}</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div className="space-y-2">
            <Label htmlFor="dream-idle">{t("settings.dream.idle")}</Label>
            <NumberInput
              id="dream-idle"
              min={1}
              max={1440}
              step={1}
              value={form.idle_minutes}
              onChange={(v) => setForm((p) => ({ ...p, idle_minutes: v }))}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="dream-halflife">{t("settings.dream.halflife")}</Label>
            <NumberInput
              id="dream-halflife"
              min={1}
              max={3650}
              step={1}
              value={form.halflife_days}
              onChange={(v) => setForm((p) => ({ ...p, halflife_days: v }))}
            />
          </div>
        </div>

        <div className="space-y-2">
          <Label htmlFor="dream-cron">{t("settings.dream.cron")}</Label>
          <Input
            id="dream-cron"
            value={form.cron}
            onChange={(e) => setForm((p) => ({ ...p, cron: e.target.value }))}
            placeholder="0 3 * * *"
          />
          <p className="text-xs text-muted-foreground">
            {t("settings.dream.cron_hint", { cron: form.cron })}
          </p>
        </div>

        <Button onClick={handleSave} disabled={saving} className="w-full min-h-[44px]" aria-label={t("settings.dream.save")}>
          {saving ? t("settings.dream.saving") : t("settings.dream.save")}
        </Button>
      </CardContent>
    </Card>
  );
});

const SystemInfoCard = memo(function SystemInfoCard() {
  const t = useT();
  const { data: health, isLoading } = useQuery({
    queryKey: ["health"],
    queryFn: () => api.health(),
    refetchInterval: 30_000,
  });
  const { data: dirInfo } = useQuery({
    queryKey: ["settings", "data-dir"],
    queryFn: () => api.getDataDir(),
  });

  const isOk = health?.status === "ok";
  const dbOk = health?.database === true;

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("settings.system.title")}</CardTitle>
        <CardDescription>{t("settings.system.desc")}</CardDescription>
      </CardHeader>
      <CardContent>
        <div className="grid grid-cols-1 gap-4 text-sm sm:grid-cols-2">
          <div className="flex min-w-0 items-center gap-2">
            <Database className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
            <div className="min-w-0">
              <p className="text-muted-foreground">{t("settings.system.db")}</p>
              <p className={`font-medium ${dbOk ? "" : "text-destructive"}`}>
                {dbOk ? t("settings.system.db.ok") : t("settings.system.db.fail")}
              </p>
            </div>
          </div>
          <div className="flex min-w-0 items-center gap-2">
            <FolderOpen className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
            <div className="min-w-0">
              <p className="text-muted-foreground">{t("settings.system.data_dir")}</p>
              <p className="font-medium font-mono text-xs break-all sm:truncate" title={dirInfo?.data_dir ?? ".openeternal/"}>
                {dirInfo?.data_dir ?? ".openeternal/"}
              </p>
            </div>
          </div>
          <div className="flex min-w-0 items-center gap-2">
            <Cpu className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
            <div className="min-w-0">
              <p className="text-muted-foreground">{t("settings.system.version")}</p>
              <p className="font-medium">
                {isLoading ? "..." : (health?.version ?? "Unknown")}
              </p>
            </div>
          </div>
          <div className="flex min-w-0 items-center gap-2">
            <Activity className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
            <div className="min-w-0">
              <p className="text-muted-foreground">{t("settings.system.status")}</p>
              <p className={`font-medium ${isOk ? "text-green-600 dark:text-green-400" : "text-destructive"}`}>
                {isLoading ? t("layout.backend.checking") : (isOk ? t("settings.system.status.ok") : t("settings.system.status.fail"))}
              </p>
            </div>
          </div>
        </div>
      </CardContent>
    </Card>
  );
});

const LanguageCard = memo(function LanguageCard() {
  const t = useT();
  const { locale: currentLocale, setLocale } = useLocale();

  const handleChange = useCallback((lang: string | null) => {
    if (lang !== "zh" && lang !== "en") return;
    setLocale(lang);
  }, [setLocale]);

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("settings.language")}</CardTitle>
      </CardHeader>
      <CardContent>
        <div className="flex items-center gap-4">
          <Select value={currentLocale} onValueChange={handleChange}>
            <SelectTrigger className="w-[180px]" aria-label={t("settings.language")}>
              <SelectValue placeholder={t("settings.language")}>
                {(value) => value === "zh" ? "中文" : "English"}
              </SelectValue>
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="zh">中文</SelectItem>
              <SelectItem value="en">English</SelectItem>
            </SelectContent>
          </Select>
        </div>
      </CardContent>
    </Card>
  );
});

const DataDirCard = memo(function DataDirCard() {
  const t = useT();
  const [opening, setOpening] = useState(false);
  const { data: dirInfo, isLoading } = useQuery({
    queryKey: ["settings", "data-dir"],
    queryFn: () => api.getDataDir(),
  });

  async function handleOpenDir(subdir?: string) {
    if (!dirInfo) return;
    setOpening(true);
    try {
      const path = subdir ? `${subdir}` : "";
      await api.openFile(path);
    } catch {
      toast.error(t("settings.toast.open_failed"));
    } finally {
      setOpening(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <div className="flex min-w-0 flex-col items-start gap-2 sm:flex-row sm:items-center sm:justify-between">
          <div className="min-w-0">
            <CardTitle>{t("settings.folders.title")}</CardTitle>
            <CardDescription>{t("settings.folders.desc")}</CardDescription>
          </div>
          <HardDrive className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
        </div>
      </CardHeader>
      <CardContent>
        {isLoading ? (
          <div className="flex items-center gap-2 py-4 text-sm text-muted-foreground">
            <Spinner size="sm" />
            {t("settings.toml.loading")}
          </div>
        ) : dirInfo ? (
          <div className="space-y-3">
            <div className="rounded-lg border border-border p-3">
              <div className="flex min-w-0 items-start justify-between gap-3">
                <div className="min-w-0 flex-1">
                  <p className="text-xs font-medium text-muted-foreground">{t("settings.folders.data_dir")}</p>
                  <p data-testid="settings-data-dir-path" className="font-mono text-sm break-all">{dirInfo.data_dir}</p>
                </div>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => handleOpenDir()}
                  disabled={opening}
                  className="min-h-[44px] min-w-[44px] shrink-0"
                  aria-label={t("settings.toml.open")}
                >
                  <FolderOpen className="h-4 w-4" />
                </Button>
              </div>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="rounded-lg border border-border p-3">
                <p className="text-xs font-medium text-muted-foreground">{t("settings.folders.uploads")}</p>
                <p className="font-mono text-xs">{dirInfo.uploads_dir}</p>
                <Badge variant={dirInfo.uploads_exists ? "secondary" : "outline"} className="mt-1">
                  {dirInfo.uploads_exists ? t("settings.folders.exists") : t("settings.folders.missing")}
                </Badge>
              </div>
              <div className="rounded-lg border border-border p-3">
                <p className="text-xs font-medium text-muted-foreground">{t("settings.folders.exports")}</p>
                <p className="font-mono text-xs">{dirInfo.exports_dir}</p>
                <Badge variant={dirInfo.exports_exists ? "secondary" : "outline"} className="mt-1">
                  {dirInfo.exports_exists ? t("settings.folders.exists") : t("settings.folders.missing")}
                </Badge>
              </div>
            </div>
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
});

const TomlViewerCard = memo(function TomlViewerCard() {
  const t = useT();
  const queryClient = useQueryClient();
  const { data, isLoading, isError, error } = useQuery({
    queryKey: ["settings", "toml"],
    queryFn: () => api.getRawToml(),
  });

  const [content, setContent] = useState("");
  const [copied, setCopied] = useState(false);
  const [opening, setOpening] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (data?.content != null) setContent(data.content);
  }, [data]);

  function handleCopy() {
    if (data?.path) {
      navigator.clipboard.writeText(data.path);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  }

  async function handleOpen() {
    if (!data?.path) return;
    setOpening(true);
    try {
      await api.openFile(data.path);
    } catch {
      toast.error(t("settings.toast.open_failed"));
    } finally {
      setOpening(false);
    }
  }

  async function handleSave() {
    setSaving(true);
    try {
      await api.updateRawToml(content);
      queryClient.invalidateQueries({ queryKey: ["settings", "toml"] });
      queryClient.invalidateQueries({ queryKey: ["settings", "llm"] });
      queryClient.invalidateQueries({ queryKey: ["settings", "dream"] });
      toast.success(t("settings.toast.toml_saved"));
    } catch {
      toast.error(t("settings.toast.toml_save_failed"));
    } finally {
      setSaving(false);
    }
  }

  const isDirty = content !== (data?.content ?? "");

  function handleResetToDefaults() {
    const defaultToml = `[llm]
default_provider = "ollama"

[llm.providers.ollama]
base_url = "http://localhost:11434"
model = "llama3"
temperature = 0.7

[dream]
trigger_mode = "manual"
idle_minutes = 30
cron = "0 3 * * *"
halflife_days = 180
`;
    setContent(defaultToml);
  }

  return (
    <Card>
      <CardHeader>
        <div className="flex min-w-0 flex-col items-start gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="min-w-0">
            <CardTitle>{t("settings.toml.title")}</CardTitle>
            <CardDescription>{t("settings.toml.desc")}</CardDescription>
          </div>
          <div data-testid="settings-toml-actions" className="flex w-full flex-wrap gap-2 sm:w-auto">
            <Button variant="outline" size="sm" className="min-h-[44px] sm:min-h-0" onClick={handleResetToDefaults}>
              {t("settings.toml.reset_defaults")}
            </Button>
            <Button variant="outline" size="sm" className="min-h-[44px] sm:min-h-0" onClick={handleCopy} disabled={!data?.path}>
              {copied ? t("settings.toml.copied") : t("settings.toml.copy")}
            </Button>
            <Button variant="outline" size="sm" className="min-h-[44px] sm:min-h-0" onClick={handleOpen} disabled={!data?.path || opening}>
              {opening ? t("settings.toml.opening") : t("settings.toml.open")}
            </Button>
            <Button size="sm" className="min-h-[44px] sm:min-h-0" onClick={handleSave} disabled={!isDirty || saving}>
              {saving ? t("settings.toml.saving") : t("settings.toml.save")}
            </Button>
          </div>
        </div>
      </CardHeader>
      <CardContent>
        {isLoading ? (
          <div className="flex items-center gap-2 text-sm text-muted-foreground py-8">
            <Spinner size="sm" />
            {t("settings.toml.loading")}
          </div>
        ) : isError ? (
          <div className="rounded-lg border border-destructive/50 bg-destructive/5 p-4 text-sm text-destructive">
            <p className="font-medium">{t("settings.toml.load_error")}</p>
            <p className="mt-1 text-xs opacity-80">
              {error instanceof Error ? error.message : ""}
            </p>
          </div>
        ) : (
          <>
            {data?.path && (
              <p className="mb-2 text-xs text-muted-foreground break-all">
                {t("settings.toml.path", { path: data.path })}
              </p>
            )}
            <textarea
              id="toml-editor"
              value={content}
              onChange={(e) => setContent(e.target.value)}
              className="min-h-[300px] w-full overflow-auto rounded-lg border border-border bg-muted p-4 font-mono text-xs text-foreground outline-none focus:border-ring scrollbar-thin-styled"
              spellCheck={false}
              placeholder={t("settings.toml.empty_hint")}
              aria-label={t("settings.toml.title")}
            />
            {content === "" && !isDirty && (
              <p className="mt-2 text-xs text-amber-700 dark:text-amber-400">
                {t("settings.toml.empty_warning")}
              </p>
            )}
            <p className="mt-2 text-xs text-muted-foreground">
              {t("settings.toml.hint")}
            </p>
          </>
        )}
      </CardContent>
    </Card>
  );
});
