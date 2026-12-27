import React from "react";
import "./SubmissionFeedbackPanel.css";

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

export default function SubmissionFeedbackPanel({
  assignmentTitle = "מטלה שהוגשה",
  feedbackItems = [],
  attachments = [],
  onOpenAttachment,
}) {
  const safeFeedbackItems = Array.isArray(feedbackItems) ? feedbackItems : [];
  const safeAttachments = Array.isArray(attachments) ? attachments : [];

  const lecturerComments = safeFeedbackItems.filter(
    (item) => item.author_type === "lecturer" || item.authorType === "lecturer"
  );
  const aiFeedbackItems = safeFeedbackItems.filter(
    (item) => item.author_type === "ai" || item.authorType === "ai"
  );

  const aiInsights = safeFeedbackItems.flatMap((item) => {
    const raw = item.ai_insights;
    if (!raw) return [];
    const insights = Array.isArray(raw.insights) ? raw.insights : [];
    const recommendations = Array.isArray(raw.recommendations) ? raw.recommendations : [];
    return [
      ...insights.map((text, idx) => ({
        id: `${item.id ?? "ai"}-insight-${idx}`,
        kind: "תובנה",
        text,
      })),
      ...recommendations.map((text, idx) => ({
        id: `${item.id ?? "ai"}-rec-${idx}`,
        kind: "המלצה",
        text,
      })),
    ];
  });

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
                    {comment.comment_text ?? comment.commentText}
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
                    {entry.comment_text ?? entry.commentText}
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
        {safeAttachments.length === 0 ? (
          <p className="text-sm text-slate-500">לא צורפו קבצי משוב למטלה זו.</p>
        ) : (
          <ul className="divide-y divide-slate-200 rounded-md border border-slate-200 bg-white">
            {safeAttachments.map((file, index) => {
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