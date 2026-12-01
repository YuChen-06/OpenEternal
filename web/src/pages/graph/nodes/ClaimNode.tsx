import { memo } from "react";
import {
  Handle,
  Position,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import type { ClaimNodeData } from "../graph-constants";

export const ClaimNode = memo(function ClaimNode({ data }: NodeProps<Node<ClaimNodeData>>) {
  const clusterBg = data.clusterBg || undefined;
  const clusterBorder = data.clusterBorder || undefined;
  const entityPrefix = data.entityPrefix || undefined;
  const isSelected = data.isSelected || false;

  return (
    <div
      className={`relative rounded-lg border px-4 py-3 shadow-sm w-[280px] dark:bg-card dark:border-border/60${isSelected ? " ring-2 ring-blue-500 ring-offset-2" : ""}`}
      style={{
        backgroundColor: clusterBg || undefined,
        borderColor: clusterBorder || undefined,
      }}
    >
      {isSelected && (
        <div className="absolute -inset-1 rounded-xl border-2 border-blue-500 animate-pulse opacity-50" />
      )}
      <Handle type="target" position={Position.Left} />
      <div className="flex items-center gap-1.5 mb-1">
        {entityPrefix && (
          <span
            className="inline-block h-2 w-2 rounded-full shrink-0"
            style={{ backgroundColor: clusterBorder || "#6b7280" }}
            title={`${entityPrefix}`}
          />
        )}
        <p className="text-xs font-medium text-foreground/70 truncate" title={data.entity_key}>
          {data.entity_key.length > 8
            ? data.entity_key.slice(0, 8) + "…"
            : data.entity_key}
        </p>
      </div>
      <p className="text-sm text-foreground line-clamp-2 leading-relaxed">{data.content}</p>
      <Handle type="source" position={Position.Right} />
    </div>
  );
});

/** Must stay at module scope — ReactFlow uses object identity for nodeTypes. */
export const nodeTypes = { claim: ClaimNode };
