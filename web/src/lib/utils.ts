import { clsx, type ClassValue } from "clsx"
import { twMerge } from "tailwind-merge"

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function getBadgeClass(colorMap: Record<string, string>, key: string, fallback = "bg-gray-100 text-gray-700"): string {
  return colorMap[key] ?? fallback;
}

export function extractFilePath(source: string, type: string): string | null {
  if (type === "file" && source.startsWith("file:")) {
    return source.replace(/^file:/, "");
  }
  return null;
}

/** Trigger a browser file download from string content. */
export function downloadFile(content: string, filename: string, mimeType: string) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}
