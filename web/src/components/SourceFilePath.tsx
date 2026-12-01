import { useState, useCallback } from "react";
import { ChevronRight, FolderOpen } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useT } from "@/lib/i18n";
import { api } from "@/lib/api";
import { toast } from "sonner";

interface SourceFilePathProps {
  filePath: string;
}

/**
 * Shared file-path expand/collapse UI for file-type evidence.
 * Shows a toggleable section with the file path and an "Open" button.
 */
export default function SourceFilePath({ filePath }: SourceFilePathProps) {
  const t = useT();
  const [expanded, setExpanded] = useState(false);

  const handleOpenFile = useCallback(() => {
    api.openFile(filePath).catch((err: Error) => toast.error(err.message));
  }, [filePath]);

  return (
    <div className="mt-2 border-t border-border pt-2">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        aria-expanded={expanded}
        className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground hover:text-foreground transition-colors"
      >
        <ChevronRight
          className={`h-3 w-3 transition-transform ${expanded ? "rotate-90" : ""}`}
        />
        <FolderOpen className="h-3 w-3" />
        {t("evidence.source_file") ?? "Source file"}
      </button>
      {expanded && (
        <div className="mt-2 flex items-center gap-2 pl-4">
          <span className="text-xs font-mono text-muted-foreground truncate">{filePath}</span>
          <Button
            variant="ghost"
            size="sm"
            className="h-6 px-2 text-xs"
            onClick={handleOpenFile}
          >
            <FolderOpen className="h-3 w-3 mr-1" />
            {t("evidence.open_file") ?? "Open"}
          </Button>
        </div>
      )}
    </div>
  );
}
