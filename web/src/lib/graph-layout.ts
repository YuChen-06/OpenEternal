import dagre from "dagre";
import type { Node, Edge } from "@xyflow/react";

const NODE_WIDTH = 280;
const NODE_HEIGHT = 80;

/** Collision radius — extra padding around each node to prevent overlap. */
const COLLISION_RADIUS = 40;

/** Extract namespace prefix from entity_key for clustering. */
function getEntityPrefix(entityKey: string): string {
  const colon = entityKey.indexOf(":");
  if (colon === -1) return entityKey;
  return entityKey.slice(0, colon);
}

/** Color palette for entity prefix clusters (MiroFish-inspired hex colors). */
const CLUSTER_PALETTE = [
  { bg: "#FF6B3515", border: "#FF6B35" },  // orange
  { bg: "#004E8915", border: "#004E89" },  // navy
  { bg: "#7B2D8E15", border: "#7B2D8E" },  // purple
  { bg: "#1A936F15", border: "#1A936F" },  // teal
  { bg: "#C5283D15", border: "#C5283D" },  // red
  { bg: "#E9724C15", border: "#E9724C" },  // coral
  { bg: "#3498DB15", border: "#3498DB" },  // blue
  { bg: "#9B59B615", border: "#9B59B6" },  // violet
];

const prefixColorMap = new Map<string, { bg: string; border: string }>();
let colorIdx = 0;

export function getClusterColors(entityKey: string): { bg: string; border: string } {
  const prefix = getEntityPrefix(entityKey);
  if (!prefixColorMap.has(prefix)) {
    prefixColorMap.set(prefix, CLUSTER_PALETTE[colorIdx % CLUSTER_PALETTE.length]);
    colorIdx++;
  }
  return prefixColorMap.get(prefix)!;
}

export function getLayoutedElements(
  nodes: Node[],
  edges: Edge[],
): { nodes: Node[]; edges: Edge[] } {
  const nodeCount = nodes.length;

  // Adaptive layout parameters — wider spacing for large graphs
  const isLarge = nodeCount > 30;

  // Always use TB for large graphs for better vertical spread
  const rankdir: "LR" | "TB" = isLarge ? "TB" : "LR";

  // Progressive spacing: more nodes = more room
  const SPACING_TIERS = [
    { min: 100, nodesep: 150, ranksep: 400 },
    { min: 50, nodesep: 120, ranksep: 300 },
    { min: 30, nodesep: 100, ranksep: 220 },
    { min: 0, nodesep: 80, ranksep: 150 },
  ] as const;
  const tier = SPACING_TIERS.find((t) => nodeCount > t.min)!;
  const { nodesep, ranksep } = tier;

  const g = new dagre.graphlib.Graph();
  g.setDefaultEdgeLabel(() => ({}));
  g.setGraph({ rankdir, nodesep, ranksep, marginx: 40, marginy: 40 });

  nodes.forEach((node) => {
    g.setNode(node.id, {
      width: NODE_WIDTH + COLLISION_RADIUS * 2,
      height: NODE_HEIGHT + COLLISION_RADIUS,
    });
  });
  edges.forEach((edge) => {
    g.setEdge(edge.source, edge.target);
  });

  dagre.layout(g);

  const layoutedNodes = nodes.map((node) => {
    const pos = g.node(node.id);
    return {
      ...node,
      position: {
        x: pos.x - NODE_WIDTH / 2,
        y: pos.y - NODE_HEIGHT / 2,
      },
    };
  });

  return { nodes: layoutedNodes, edges };
}

/**
 * Limit visible nodes to top N by confidence (from edgeConfidenceMap),
 * keeping edges between visible nodes only.
 */
export function limitVisibleNodes(
  rawNodes: Node[],
  edges: Edge[],
  maxNodes: number,
  edgeConfidenceMap: Map<string, number>,
): { nodes: Node[]; edges: Edge[] } {
  if (rawNodes.length <= maxNodes) {
    return { nodes: rawNodes, edges };
  }

  // Score each node by its max connected edge confidence
  const nodeScores = new Map<string, number>();
  for (const e of edges) {
    const conf = edgeConfidenceMap.get(e.id) ?? 0;
    if (conf > (nodeScores.get(e.source) ?? 0)) nodeScores.set(e.source, conf);
    if (conf > (nodeScores.get(e.target) ?? 0)) nodeScores.set(e.target, conf);
  }

  const scored = rawNodes.map((n) => ({
    node: n,
    score: nodeScores.get(n.id) ?? 0,
  }));

  // Sort by confidence descending, take top N
  scored.sort((a, b) => b.score - a.score);
  const keepIds = new Set(scored.slice(0, maxNodes).map((s) => s.node.id));
  const visibleNodes = scored.slice(0, maxNodes).map((s) => s.node);

  // Only keep edges where both endpoints are visible
  const visibleEdges = edges.filter((e) => keepIds.has(e.source) && keepIds.has(e.target));

  return { nodes: visibleNodes, edges: visibleEdges };
}

/**
 * Compute edge curvatures for multi-edge pairs.
 * Returns a Map<edgeId, curvature> where curvature is 0 for single edges
 * and spread using quadratic Bezier for overlapping pairs.
 */
export function getEdgeCurvatures(edges: Edge[]): Map<string, number> {
  const pairCounts = new Map<string, number>();
  const pairIndex = new Map<string, number>();
  const curvatures = new Map<string, number>();

  // Count edges per source-target pair
  for (const e of edges) {
    const key = [e.source, e.target].sort().join("::");
    pairCounts.set(key, (pairCounts.get(key) ?? 0) + 1);
  }

  // Assign curvature per edge
  for (const e of edges) {
    const key = [e.source, e.target].sort().join("::");
    const total = pairCounts.get(key)!;
    if (total <= 1) {
      curvatures.set(e.id, 0);
      continue;
    }
    const idx = pairIndex.get(key) ?? 0;
    pairIndex.set(key, idx + 1);
    // Spread edges: curvatureRange grows with edge count, capped at 1.2
    const curvatureRange = Math.min(1.2, 0.6 + total * 0.15);
    const c = ((idx / (total - 1)) - 0.5) * curvatureRange * 2;
    curvatures.set(e.id, c);
  }
  return curvatures;
}
