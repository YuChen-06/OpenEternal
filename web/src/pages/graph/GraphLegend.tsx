import { useT } from "@/lib/i18n";
import { Card, CardContent } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { RELATION_COLORS, RELATION_DASH } from "./graph-constants";

interface GraphLegendProps {
  showEdgeLabels: boolean;
  onToggleLabels: () => void;
}

export function GraphLegend({ showEdgeLabels, onToggleLabels }: GraphLegendProps) {
  const t = useT();

  return (
    <Card>
      <CardContent className="pt-4 text-xs space-y-2">
        <p className="font-medium text-foreground">{t("graph.legend")}</p>
        {Object.entries(RELATION_COLORS).map(([type, color]) => (
          <div key={type} className="flex items-center gap-2">
            <svg width="20" height="4" className="shrink-0">
              <line
                x1="0"
                y1="2"
                x2="20"
                y2="2"
                stroke={color}
                strokeWidth="1.5"
                strokeDasharray={RELATION_DASH[type] === "none" ? undefined : RELATION_DASH[type]}
              />
            </svg>
            <span className="text-muted-foreground">{type}</span>
          </div>
        ))}
        <div className="border-t border-border pt-2 mt-2">
          <div className="flex items-center justify-between">
            <Label className="text-xs font-medium">{t("graph.edge_labels")}</Label>
            <button
              type="button"
              role="switch"
              aria-checked={showEdgeLabels}
              aria-label={t("graph.edge_labels_toggle")}
              onClick={onToggleLabels}
              className={`relative inline-flex h-5 w-9 items-center rounded-full transition-colors ${
                showEdgeLabels ? "bg-blue-600" : "bg-gray-200 dark:bg-gray-700"
              }`}
            >
              <span className={`inline-block h-3.5 w-3.5 transform rounded-full bg-white transition-transform ${
                showEdgeLabels ? "translate-x-4.5" : "translate-x-0.5"
              }`} />
            </button>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
