/** Maximum number of nodes rendered in the graph canvas for readability. */
export const MAX_VISIBLE_NODES = 50;

/** Stroke colours per relation type for edges and legend swatches. */
export const RELATION_COLORS: Record<string, string> = {
  RELATED_TO: "#6b7280",
  IMPLIES: "#3b82f6",
  CONTRADICTS: "#ef4444",
};

/** Stroke dash arrays per relation type for visual distinction. */
export const RELATION_DASH: Record<string, string> = {
  RELATED_TO: "none",
  IMPLIES: "8,4",
  CONTRADICTS: "3,3",
};

/** All known relation types for filter UI. */
export const ALL_RELATION_TYPES = ["RELATED_TO", "IMPLIES", "CONTRADICTS"];

/** Zoom level below which edge labels are hidden. */
export const EDGE_LABEL_MIN_ZOOM = 0.4;

export interface ClaimNodeData extends Record<string, unknown> {
  entity_key: string;
  content: string;
  clusterBg?: string;
  clusterBorder?: string;
  entityPrefix?: string;
  isSelected?: boolean;
}

export interface ClaimEdgeData extends Record<string, unknown> {
  relationType: string;
  confidence: number;
  curvature?: number;
}
