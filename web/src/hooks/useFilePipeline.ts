import { useState, useCallback } from "react";
import { api } from "@/lib/api";
import { useT } from "@/lib/i18n";
import { toast } from "sonner";

// ---------------------------------------------------------------------------
// useFilePipeline — upload → ingest → extract pipeline for file attachments
// ---------------------------------------------------------------------------

export function useFilePipeline() {
  const t = useT();
  const [processingStep, setProcessingStep] = useState<"uploading" | "ingesting" | "extracting" | null>(null);

  const processFiles = useCallback(
    async (files: File[]): Promise<{ fileUrls: string[]; extractionContext: string }> => {
      let fileUrls: string[] = [];
      let extractionContext = "";

      try {
        // Step 1: Upload files — use allSettled so one failure doesn't abort the pipeline
        setProcessingStep("uploading");
        const uploadResults = await Promise.allSettled(files.map((file) => api.uploadFile(file)));

        const successfulUploads = uploadResults
          .filter((r): r is PromiseFulfilledResult<Awaited<ReturnType<typeof api.uploadFile>>> => r.status === "fulfilled")
          .map((r) => r.value);

        const failedCount = uploadResults.length - successfulUploads.length;
        if (failedCount > 0) {
          toast.warning(`${failedCount} of ${files.length} file upload(s) failed`);
        }

        if (successfulUploads.length === 0) {
          throw new Error("All file uploads failed");
        }

        fileUrls = successfulUploads.map((r) => r.url);

        // Step 2: Ingest files into evidence store
        setProcessingStep("ingesting");
        let ingestedCount = 0;
        try {
          const dataDir = await api.getDataDir();
          const ingestResults = await Promise.allSettled(
            successfulUploads.map((r) =>
              api.ingestFile(`${dataDir.uploads_dir}/${r.stored_name}`, "file"),
            ),
          );
          ingestedCount = ingestResults.filter((r) => r.status === "fulfilled").length;
        } catch (ingestErr) {
          toast.warning("Ingest step failed (non-fatal)");
        }

        // Step 3: Extract claims from uploaded evidence
        setProcessingStep("extracting");
        try {
          const extractResult = await api.runExtraction({
            source_type: "file",
            limit: 10,
            skip_claimed_evidence: true,
          });

          if (extractResult.success) {
            const fileNames = files.map((f) => f.name).join(", ");
            extractionContext = [
              "\n\n---",
              `[${t("chat.file_pipeline.title")}]`,
              `${t("chat.file_pipeline.files")}: ${fileNames}`,
              `${t("chat.file_pipeline.ingested")}: ${ingestedCount}/${successfulUploads.length}`,
              `${t("chat.file_pipeline.claims_extracted")}: ${extractResult.claims_extracted} (${t("chat.file_pipeline.merged")}: ${extractResult.claims_merged}, ${t("chat.file_pipeline.flagged")}: ${extractResult.claims_flagged})`,
              `${t("chat.file_pipeline.evidence_processed")}: ${extractResult.evidence_processed} (${extractResult.duration_seconds}s)`,
              "---",
            ].join("\n");

            if (extractResult.claims_extracted > 0) {
              toast.success(
                t("chat.file_pipeline.success", { count: extractResult.claims_extracted }),
              );
            }
          }
        } catch (extractErr) {
          toast.warning("Extract step failed (non-fatal)");
        }
      } finally {
        setProcessingStep(null);
      }

      return { fileUrls, extractionContext };
    },
    [t],
  );

  return { processingStep, processFiles };
}
