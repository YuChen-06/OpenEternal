import {
  useReactTable,
  getCoreRowModel,
  getSortedRowModel,
  flexRender,
  type ColumnDef,
  type SortingState,
} from "@tanstack/react-table";
import { useState, useMemo } from "react";
import type { Claim } from "@/lib/types";
import { Button } from "./ui/button";
import { ArrowUpDown } from "lucide-react";
import { ConfidenceBar } from "./ConfidenceBar";
import { useT, type TranslationKey } from "@/lib/i18n";

interface ClaimDataTableProps {
  claims: Claim[];
  selectedIds?: Set<string>;
  onToggleSelect?: (id: string) => void;
  onSelectAll?: (ids: string[]) => void;
  onClaimClick?: (claim: Claim) => void;
}

function createColumns(
  t: (key: TranslationKey) => string,
  onToggleSelect?: (id: string) => void,
  selectedIds?: Set<string>,
): ColumnDef<Claim, unknown>[] {
  const cols: ColumnDef<Claim, unknown>[] = [];

  if (onToggleSelect) {
    cols.push({
      id: "select",
      header: "",
      cell: ({ row }) => (
        <input
          type="checkbox"
          className="h-4 w-4 rounded border-border accent-primary"
          checked={selectedIds?.has(row.original.id) ?? false}
          onChange={() => onToggleSelect(row.original.id)}
          aria-label={`Select claim ${row.original.id}`}
        />
      ),
      size: 40,
    });
  }

  cols.push(
    {
      accessorKey: "claim_type",
      header: t("claims.column.type"),
      cell: ({ row }) => {
        const type = row.original.claim_type;
        return (
          <span className="inline-block rounded-full bg-primary/10 px-2 py-0.5 text-xs font-medium text-primary">
            {type}
          </span>
        );
      },
    },
    {
      accessorKey: "entity_key",
      header: t("claims.column.entity"),
      cell: ({ row }) => (
        <span className="text-sm text-muted-foreground">{row.original.entity_key}</span>
      ),
    },
    {
      accessorKey: "content",
      header: t("claims.column.content"),
      cell: ({ row }) => (
        <span className="text-sm line-clamp-2 max-w-[300px]">{row.original.content}</span>
      ),
    },
    {
      accessorKey: "confidence",
      header: t("claims.column.confidence"),
      cell: ({ row }) => (
        <ConfidenceBar value={row.original.confidence} />
      ),
    },
    {
      accessorKey: "memory_level",
      header: t("claims.column.memory_level"),
      cell: ({ row }) => (
        <span className="text-sm text-muted-foreground">{row.original.memory_level ?? "-"}</span>
      ),
    },
    {
      id: "evidence_count",
      header: t("claims.column.evidence"),
      accessorFn: (row) => row.evidence_ids?.length ?? 0,
      cell: ({ row }) => {
        const count = row.original.evidence_ids?.length ?? 0;
        return (
          <span className={`inline-flex items-center justify-center rounded-full px-2 py-0.5 text-xs font-medium ${
            count > 0 ? "bg-primary/10 text-primary" : "bg-muted text-muted-foreground"
          }`}>
            {count}
          </span>
        );
      },
    },
  );

  return cols;
}

export default function ClaimDataTable({ claims, selectedIds, onToggleSelect, onSelectAll, onClaimClick }: ClaimDataTableProps) {
  const t = useT();
  const [sorting, setSorting] = useState<SortingState>([]);
  const columns = useMemo(() => createColumns(t, onToggleSelect, selectedIds), [t, onToggleSelect, selectedIds]);

  const allIds = claims.map((c) => c.id);
  const allSelected = selectedIds && allIds.length > 0 && allIds.every((id) => selectedIds.has(id));

  const table = useReactTable({
    data: claims,
    columns,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    onSortingChange: setSorting,
    state: { sorting },
  });

  return (
    <div className="rounded-lg border border-border overflow-hidden">
      <div className="overflow-x-auto max-h-[70vh]">
        <table className="w-full text-sm">
          <thead className="sticky top-0 z-10 bg-muted">
            {table.getHeaderGroups().map((headerGroup) => (
              <tr key={headerGroup.id} className="border-b border-border">
                {headerGroup.headers.map((header) => (
                  <th key={header.id} className="px-4 py-2.5 text-left font-medium text-muted-foreground">
                    {header.isPlaceholder ? null : (
                      header.id === "select" ? (
                        <input
                          type="checkbox"
                          className="h-4 w-4 rounded border-border accent-primary"
                          checked={allSelected}
                          onChange={() => onSelectAll?.(allIds)}
                          aria-label={t("claims.batch.select_all")}
                        />
                      ) : (
                        <Button
                          variant="ghost"
                          size="sm"
                          className={`h-8 px-2 text-xs ${header.column.getIsSorted() ? "text-foreground font-semibold" : ""}`}
                          onClick={header.column.getToggleSortingHandler()}
                        >
                          {flexRender(header.column.columnDef.header, header.getContext())}
                          <ArrowUpDown className={`ml-1 h-3 w-3 ${header.column.getIsSorted() ? "text-foreground" : ""}`} />
                          {header.column.getIsSorted() === "asc" ? " ↑" : header.column.getIsSorted() === "desc" ? " ↓" : ""}
                        </Button>
                      )
                    )}
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody>
            {table.getRowModel().rows.map((row, idx) => (
              <tr
                key={row.id}
                onClick={() => onClaimClick?.(row.original)}
                className={`border-b border-border last:border-0 transition-colors cursor-pointer hover:bg-accent/50 ${
                  idx % 2 === 1 ? "bg-muted/30" : ""
                } ${selectedIds?.has(row.original.id) ? "!bg-primary/5" : ""}`}
              >
                {row.getVisibleCells().map((cell) => (
                  <td key={cell.id} className="px-4 py-2.5">
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
