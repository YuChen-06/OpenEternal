import {
  useReactFlow,
  BaseEdge,
  getBezierPath,
  EdgeLabelRenderer,
  type EdgeProps,
} from "@xyflow/react";
import { EDGE_LABEL_MIN_ZOOM } from "../graph-constants";

/** Custom edge with dynamic curvature for multi-edge pairs. */
export function CurvedEdge({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  style,
  label,
  labelStyle,
  labelBgStyle,
  labelBgPadding,
  labelBgBorderRadius,
  markerEnd,
  data,
}: EdgeProps) {
  const curvature = typeof data?.curvature === "number" ? data.curvature : 0;
  const { getZoom } = useReactFlow();
  const zoom = getZoom();

  let edgePath: string;
  let labelX: number;
  let labelY: number;

  if (curvature === 0) {
    [edgePath, labelX, labelY] = getBezierPath({
      sourceX,
      sourceY,
      targetX,
      targetY,
      sourcePosition,
      targetPosition,
    });
  } else {
    // Quadratic Bezier with manual control point offset
    const dx = targetX - sourceX;
    const dy = targetY - sourceY;
    const dist = Math.sqrt(dx * dx + dy * dy) || 1;
    const offsetRatio = 0.25;
    const baseOffset = Math.max(35, dist * offsetRatio);
    // Perpendicular offset scaled by curvature
    const offsetX = (-dy / dist) * curvature * baseOffset;
    const offsetY = (dx / dist) * curvature * baseOffset;
    const cx = (sourceX + targetX) / 2 + offsetX;
    const cy = (sourceY + targetY) / 2 + offsetY;
    edgePath = `M${sourceX},${sourceY} Q${cx},${cy} ${targetX},${targetY}`;
    // Quadratic Bezier midpoint at t=0.5
    labelX = 0.25 * sourceX + 0.5 * cx + 0.25 * targetX;
    labelY = 0.25 * sourceY + 0.5 * cy + 0.25 * targetY;
  }

  // Hide edge labels when zoomed out too far
  const showLabel = zoom >= EDGE_LABEL_MIN_ZOOM;

  return (
    <>
      <BaseEdge
        id={id}
        path={edgePath}
        markerEnd={markerEnd}
        style={style}
      />
      {label && showLabel && (
        <EdgeLabelRenderer>
          <div
            style={{
              position: "absolute",
              transform: `translate(-50%, -50%) translate(${labelX}px,${labelY}px)`,
              pointerEvents: "all",
            }}
            className="nodrag nopan"
          >
            {labelBgStyle && (
              <svg
                style={{
                  position: "absolute",
                  left: -(labelBgPadding?.[0] ?? 6) - 2,
                  top: -(labelBgPadding?.[1] ?? 3) - 1,
                  width: `calc(100% + ${(labelBgPadding?.[0] ?? 6) * 2 + 4}px)`,
                  height: `calc(100% + ${(labelBgPadding?.[1] ?? 3) * 2 + 2}px)`,
                }}
              >
                <rect
                  x={0}
                  y={0}
                  width="100%"
                  height="100%"
                  rx={labelBgBorderRadius ?? 4}
                  fill={String(labelBgStyle.fill ?? "")}
                  stroke={String(labelBgStyle.stroke ?? "")}
                  strokeWidth={Number(labelBgStyle.strokeWidth ?? 1)}
                  opacity={Number(labelBgStyle.opacity ?? 1)}
                />
              </svg>
            )}
            <span
              style={{
                fontSize: Number(labelStyle?.fontSize ?? 8),
                fontWeight: Number(labelStyle?.fontWeight ?? 500),
                color: String(labelStyle?.fill ?? "inherit"),
                position: "relative",
                whiteSpace: "nowrap",
                padding: `${labelBgPadding?.[1] ?? 3}px ${labelBgPadding?.[0] ?? 6}px`,
              }}
            >
              {String(label)}
            </span>
          </div>
        </EdgeLabelRenderer>
      )}
    </>
  );
}

/** Must stay at module scope — ReactFlow uses object identity for edgeTypes. */
export const edgeTypes = { curved: CurvedEdge };
