import React, { useEffect, useState } from "react";
import "./SubmissionFeedbackPanel.css";
import { getFeedbackBundle } from "./feedbackApi.js";

const HEBREW_FALLBACK_ERROR = "הפעולה נכשלה. נסו שוב מאוחר יותר.";
const HEBREW_EMPTY_STATE = "אין משוב או קבצים מצורפים להצגה עבור מטלה זו.";

function sanitizeErrorMessage(err) {
  const raw = typeof err?.message === "string" ? err.message.trim() : "";
  if (!raw) return HEBREW_FALLBACK_ERROR;
  if (
    /[\u0590-\u05FF]/.test(raw) &&
    !/supabase|sql|postgres|jwt|token|stack|fetch|json/i.test(raw)
  ) {
    return raw;
  }
  return HEBREW_FALLBACK_ERROR;
}

function formatFileSize(sizeBytes) {
  if (typeof sizeBytes !== "number" || Number.isNaN(sizeBytes) || sizeBytes < 0) {
    return null;
  }
  if (sizeBytes < 1024) {
    return `${sizeBytes} B`;
  }
  if (sizeBytes < 1024 * 1024) {
    return `${(sizeBytes / 1024).toFixed(1)} KB`;
  }
  return `${(sizeBytes / (1024 * 1024)).toFixed(1)} MB`;
}

function normalizeBundleEntries(entries, authorType) {
  if (!Array.isArray(entries)) return [];
  return entries.map((entry, index) => ({
    ...entry,
    id: entry.id ?? `${authorType}-${index}`,
    author_type: entry.author_type ?? entry.source_type ?? authorType,
    comment_text:
      entry.body ?? entry.comment_text ?? entry.commentText ?? entry.feedback_text ?? "",
  }));
}

function extractInsightsAndRecommendations(items) {
  const seen = new Set();
  const points = [];

  for (const item of items) {
    const baseKey = String(item?.id ?? item?.submission_id ?? "item");
    const sources = [
      {
        kind: "תובנה",
        tag: "insight",
        values: [
          ...(Array.isArray(item?.insights) ? item.insights : []),
          ...(Array.isArray(item?.ai_insights?.insights) ? item.ai_insights.insights : []),
        ],
      },
      {
        kind: "המלצה",
        tag: "rec",
        values: [
          ...(Array.isArray(item?.recommendations) ? item.recommendations : []),
          ...(Array.isArray(item?.ai_insights?.recommendations)
            ? item.ai_insights.recommendations
            : []),
        ],
      },
    ];

    for (const group of sources) {
      group.values.forEach((value, idx) => {
        const text = typeof value === "string" ? value : value?.text ?? value?.body ?? "";
        if (!text) return;
        const dedupeKey = `${baseKey}:${group.tag}:${text}`;
        if (seen.has(dedupeKey)) return;
        seen.add(dedupeKey);
        points.push({
          id: `${baseKey}-${group.tag}-${idx}`,
          kind: group.kind,
          text,
        });
      });
    }
  }

  return points;
}

export default function SubmissionFeedbackPanel({
  assignmentTitle = "מטלה שהוגשה",
  assignmentId,
  studentId,
  submissionId,
  accessToken,
  onSessionExpired,
  bundle: bundleProp,
  feedbackItems = [],
  attachments = [],
  onOpenAttachment,
}) {
  const [fetchedBundle, setFetchedBundle] = useState(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState("");
  const [retryCount, setRetryCount] = useState(0);

  useEffect(() => {
    setFetchedBundle(null);
    setError("");

    if (bundleProp || !assignmentId || !studentId || !accessToken) {
      setIsLoading(false);
      return undefined;
    }

    const controller = new AbortController();
    setIsLoading(true);

    getFeedbackBundle(assignmentId, studentId, accessToken, {
      submissionId,
      signal: controller.signal,
    })
      .then((data) => {
        if (controller.signal.aborted) return;
        setFetchedBundle(data);
      })
      .catch((err) => {
        if (controller.signal.aborted) return;
        if (err?.status === 401) {
          setFetchedBundle(null);
          onSessionExpired?.();
          return;
        }
        setError(sanitizeErrorMessage(err));
      })
      .finally(() => {
        if (!controller.signal.aborted) setIsLoading(false);
      });

    return () => controller.abort();
  }, [bundleProp, assignmentId, studentId, submissionId, accessToken, onSessionExpired, retryCount]);

  const bundle = bundleProp ?? fetchedBundle;

  const bundleLecturerItems = normalizeBundleEntries(bundle?.lecturer_feedback, "lecturer");
  const bundleAiItems = normalizeBundleEntries(bundle?.ai_feedback, "ai");
  const bundleAttachments = [
    ...(bundle?.lecturer_feedback ?? []),
    ...(bundle?.ai_feedback ?? []),
  ].flatMap((entry) => (Array.isArray(entry?.attachments) ? entry.attachments : []));

  const safeFeedbackItems = Array.isArray(feedbackItems) ? feedbackItems : [];
  const safeAttachments = Array.isArray(attachments) ? attachments : [];

  const lecturerComments = [
    ...bundleLecturerItems,
    ...safeFeedbackItems.filter(
      (item) => item.author_type === "lecturer" || item.authorType === "lecturer"
    ),
  ];
  const aiFeedbackItems = [
    ...bundleAiItems,
    ...safeFeedbackItems.filter(
      (item) => item.author_type === "ai" || item.authorType === "ai"
    ),
  ];

  const allItemsForInsights = [...bundleAiItems, ...safeFeedbackItems];
  const aiInsights = extractInsightsAndRecommendations(allItemsForInsights);

  const mergedAttachments = [...bundleAttachments, ...safeAttachments];

  const hasAnyFeedbackContent =
    lecturerComments.length > 0 ||
    aiFeedbackItems.length > 0 ||
    aiInsights.length > 0 ||
    mergedAttachments.length > 0;

  return (
    <section
      dir="rtl"
      aria-label="משוב וקבצים מצורפים למטלה"
      className="submission-feedback-panel rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
    >
      <header className="mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">
            משוב למטלה: {assignmentTitle}
          </h2>
          <p className="text-sm text-slate-500">
            הערות מרצה, תובנות והמלצות AI וקבצי משוב מצורפים
          </p>
        </div>
      </header>

      {isLoading && (
        <p role="status" className="mb-3 text-sm text-slate-500">
          טוען משוב…
        </p>
      )}
      {error && (
        <div
          role="alert"
          className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700"
        >
          <span>{error}</span>
          {!bundleProp && assignmentId && studentId && accessToken && (
            <button
              type="button"
              onClick={() => setRetryCount((c) => c + 1)}
              className="rounded border border-rose-300 bg-white px-2.5 py-1 text-xs font-medium text-rose-800 hover:bg-rose-100"
            >
              נסה שוב
            </button>
          )}
        </div>
      )}

      {!isLoading && !error && !hasAnyFeedbackContent && (
        <div
          data-testid="feedback-empty-state"
          className="mb-4 rounded-lg border border-dashed border-slate-300 bg-slate-50 p-4 text-center text-sm text-slate-600"
        >
          {HEBREW_EMPTY_STATE}
        </div>
      )}

      <div className="submission-feedback-grid grid grid-cols-1 gap-4 md:grid-cols-2">
        <div
          aria-label="הערות מרצה"
          className="rounded-lg border border-slate-200 bg-slate-50/70 p-4"
        >
          <h3 className="mb-3 text-sm font-semibold text-slate-800">הערות המרצה</h3>
          {lecturerComments.length === 0 ? (
            <p className="text-sm text-slate-500">אין הערות מרצה להצגה עבור מטלה זו.</p>
          ) : (
            <ul className="space-y-3">
              {lecturerComments.map((comment, index) => (
                <li
                  key={comment.id ?? `lecturer-${index}`}
                  className="rounded-md border border-slate-200 bg-white p-3 text-sm text-slate-800"
                >
                  <p className="submission-feedback-multiline">
                    {comment.comment_text ?? comment.commentText ?? comment.body}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div
          aria-label="תובנות והמלצות AI"
          className="rounded-lg border border-indigo-100 bg-indigo-50/40 p-4"
        >
          <h3 className="mb-3 text-sm font-semibold text-indigo-950">
            תובנות והמלצות AI
          </h3>
          {aiFeedbackItems.length === 0 && aiInsights.length === 0 ? (
            <p className="text-sm text-slate-500">
              אין תובנות או המלצות AI זמינות עבור מטלה זו.
            </p>
          ) : (
            <div className="space-y-3">
              {aiFeedbackItems.map((entry, index) => (
                <div
                  key={entry.id ?? `ai-${index}`}
                  className="rounded-md border border-indigo-100 bg-white p-3 text-sm text-slate-800"
                >
                  <p className="submission-feedback-multiline">
                    {entry.comment_text ?? entry.commentText ?? entry.body}
                  </p>
                </div>
              ))}

              {aiInsights.length > 0 && (
                <ul className="space-y-2">
                  {aiInsights.map((point) => (
                    <li
                      key={point.id}
                      className="rounded-md border border-indigo-100 bg-white px-3 py-2 text-sm text-slate-800"
                    >
                      <span className="ml-2 inline-block rounded bg-indigo-100 px-2 py-0.5 text-xs font-medium text-indigo-800">
                        {point.kind}
                      </span>
                      <span>{point.text}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      </div>

      <div
        aria-label="קבצי משוב מצורפים"
        className="mt-4 rounded-lg border border-slate-200 bg-slate-50/50 p-4"
      >
        <h3 className="mb-3 text-sm font-semibold text-slate-800">קבצי משוב מצורפים</h3>
        {mergedAttachments.length === 0 ? (
          <p className="text-sm text-slate-500">לא צורפו קבצי משוב למטלה זו.</p>
        ) : (
          <ul className="divide-y divide-slate-200 rounded-md border border-slate-200 bg-white">
            {mergedAttachments.map((file, index) => {
              const sizeLabel = formatFileSize(file.size_bytes ?? file.sizeBytes);
              const fileName = file.file_name ?? file.fileName ?? "קובץ מצורף";
              return (
                <li
                  key={file.id ?? `att-${index}`}
                  className="flex items-center justify-between gap-3 px-3 py-2.5 text-sm"
                >
                  <div className="min-w-0">
                    <p className="truncate font-medium text-slate-900">{fileName}</p>
                    {sizeLabel && (
                      <p className="text-xs text-slate-500">{sizeLabel}</p>
                    )}
                  </div>
                  {typeof onOpenAttachment === "function" ? (
                    <button
                      type="button"
                      onClick={() => onOpenAttachment(file)}
                      className="shrink-0 rounded-md border border-slate-300 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-800 hover:bg-slate-100"
                    >
                      צפייה בקובץ
                    </button>
                  ) : (
                    <span className="shrink-0 text-xs text-slate-500">
                      {file.storage_path ?? file.storagePath ?? ""}
                    </span>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </section>
  );
}
