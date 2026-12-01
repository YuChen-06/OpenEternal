import React from "react";
import { Link } from "react-router-dom";
import { useT } from "@/lib/i18n";
import type { TranslationKey } from "@/lib/i18n";
import Spinner from "@/components/Spinner";
import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card";
import { ArrowRight } from "lucide-react";
import type { LucideIcon } from "lucide-react";

/** Pipeline stage definition */
export interface PipelineStage {
  id: string;
  titleKey: TranslationKey;
  icon: LucideIcon;
  route: string;
  color: string;
  bgColor: string;
  borderColor: string;
  ctaKey: TranslationKey;
  emptyHintKey: TranslationKey;
}

interface PipelineStageCardProps {
  stage: PipelineStage;
  count: number | null;
  subtext?: string;
  isLoading: boolean;
  isLast: boolean;
}

function PipelineStageCard({
  stage,
  count,
  subtext,
  isLoading,
  isLast,
}: PipelineStageCardProps) {
  const t = useT();
  const Icon = stage.icon;

  return (
    <div className="flex items-stretch gap-0">
      <Card className={`flex-1 ${stage.bgColor} border ${stage.borderColor}`}>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Icon className={`h-4 w-4 ${stage.color}`} />
            <CardTitle className="text-sm">{t(stage.titleKey)}</CardTitle>
          </div>
        </CardHeader>
        <CardContent>
          {isLoading ? (
            <div className="flex h-8 items-center">
              <Spinner size="sm" />
            </div>
          ) : count !== null ? (
            <p className="text-2xl font-bold text-foreground">{count.toLocaleString()}</p>
          ) : (
            <p className="text-2xl font-bold text-muted-foreground">--</p>
          )}
          {subtext && (
            <p className="mt-1 text-xs text-muted-foreground">{subtext}</p>
          )}
          {count === 0 && !isLoading && (
            <p className="mt-2 text-xs text-muted-foreground/70">{t(stage.emptyHintKey)}</p>
          )}
        </CardContent>
        <div className="px-4 pb-3">
          <Link
            to={stage.route}
            className={`inline-flex items-center gap-1 text-xs font-medium ${stage.color} hover:underline`}
          >
            {t(stage.ctaKey)} <ArrowRight className="h-3 w-3" />
          </Link>
        </div>
      </Card>
      {!isLast && (
        <div className="hidden sm:flex items-center px-1">
          <ArrowRight className="h-4 w-4 text-muted-foreground/40" />
        </div>
      )}
    </div>
  );
}

export default React.memo(PipelineStageCard);
