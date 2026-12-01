import React, { useState, useEffect, useRef, useCallback, useMemo } from "react";
import {
  ReactFlow,
  Background,
  MiniMap,
  useNodesState,
  useEdgesState,
  type Node,
  type Edge,
  type ReactFlowInstance,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { useT } from "@/lib/i18n";
import {
  getLayoutedElements,
  getClusterColors,
  limitVisibleNodes,
  getEdgeCurvatures,
} from "@/lib/graph-layout";
import type { GraphRelation, Claim } from "@/lib/types";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { X, ExternalLink, ZoomIn, ZoomOut, Maximize2, Network } from "lucide-react";
import EmptyState from "@/components/EmptyState";
import Spinner from "@/components/Spinner";
import { nodeTypes } from "./graph/nodes/ClaimNode";
import { edgeTypes } from "./graph/edges/CurvedEdge";
import {
  RELATION_COLORS,
  RELATION_DASH,
  MAX_VISIBLE_NODES,
  ALL_RELATION_TYPES,
  type ClaimNodeData,
  type ClaimEdgeData,
} from "./graph/graph-constants";
import { StatRow } from "./graph/GraphStatsPanel";
import { GraphLegend } from "./graph/GraphLegend";
import { GraphStatsPanel } from "./graph/GraphStatsPanel";


export default function Graph() {
  const t = useT();
  const navigate = useNavigate();
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedClaimId, setSelectedClaimId] = useState<string | null>(null);
  const [depth, setDepth] = useState(1);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [selectedEdgeId, setSelectedEdgeId] = useState<string | null>(null);
  const [detailNodeId, setDetailNodeId] = useState<string | null>(null);
  const [hiddenCount, setHiddenCount] = useState(0);
  const [totalNodeCount, setTotalNodeCount] = useState(0);
  const [relationFilter, setRelationFilter] = useState<Set<string>>(
    new Set(["RELATED_TO", "IMPLIES", "CONTRADICTS"])
  );
  const [minConfidence, setMinConfidence] = useState(0);
  const [showEdgeLabels, setShowEdgeLabels] = useState(true);

  const [nodes, setNodes, onNodesChange] = useNodesState([] as Node[]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([] as Edge[]);
  const flowInstance = useRef<ReactFlowInstance<Node, Edge> | null>(null);
  const hasInitialized = useRef(false);
  const lastQueryKey = useRef<string>("");

  const ZOOM_STEP = 1.15;
  const handleZoomIn = useCallback(() => {
    const inst = flowInstance.current;
    if (inst) inst.zoomTo(inst.getZoom() * ZOOM_STEP, { duration: 150 });
  }, []);
  const handleZoomOut = useCallback(() => {
    const inst = flowInstance.current;
    if (inst) inst.zoomTo(inst.getZoom() / ZOOM_STEP, { duration: 150 });
  }, []);
  const handleFitView = useCallback(() => flowInstance.current?.fitView({ padding: 0.2, duration: 300 }), []);

  // Search claims
  const { data: searchResults } = useQuery({
    queryKey: ["claimSearch", searchQuery],
    queryFn: () => api.listClaims({ limit: 10, entity_key: searchQuery || undefined }),
    enabled: searchQuery.length >= 2,
  });

  // Load graph neighbors
  const { data: graphData, isLoading: graphLoading } = useQuery({
    queryKey: ["graphNeighbors", selectedClaimId, depth],
    queryFn: () => api.graphNeighbors(selectedClaimId!, { depth }),
    enabled: !!selectedClaimId,
  });

  // Collect unique claim IDs from graph relations (memoized to prevent query key churn)
  const claimIds = useMemo(
    () => graphData?.relations
      ? Array.from(new Set(graphData.relations.flatMap((r) => [r.source, r.target])))
      : [],
    [graphData],
  );

  // Fetch actual claim content for graph nodes
  const { data: batchClaims } = useQuery({
    queryKey: ["claimsBatch", claimIds],
    queryFn: () => api.claimsBatch(claimIds),
    enabled: claimIds.length > 0,
  });

  // Fetch global graph stats
  const { data: graphStatsData } = useQuery({
    queryKey: ["graphStats"],
    queryFn: () => api.graphStats(),
    staleTime: 60_000,
  });

  // Build a lookup map from claim ID to claim data (memoized to prevent render cascade)
  const claimMap = useMemo(() => {
    const map = new Map<string, Claim>();
    if (batchClaims?.claims) {
      for (const c of batchClaims.claims) {
        map.set(c.id, c);
      }
    }
    return map;
  }, [batchClaims]);

  // Convert graph data to React Flow nodes/edges
  useEffect(() => {
    if (!graphData?.relations) return;

    // Reset fitView flag when query params change (new graph selected)
    // but NOT on background refetches of the same query
    const queryKey = `${selectedClaimId}:${depth}`;
    if (queryKey !== lastQueryKey.current) {
      lastQueryKey.current = queryKey;
      hasInitialized.current = false;
    }

    const rawClaimIds = new Set<string>();
    for (const r of graphData.relations) {
      rawClaimIds.add(r.source);
      rawClaimIds.add(r.target);
    }

    const totalRaw = rawClaimIds.size;

    const rawNodes: Node[] = Array.from(rawClaimIds).map((id) => {
      const claim = claimMap.get(id);
      const entityKey = claim?.entity_key ?? id.split(":").slice(0, 2).join(":");
      const cluster = getClusterColors(entityKey);
      return {
        id,
        type: "claim",
        position: { x: 0, y: 0 },
        data: {
          entity_key: entityKey,
          content: claim?.content ?? (id.length > 12 ? id.slice(0, 12) + "..." : id),
          clusterBg: cluster.bg,
          clusterBorder: cluster.border,
          entityPrefix: entityKey.includes(":") ? entityKey.split(":")[0] : undefined,
          isSelected: id === selectedNodeId,
        },
      };
    });

    const newEdges: Edge[] = graphData.relations.map((r: GraphRelation) => ({
      id: r.id,
      source: r.source,
      target: r.target,
      label: r.type,
      data: {
        relationType: r.type,
        confidence: r.confidence,
      },
      labelStyle: {
        fontSize: 8,
        fontWeight: 500,
        fill: "hsl(var(--foreground))",
      },
      labelBgStyle: {
        fill: "hsl(var(--background))",
        stroke: "hsl(var(--border))",
        strokeWidth: 1,
        opacity: 0.9,
      },
      labelBgPadding: [6, 3] as const,
      labelBgBorderRadius: 4,
      style: {
        stroke: RELATION_COLORS[r.type] ?? "#6b7280",
        strokeWidth: 1,
        strokeDasharray: RELATION_DASH[r.type] ?? "none",
      },
      markerEnd: `url(#arrow-${r.type})`,
      animated: false,
    }));

    // Compute dynamic edge curvatures for multi-edge pairs
    const edgeCurvatures = getEdgeCurvatures(newEdges);

    // Build confidence lookup for node scoring (avoids polluting Edge type)
    const edgeConfidenceMap = new Map<string, number>();
    for (const r of graphData.relations) {
      edgeConfidenceMap.set(r.id, r.confidence);
    }

    // Limit to top nodes by confidence for readability
    const hidden = totalRaw - MAX_VISIBLE_NODES;
    setTotalNodeCount(totalRaw);
    setHiddenCount(hidden > 0 ? hidden : 0);

    const { nodes: visibleNodes, edges: visibleEdges } = limitVisibleNodes(rawNodes, newEdges, MAX_VISIBLE_NODES, edgeConfidenceMap);

    // Apply computed curvatures to visible edges
    const curvedEdges: Edge[] = visibleEdges.map((e) => {
      const c = edgeCurvatures.get(e.id) ?? 0;
      if (c === 0) return e;
      return {
        ...e,
        type: "curved",
        data: { ...e.data, curvature: c },
      };
    });

    const { nodes: layoutedNodes } = getLayoutedElements(visibleNodes, curvedEdges);
    setNodes(layoutedNodes);
    setEdges(curvedEdges);

    // Auto-zoom only on first graph load — skip on subsequent data refreshes
    // so the user's pan/zoom/drag position is preserved
    if (!hasInitialized.current && flowInstance.current) {
      hasInitialized.current = true;
      requestAnimationFrame(() => {
        flowInstance.current?.fitView({ padding: 0.2, duration: 300 });
      });
    }
  }, [graphData, claimMap, selectedNodeId, setNodes, setEdges]);

  const handleSearch = useCallback(() => {
    if (searchResults?.claims?.length) {
      setSelectedClaimId(searchResults.claims[0].id);
    }
  }, [searchResults]);

  const handleNodeClick = useCallback((_: React.MouseEvent, node: Node) => {
    setSelectedNodeId(node.id);
    setSelectedEdgeId(null);
    setDetailNodeId(node.id);
  }, []);

  const handlePaneClick = useCallback(() => {
    setSelectedNodeId(null);
    setSelectedEdgeId(null);
    setDetailNodeId(null);
  }, []);

  const handleEdgeClick = useCallback((_: React.MouseEvent, edge: Edge) => {
    setSelectedEdgeId(edge.id);
    setSelectedNodeId(null);
    setDetailNodeId(null);
  }, []);

  // Memo 1: Filter edges by relation type and confidence
  const filteredEdges = useMemo(() => {
    return edges.filter((e) =>
      relationFilter.has(e.data?.relationType as string) &&
      ((e.data?.confidence as number) ?? 1) >= minConfidence
    );
  }, [edges, relationFilter, minConfidence]);

  // Memo 2: Derive node IDs, filter nodes, and compute highlighting in one pass
  const { filteredNodeIds, filteredNodes, highlightedNodeIds } = useMemo(() => {
    const nodeIds = new Set<string>();
    for (const e of filteredEdges) {
      nodeIds.add(e.source);
      nodeIds.add(e.target);
    }
    const fNodes = nodes.filter((n) => nodeIds.has(n.id));

    let highlighted: Set<string> | null = null;
    if (detailNodeId) {
      highlighted = new Set<string>([detailNodeId]);
      for (const e of filteredEdges) {
        if (e.source === detailNodeId) highlighted.add(e.target);
        if (e.target === detailNodeId) highlighted.add(e.source);
      }
    }

    return { filteredNodeIds: nodeIds, filteredNodes: fNodes, highlightedNodeIds: highlighted };
  }, [nodes, filteredEdges, detailNodeId]);

  const totalVisibleNodeCount = useMemo(() => {
    if (!graphData?.relations) return 0;
    return new Set(graphData.relations.flatMap((r) => [r.source, r.target])).size;
  }, [graphData]);

  // Memo 3: Prepare display variants (edge labels toggle + node dimming)
  const { displayedEdges, displayedNodes } = useMemo(() => {
    const dEdges = showEdgeLabels
      ? filteredEdges
      : filteredEdges.map((e) => ({ ...e, label: undefined }));

    const dNodes = filteredNodes.map((n) => ({
      ...n,
      style: {
        ...n.style,
        opacity: highlightedNodeIds === null || highlightedNodeIds.has(n.id) ? 1 : 0.3,
      },
    }));

    return { displayedEdges: dEdges, displayedNodes: dNodes };
  }, [filteredEdges, filteredNodes, highlightedNodeIds, showEdgeLabels]);

  const detailClaim = useMemo(
    () => (detailNodeId ? claimMap.get(detailNodeId) : undefined),
    [detailNodeId, claimMap],
  );
  const detailRelations = useMemo(
    () => graphData?.relations.filter(
      (r) => r.source === detailNodeId || r.target === detailNodeId,
    ) ?? [],
    [graphData, detailNodeId],
  );

  const selectedEdge = useMemo(
    () => (selectedEdgeId ? graphData?.relations.find((r) => r.id === selectedEdgeId) : undefined),
    [selectedEdgeId, graphData],
  );

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2">
        <Network className="h-5 w-5 shrink-0" />
        <h2 className="text-2xl font-bold tracking-tight">{t("graph.title")}</h2>
      </div>

      <div
        data-testid="graph-layout"
        className="flex flex-col gap-4 lg:h-[calc(100vh-7rem)] lg:flex-row"
      >
      {/* Sidebar */}
      <div
        data-testid="graph-sidebar"
        className="w-full space-y-4 lg:w-72 lg:shrink-0 lg:overflow-y-auto"
      >
        <Card>
          <CardHeader>
            <CardTitle className="text-lg">{t("graph.title")}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="space-y-2">
              <Label>{t("graph.search_label")}</Label>
              <Input
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder={t("graph.search_placeholder")}
              />
            </div>
            {searchResults?.claims && searchResults.claims.length > 0 && (
              <div className="space-y-1 max-h-40 overflow-y-auto">
                {searchResults.claims.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => setSelectedClaimId(c.id)}
                    aria-label={t("graph.search.select_claim", { name: c.entity_key })}
                    className={`w-full text-left rounded px-2 py-1 text-xs transition-colors ${
                      c.id === selectedClaimId
                        ? "bg-primary text-primary-foreground"
                        : "hover:bg-accent hover:text-accent-foreground"
                    }`}
                  >
                    <span className="font-medium">{c.entity_key}</span>
                    <span className="ml-1 text-muted-foreground truncate block">{c.content}</span>
                  </button>
                ))}
              </div>
            )}
            <div className="space-y-2">
              <Label>{t("graph.depth", { depth })}</Label>
              <Input
                type="range"
                min={1}
                max={3}
                value={depth}
                onChange={(e) => setDepth(parseInt(e.target.value))}
              />
              {depth > 1 && (
                <p className="text-[11px] text-amber-500 dark:text-amber-400">
                  {t("graph.depth_warning")}
                </p>
              )}
            </div>
            {/* Relation Type Filter */}
            <div className="space-y-2">
              <Label className="text-xs font-medium">{t("graph.relation_types")}</Label>
              {ALL_RELATION_TYPES.map((type) => (
                <label key={type} className="flex items-center gap-2 text-xs cursor-pointer">
                  <input
                    type="checkbox"
                    checked={relationFilter.has(type)}
                    onChange={(e) => {
                      const next = new Set(relationFilter);
                      if (e.target.checked) next.add(type);
                      else next.delete(type);
                      setRelationFilter(next);
                    }}
                    className="h-3 w-3 rounded border-gray-300"
                  />
                  <span
                    className={
                      type === "CONTRADICTS"
                        ? "text-red-500"
                        : type === "IMPLIES"
                          ? "text-blue-500"
                          : "text-gray-500"
                    }
                  >
                    {type.replace("_", " ")}
                  </span>
                </label>
              ))}
            </div>
            {/* Confidence Range Filter */}
            <div className="space-y-2">
              <Label className="text-xs font-medium">
                {t("graph.min_confidence")}: {Math.round(minConfidence * 100)}%
              </Label>
              <input
                type="range"
                min="0"
                max="1"
                step="0.1"
                value={minConfidence}
                onChange={(e) => setMinConfidence(parseFloat(e.target.value))}
                className="w-full h-1.5 bg-gray-200 rounded-lg appearance-none cursor-pointer"
              />
            </div>
            <Button onClick={handleSearch} className="w-full" size="sm">
              {t("graph.load")}
            </Button>
          </CardContent>
        </Card>

        {graphData && (
          <Card>
            <CardContent className="pt-4 text-sm space-y-2">
              <StatRow
                label={t("graph.stat.nodes")}
                value={filteredNodeIds.size}
                total={totalVisibleNodeCount}
              />
              <StatRow
                label={t("graph.stat.relations")}
                value={filteredEdges.length}
                total={graphData.relation_count}
              />
              <div className="flex items-center justify-between">
                <span className="text-muted-foreground">{t("graph.stat.conflicts")}</span>
                <Badge variant={graphData.conflict_count > 0 ? "destructive" : "secondary"}>
                  {graphData.conflict_count}
                </Badge>
              </div>
            </CardContent>
          </Card>
        )}

        {/* Legend */}
        <GraphLegend
          showEdgeLabels={showEdgeLabels}
          onToggleLabels={() => setShowEdgeLabels(!showEdgeLabels)}
        />

        {/* Global Graph Stats */}
        {graphStatsData && (
          <GraphStatsPanel graphStatsData={graphStatsData} />
        )}
      </div>

      {/* Graph canvas */}
      <div
        data-testid="graph-canvas"
        className="h-[28rem] w-full flex-none rounded-lg border border-border bg-card overflow-hidden relative min-w-0 lg:h-auto lg:w-auto lg:flex-1 lg:min-h-0"
      >
        {graphLoading && (
          <div className="flex h-full items-center justify-center">
            <Spinner size="md" />
          </div>
        )}
        {!selectedClaimId && !graphLoading && (
          <div className="flex h-full items-center justify-center">
            <EmptyState
              icon={Network}
              title={t("graph.empty")}
              description={t("graph.empty_desc")}
            />
          </div>
        )}
        {selectedClaimId && !graphLoading && filteredNodes.length > 0 && (
          <>
            <ReactFlow
              nodes={displayedNodes}
              edges={displayedEdges}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onNodeClick={handleNodeClick}
              onEdgeClick={handleEdgeClick}
              onPaneClick={handlePaneClick}
              nodeTypes={nodeTypes}
              edgeTypes={edgeTypes}
              nodesDraggable
              nodesConnectable={false}
              fitView
              fitViewOptions={{ padding: 0.2 }}
              minZoom={0.1}
              maxZoom={4}
              proOptions={{ hideAttribution: true }}
              onInit={(instance) => { flowInstance.current = instance as unknown as ReactFlowInstance<Node, Edge>; }}
            >
              {/* Arrow marker definitions for edge direction */}
              <svg style={{ position: "absolute", width: 0, height: 0 }}>
                <defs>
                  {Object.entries(RELATION_COLORS).map(([type, color]) => (
                    <marker
                      key={type}
                      id={`arrow-${type}`}
                      viewBox="0 0 10 6"
                      refX="10"
                      refY="3"
                      markerWidth="8"
                      markerHeight="6"
                      orient="auto-start-reverse"
                    >
                      <path d="M0,0 L10,3 L0,6" fill={color} />
                    </marker>
                  ))}
                </defs>
              </svg>
              <Background color="hsl(var(--muted))" />
              {filteredNodes.length >= 10 && (
                <MiniMap
                  position="bottom-right"
                  pannable
                  zoomable
                  nodeColor="hsl(var(--muted-foreground))"
                  maskColor="hsl(var(--background)/0.8)"
                  className="!bg-card !border-border shadow-md"
                  style={{ width: 160, height: 100 }}
                />
              )}
            </ReactFlow>

            {/* Zoom controls — always visible, top-left */}
            <div className="absolute top-3 left-3 z-10 flex flex-col gap-1">
              <Button
                variant="secondary"
                size="icon"
                className="h-[44px] w-[44px] shadow-sm sm:h-8 sm:w-8"
                onClick={handleZoomIn}
                aria-label={t("graph.zoom_in")}
              >
                <ZoomIn className="h-4 w-4" />
              </Button>
              <Button
                variant="secondary"
                size="icon"
                className="h-[44px] w-[44px] shadow-sm sm:h-8 sm:w-8"
                onClick={handleZoomOut}
                aria-label={t("graph.zoom_out")}
              >
                <ZoomOut className="h-4 w-4" />
              </Button>
              <Button
                variant="secondary"
                size="icon"
                className="h-[44px] w-[44px] shadow-sm sm:h-8 sm:w-8"
                onClick={handleFitView}
                aria-label={t("graph.fit_view")}
              >
                <Maximize2 className="h-4 w-4" />
              </Button>
            </div>

            {/* Node count indicator — top-right */}
            {hiddenCount > 0 && (
              <div className="absolute top-3 right-3 z-10">
                <Badge variant="secondary" className="shadow-sm text-xs">
                  {t("graph.showing_nodes", { visible: MAX_VISIBLE_NODES, total: totalNodeCount })}
                </Badge>
              </div>
            )}
          </>
        )}
        {selectedClaimId && !graphLoading && filteredNodes.length === 0 && graphData && (
          <div className="flex h-full items-center justify-center">
            <EmptyState
              icon={Network}
              title={t("graph.empty_neighbors")}
              description={t("graph.empty_neighbors_desc")}
            />
          </div>
        )}
      </div>

      {/* Node detail panel */}
      {detailNodeId && detailClaim && (
        <div className="w-80 shrink-0 overflow-y-auto rounded-lg border border-border bg-card p-4 shadow-sm">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-foreground truncate">{t("graph.detail.entity_key")}</h3>
            <button
              type="button"
              onClick={() => setDetailNodeId(null)}
              className="rounded p-1 min-h-[44px] min-w-[44px] flex items-center justify-center text-muted-foreground hover:bg-muted hover:text-foreground"
              aria-label={t("graph.detail.close")}
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <div className="space-y-3 text-sm">
            <div>
              <p className="text-xs text-muted-foreground">{t("graph.detail.entity_key")}</p>
              <p className="font-medium text-foreground">{detailClaim.entity_key}</p>
            </div>
            <div>
              <p className="text-xs text-muted-foreground">{t("claims.column.content")}</p>
              <p className="text-foreground">{detailClaim.content}</p>
            </div>
            <div className="flex gap-4">
              <div>
                <p className="text-xs text-muted-foreground">{t("graph.detail.type")}</p>
                <Badge variant="secondary">{detailClaim.claim_type}</Badge>
              </div>
              <div>
                <p className="text-xs text-muted-foreground">{t("graph.detail.confidence")}</p>
                <Badge variant="secondary">{(detailClaim.confidence * 100).toFixed(0)}%</Badge>
              </div>
            </div>

            {/* Connected relations */}
            <div>
              <p className="mb-1 text-xs font-medium text-muted-foreground">{t("graph.detail.connected")}</p>
              {detailRelations.length === 0 ? (
                <p className="text-xs text-muted-foreground">{t("graph.detail.no_relations")}</p>
              ) : (
                <ul className="space-y-1">
                  {detailRelations.map((r) => {
                    const otherId = r.source === detailNodeId ? r.target : r.source;
                    const otherClaim = claimMap.get(otherId);
                    const direction = r.source === detailNodeId ? "->" : "<-";
                    return (
                      <li
                        key={r.id}
                        role="button"
                        tabIndex={0}
                        className="flex items-center gap-1 text-xs cursor-pointer rounded px-1 py-0.5 hover:bg-muted transition-colors"
                        onClick={() => navigate(`/claims?id=${otherId}`)}
                        onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") navigate(`/claims?id=${otherId}`); }}
                        title={t("graph.detail.navigate_to", { name: otherClaim?.entity_key ?? otherId })}
                      >
                        <Badge
                          variant="outline"
                          className="text-[10px] shrink-0"
                          style={{ borderColor: RELATION_COLORS[r.type] ?? "#6b7280" }}
                        >
                          {r.type}
                        </Badge>
                        <span className="text-muted-foreground shrink-0">{direction}</span>
                        <span className="truncate text-foreground">
                          {otherClaim?.entity_key ?? otherId}
                        </span>
                        <span className="ml-auto text-muted-foreground shrink-0">
                          {(r.confidence * 100).toFixed(0)}%
                        </span>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>

            {/* Link to full claim detail */}
            <Button
              variant="outline"
              size="sm"
              className="w-full gap-1.5"
              onClick={() => navigate(`/claims?id=${detailNodeId}`)}
            >
              <ExternalLink className="h-3.5 w-3.5" />
              {t("graph.detail.view_claim")}
            </Button>
          </div>
        </div>
      )}

      {/* Edge detail panel */}
      {selectedEdgeId && selectedEdge && (
        <div className="w-80 shrink-0 overflow-y-auto rounded-lg border border-border bg-card p-4 shadow-sm">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-foreground truncate">
              {t("graph.detail.relation")}
            </h3>
            <button
              type="button"
              onClick={() => setSelectedEdgeId(null)}
              className="rounded p-1 min-h-[44px] min-w-[44px] flex items-center justify-center text-muted-foreground hover:bg-muted hover:text-foreground"
              aria-label={t("graph.detail.close")}
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <div className="space-y-3 text-sm">
            <div className="flex gap-4">
              <div>
                <p className="text-xs text-muted-foreground">{t("graph.detail.type")}</p>
                <Badge
                  variant="outline"
                  style={{ borderColor: RELATION_COLORS[selectedEdge.type] ?? "#6b7280" }}
                >
                  {selectedEdge.type}
                </Badge>
              </div>
              <div>
                <p className="text-xs text-muted-foreground">{t("graph.detail.confidence")}</p>
                <Badge variant="secondary">
                  {(selectedEdge.confidence * 100).toFixed(0)}%
                </Badge>
              </div>
            </div>

            <div>
              <p className="text-xs text-muted-foreground">{t("graph.detail.source")}</p>
              <p
                role="button"
                tabIndex={0}
                className="font-medium text-foreground cursor-pointer hover:underline"
                onClick={() => navigate(`/claims?id=${selectedEdge.source}`)}
                onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") navigate(`/claims?id=${selectedEdge.source}`); }}
              >
                {claimMap.get(selectedEdge.source)?.entity_key ?? selectedEdge.source}
              </p>
            </div>

            <div>
              <p className="text-xs text-muted-foreground">{t("graph.detail.target")}</p>
              <p
                role="button"
                tabIndex={0}
                className="font-medium text-foreground cursor-pointer hover:underline"
                onClick={() => navigate(`/claims?id=${selectedEdge.target}`)}
                onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") navigate(`/claims?id=${selectedEdge.target}`); }}
              >
                {claimMap.get(selectedEdge.target)?.entity_key ?? selectedEdge.target}
              </p>
            </div>

            <div>
              <p className="text-xs text-muted-foreground">{t("graph.detail.source_content")}</p>
              <p className="text-foreground line-clamp-3">
                {claimMap.get(selectedEdge.source)?.content ?? selectedEdge.source}
              </p>
            </div>

            <div>
              <p className="text-xs text-muted-foreground">{t("graph.detail.target_content")}</p>
              <p className="text-foreground line-clamp-3">
                {claimMap.get(selectedEdge.target)?.content ?? selectedEdge.target}
              </p>
            </div>
          </div>
        </div>
      )}
    </div>
    </div>
  );
}
