import { useEffect, useState } from "react";
import { AlertCircle, AlertTriangle, WifiOff, Clock, ShieldAlert, X } from "lucide-react";
import { cn } from "@/lib/utils";
import { useT } from "@/lib/i18n";
import type { StreamError } from "@/hooks/useChatStream";

interface ErrorBannerProps {
  message: string | StreamError;
  retry?: () => void;
  onDismiss?: () => void;
  className?: string;
}

function getErrorIcon(code?: string) {
  switch (code) {
    case "rate_limit":
      return Clock;
    case "timeout":
      return Clock;
    case "network":
      return WifiOff;
    case "auth":
      return ShieldAlert;
    default:
      return AlertCircle;
  }
}

export default function ErrorBanner({ message, retry, onDismiss, className }: ErrorBannerProps) {
  const t = useT();
  const isStructured = typeof message === "object" && message !== null && "code" in message;
  const error = isStructured ? (message as StreamError) : null;
  const displayMessage = error ? error.message : (message as string);
  const Icon = getErrorIcon(error?.code);
  const [countdown, setCountdown] = useState<number | null>(null);

  // Countdown timer for rate limit retries
  useEffect(() => {
    if (error?.code === "rate_limit" && error?.retryAfter && retry) {
      setCountdown(error.retryAfter);
      const interval = setInterval(() => {
        setCountdown((prev) => {
          if (prev === null || prev <= 1) {
            clearInterval(interval);
            return null;
          }
          return prev - 1;
        });
      }, 1000);
      return () => clearInterval(interval);
    }
  }, [error?.code, error?.retryAfter, retry]);

  return (
    <div
      className={cn(
        "flex items-start gap-3 rounded-lg border border-red-600/20 bg-red-600/10 p-4 text-sm",
        "dark:border-red-400/20 dark:bg-red-400/10",
        className,
      )}
      role="alert"
    >
      <Icon className="mt-0.5 h-5 w-5 shrink-0 text-red-700 dark:text-red-400" />
      <div className="flex-1 min-w-0">
        <p className="text-red-800 dark:text-red-200">{displayMessage}</p>
        {error?.code === "rate_limit" && (
          <p className="mt-1 text-xs text-red-600 dark:text-red-400">
            {t("error.rate_limit_hint")}
          </p>
        )}
        {retry && error?.retryable !== false && (
          <button
            type="button"
            onClick={retry}
            disabled={countdown !== null && countdown > 0}
            className={cn(
              "mt-2 text-xs font-medium underline underline-offset-2",
              "text-red-700 hover:text-red-900 dark:text-red-300 dark:hover:text-red-100",
              "disabled:opacity-50 disabled:cursor-not-allowed",
            )}
            aria-label={t("error.retry_aria_label")}
          >
            {countdown !== null && countdown > 0
              ? `${t("error.retry")} (${countdown}s)`
              : t("error.retry")}
          </button>
        )}
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          className="shrink-0 rounded-md p-1 text-red-600 transition-colors hover:bg-red-100 dark:text-red-400 dark:hover:bg-red-800/30"
          aria-label={t("error.dismiss")}
        >
          <X className="h-4 w-4" />
        </button>
      )}
    </div>
  );
}
