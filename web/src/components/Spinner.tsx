import { cn } from "@/lib/utils";
import { useT } from "@/lib/i18n";

interface SpinnerProps {
  className?: string;
  size?: "sm" | "md" | "lg";
}

const sizeClasses = {
  sm: "h-4 w-4",
  md: "h-6 w-6",
  lg: "h-8 w-8",
};

export default function Spinner({ className, size = "md" }: SpinnerProps) {
  const t = useT();
  return (
    <div className="flex items-center justify-center" role="status" aria-label={t("spinner.label")}>
      <div
        className={cn(
          "animate-spin rounded-full border-2 border-muted border-t-primary",
          sizeClasses[size],
          className,
        )}
      />
      <span className="sr-only">{t("spinner.sr")}</span>
    </div>
  );
}
