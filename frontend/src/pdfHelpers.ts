import type { PdfDocumentSummary, PdfSummaryStatus } from "./api/client.ts";
import { formatHistoryLanguageLabel } from "./chatHistoryHelpers.ts";

export const DEFAULT_PDF_MAX_FILE_BYTES = 20 * 1024 * 1024;
export const NARROW_PDF_SPLIT_BREAKPOINT = 900;

export type PdfWorkspaceViewMode = "library" | "read" | "split";
export type PdfNarrowTab = "pdf" | "chat";

export interface PdfUploadFileLike {
  name: string;
  type: string;
  size: number;
}

export function formatPdfBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  if (bytes < 1024) return `${Math.round(bytes)} B`;
  const kb = bytes / 1024;
  if (kb < 1024) return `${kb.toFixed(1)} KB`;
  const mb = kb / 1024;
  if (mb < 1024) return `${mb.toFixed(1)} MB`;
  const gb = mb / 1024;
  return `${gb.toFixed(2)} GB`;
}

export function validatePdfUploadFile(
  file: PdfUploadFileLike,
  maxFileBytes: number = DEFAULT_PDF_MAX_FILE_BYTES,
): string | null {
  const lowerName = (file.name || "").trim().toLowerCase();
  const mime = (file.type || "").trim().toLowerCase();
  const isPdfMime = mime === "application/pdf" || mime === "application/x-pdf";
  const hasPdfExt = lowerName.endsWith(".pdf");

  if (mime && !isPdfMime) {
    return "Only PDF files (.pdf) are supported.";
  }
  if (!isPdfMime && !hasPdfExt) {
    return "Only PDF files (.pdf) are supported.";
  }
  if (!Number.isFinite(file.size) || file.size <= 0) {
    return "Selected PDF file is empty.";
  }
  if (file.size > maxFileBytes) {
    return `PDF exceeds the ${formatPdfBytes(maxFileBytes)} maximum file size.`;
  }
  return null;
}

export interface PdfSummaryStatusBadge {
  label: string;
  badgeClass: string;
  canRetry: boolean;
  isInFlight: boolean;
}

export function getPdfSummaryStatusBadge(status: PdfSummaryStatus): PdfSummaryStatusBadge {
  switch (status) {
    case "ready":
      return { label: "Summary Ready", badgeClass: "badge badge-ok", canRetry: false, isInFlight: false };
    case "pending":
    case "processing":
      return { label: "Summarizing...", badgeClass: "badge", canRetry: false, isInFlight: true };
    case "interrupted":
      return { label: "Interrupted", badgeClass: "badge badge-warn", canRetry: true, isInFlight: false };
    case "failed":
      return { label: "Failed", badgeClass: "badge badge-danger", canRetry: true, isInFlight: false };
  }
}

export function isPdfSummaryInFlight(status: PdfSummaryStatus): boolean {
  return status === "pending" || status === "processing";
}

export function hasActivePdfSummarization(
  items: ReadonlyArray<Pick<PdfDocumentSummary, "summary_status">>,
): boolean {
  return items.some((item) => isPdfSummaryInFlight(item.summary_status));
}

export function shouldUseStackedPdfSplit(centerWidth: number): boolean {
  return Number.isFinite(centerWidth) && centerWidth > 0 && centerWidth < NARROW_PDF_SPLIT_BREAKPOINT;
}

export function resolvePdfSplitPaneLayout(
  centerWidth: number,
  narrowTab: PdfNarrowTab,
): { isNarrow: boolean; showPdfPane: boolean; showChatPane: boolean } {
  const isNarrow = shouldUseStackedPdfSplit(centerWidth);
  if (!isNarrow) {
    return { isNarrow: false, showPdfPane: true, showChatPane: true };
  }
  return {
    isNarrow: true,
    showPdfPane: narrowTab === "pdf",
    showChatPane: narrowTab === "chat",
  };
}

export function computePdfQuotaPercent(usedBytes: number, quotaBytes: number): number {
  if (!Number.isFinite(usedBytes) || !Number.isFinite(quotaBytes) || quotaBytes <= 0) {
    return 0;
  }
  return Math.max(0, Math.min(100, Math.round((usedBytes / quotaBytes) * 100)));
}

export function isPdfLinkedConversation(conv: { pdf_document_id?: string | null }): boolean {
  return Boolean(conv.pdf_document_id);
}

export type ConversationOpenTarget =
  | { kind: "pdf"; pdfId: string; mode: "split" }
  | { kind: "tutor"; conversationId: string };

export function getConversationOpenTarget(conv: {
  id: string;
  pdf_document_id?: string | null;
}): ConversationOpenTarget {
  if (conv.pdf_document_id) {
    return { kind: "pdf", pdfId: conv.pdf_document_id, mode: "split" };
  }
  return { kind: "tutor", conversationId: conv.id };
}

export interface PdfTagPill {
  label: string;
  kind: "language" | "topic" | "subtopic" | "category";
}

export function buildPdfLibraryTagPills(
  doc: Pick<PdfDocumentSummary, "language_slug" | "general_category" | "tags">,
): PdfTagPill[] {
  const pills: PdfTagPill[] = [];
  const seen = new Set<string>();
  const addPill = (label: string | null | undefined, kind: PdfTagPill["kind"]) => {
    const trimmed = label?.trim();
    if (!trimmed) return;
    const key = trimmed.toLowerCase();
    if (!seen.has(key)) {
      seen.add(key);
      pills.push({ label: trimmed, kind });
    }
  };

  addPill(formatHistoryLanguageLabel(doc.language_slug ?? null), "language");

  let tagCount = 0;
  for (const tag of doc.tags ?? []) {
    if (tagCount >= 3) break;
    if (tag.subtopic_title?.trim()) {
      const before = pills.length;
      addPill(tag.subtopic_title, "subtopic");
      if (pills.length > before) tagCount += 1;
    } else if (tag.topic_title?.trim()) {
      const before = pills.length;
      addPill(tag.topic_title, "topic");
      if (pills.length > before) tagCount += 1;
    }
  }

  if (tagCount === 0 && doc.general_category?.trim()) {
    addPill(doc.general_category, "category");
  }

  return pills;
}
