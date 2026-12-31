import React, { useMemo, useState } from "react";

const APPROACHING_WINDOW_MS = 48 * 60 * 60 * 1000;
const STATUS_RANK = {
  in_progress: 0,
  pending: 1,
  completed: 2,
};

const FALLBACK_ERROR_MESSAGE =
  "לא ניתן לטעון את המשימות כעת. נסו שוב מאוחר יותר.";
const HEBREW_CHAR_REGEX = /[\u0590-\u05FF]/;

function sanitizeErrorDisplay(error) {
  if (!error) return null;
  if (typeof error !== "string") {
    return FALLBACK_ERROR_MESSAGE;
  }
  const trimmed = error.trim();
  if (!trimmed || !HEBREW_CHAR_REGEX.test(trimmed)) {
    return FALLBACK_ERROR_MESSAGE;
  }
  return trimmed;
}

function getDueMeta(dueDateStr) {
  if (!dueDateStr) {
    return {
      level: "normal",
      label: "No due date",
      formatted: "No deadline",
      timestamp: Infinity,
    };
  }

  const dueTime = new Date(dueDateStr).getTime();
  if (Number.isNaN(dueTime)) {
    return {
      level: "normal",
      label: "Due date",
      formatted: "Invalid date",
      timestamp: Infinity,
    };
  }

  const diffMs = dueTime - Date.now();
  const formatted = new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(dueTime));

  if (diffMs < 0) {
    return { level: "overdue", label: "Overdue", formatted, timestamp: dueTime };
  }
  if (diffMs <= APPROACHING_WINDOW_MS) {
    return {
      level: "approaching",
      label: "Due Soon",
      formatted,
      timestamp: dueTime,
    };
  }
  return { level: "normal", label: "Upcoming", formatted, timestamp: dueTime };
}

function getCardStyles(level) {
  if (level === "overdue") {
    return {
      border: "1px solid #ef4444",
      backgroundColor: "#fef2f2",
      badgeBg: "#fee2e2",
      badgeColor: "#b91c1c",
    };
  }
  if (level === "approaching") {
    return {
      border: "1px solid #f59e0b",
      backgroundColor: "#fffbeb",
      badgeBg: "#fef3c7",
      badgeColor: "#b45309",
    };
  }
  return {
    border: "1px solid #e5e7eb",
    backgroundColor: "#ffffff",
    badgeBg: "#f3f4f6",
    badgeColor: "#374151",
  };
}

function compareTasks(a, b, sortBy, direction) {
  let result = 0;

  if (sortBy === "due_date") {
    const timeA = getDueMeta(a.due_date).timestamp;
    const timeB = getDueMeta(b.due_date).timestamp;
    result = timeA - timeB;
  } else if (sortBy === "status") {
    const rankA = STATUS_RANK[a.status] ?? 99;
    const rankB = STATUS_RANK[b.status] ?? 99;
    result = rankA - rankB;
  } else if (sortBy === "course_id") {
    result = String(a.course_id || "").localeCompare(
      String(b.course_id || "")
    );
  }

  if (result === 0) {
    result = Number(a.id || 0) - Number(b.id || 0);
  }

  return direction === "asc" ? result : -result;
}

export default function AssignmentList({
  tasks = [],
  onComplete,
  completingIds = [],
  loading = false,
  error = null,
}) {
  const [sortBy, setSortBy] = useState("due_date");
  const [sortDirection, setSortDirection] = useState("asc");

  const safeTasks = Array.isArray(tasks) ? tasks : [];
  const safeCompletingIds = Array.isArray(completingIds) ? completingIds : [];
  const displayError = sanitizeErrorDisplay(error);

  const sortedOpenTasks = useMemo(() => {
    const open = safeTasks.filter((t) => t && t.status !== "completed");
    return [...open].sort((a, b) => compareTasks(a, b, sortBy, sortDirection));
  }, [safeTasks, sortBy, sortDirection]);

  if (loading) {
    return <p style={{ color: "#6b7280" }}>Loading open assignments...</p>;
  }

  if (displayError) {
    return (
      <div
        role="alert"
        style={{
          padding: "12px 14px",
          borderRadius: "8px",
          backgroundColor: "#fef2f2",
          border: "1px solid #fecaca",
          color: "#991b1b",
        }}
      >
        {displayError}
      </div>
    );
  }

  if (sortedOpenTasks.length === 0) {
    return (
      <div
        style={{
          padding: "20px",
          borderRadius: "8px",
          border: "1px dashed #d1d5db",
          color: "#6b7280",
          textAlign: "center",
        }}
      >
        No open assignments right now.
      </div>
    );
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "10px" }}>
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "flex-end",
          gap: "8px",
          flexWrap: "wrap",
          fontSize: "13px",
          color: "#374151",
        }}
      >
        <label htmlFor="assignment-sort-select" style={{ fontWeight: 600 }}>
          Sort by:
        </label>
        <select
          id="assignment-sort-select"
          value={sortBy}
          onChange={(e) => setSortBy(e.target.value)}
          style={{
            padding: "6px 10px",
            borderRadius: "6px",
            border: "1px solid #d1d5db",
            backgroundColor: "#ffffff",
            color: "#111827",
          }}
        >
          <option value="due_date">Due Date</option>
          <option value="status">Status</option>
          <option value="course_id">Course</option>
        </select>

        <button
          type="button"
          onClick={() =>
            setSortDirection((prev) => (prev === "asc" ? "desc" : "asc"))
          }
          aria-label={`Sort ${sortDirection === "asc" ? "descending" : "ascending"}`}
          style={{
            padding: "6px 10px",
            borderRadius: "6px",
            border: "1px solid #d1d5db",
            backgroundColor: "#f9fafb",
            color: "#111827",
            fontWeight: 600,
            cursor: "pointer",
          }}
        >
          {sortDirection === "asc" ? "↑ Asc" : "↓ Desc"}
        </button>
      </div>

      <ul
        style={{
          listStyle: "none",
          padding: 0,
          margin: 0,
          display: "flex",
          flexDirection: "column",
          gap: "10px",
        }}
      >
        {sortedOpenTasks.map((task) => {
          const dueMeta = getDueMeta(task.due_date);
          const styles = getCardStyles(dueMeta.level);
          const isCompleting = safeCompletingIds.includes(task.id);
          const statusLabel =
            typeof task.status === "string"
              ? task.status.replace("_", " ")
              : "pending";

          return (
            <li
              key={task.id}
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: "12px",
                padding: "12px 16px",
                borderRadius: "8px",
                border: styles.border,
                backgroundColor: styles.backgroundColor,
              }}
            >
              <div
                style={{ display: "flex", flexDirection: "column", gap: "4px" }}
              >
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: "8px",
                    flexWrap: "wrap",
                  }}
                >
                  <strong>{task.title}</strong>
                  <span
                    style={{
                      fontSize: "12px",
                      fontWeight: 600,
                      padding: "2px 8px",
                      borderRadius: "999px",
                      backgroundColor: styles.badgeBg,
                      color: styles.badgeColor,
                    }}
                  >
                    {dueMeta.label}
                  </span>
                  <span
                    style={{
                      fontSize: "12px",
                      padding: "2px 8px",
                      borderRadius: "999px",
                      backgroundColor: "#eef2ff",
                      color: "#3730a3",
                    }}
                  >
                    {task.course_id}
                  </span>
                </div>

                <div style={{ fontSize: "13px", color: "#4b5563" }}>
                  Due: <span>{dueMeta.formatted}</span> · Status:{" "}
                  <span>{statusLabel}</span>
                </div>
              </div>

              <button
                type="button"
                disabled={isCompleting || !onComplete}
                onClick={() => onComplete && onComplete(task.id)}
                style={{
                  padding: "8px 12px",
                  borderRadius: "6px",
                  border: "1px solid #16a34a",
                  backgroundColor: isCompleting ? "#86efac" : "#16a34a",
                  color: "#ffffff",
                  fontWeight: 600,
                  cursor: isCompleting ? "not-allowed" : "pointer",
                  whiteSpace: "nowrap",
                }}
              >
                {isCompleting ? "Completing..." : "Mark Done"}
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
