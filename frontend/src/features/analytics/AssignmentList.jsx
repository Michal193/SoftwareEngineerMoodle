import React, { useMemo, useState } from "react";
import StatusMessage from "../../components/StatusMessage.jsx";

const APPROACHING_WINDOW_MS = 48 * 60 * 60 * 1000;
const STATUS_RANK = {
  in_progress: 0,
  pending: 1,
  completed: 2,
};

function getDueMeta(dueDateStr) {
  if (!dueDateStr) {
    return { level: "normal", label: "No due date", formatted: "No deadline", timestamp: Infinity };
  }

  const dueTime = new Date(dueDateStr).getTime();
  if (Number.isNaN(dueTime)) {
    return { level: "normal", label: "Due date", formatted: dueDateStr, timestamp: Infinity };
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
    return { level: "approaching", label: "Due Soon", formatted, timestamp: dueTime };
  }
  return { level: "normal", label: "Upcoming", formatted, timestamp: dueTime };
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
    result = String(a.course_id || "").localeCompare(String(b.course_id || ""));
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

  const sortedOpenTasks = useMemo(() => {
    const open = tasks.filter((t) => t.status !== "completed");
    return [...open].sort((a, b) => compareTasks(a, b, sortBy, sortDirection));
  }, [tasks, sortBy, sortDirection]);

  if (loading) return <StatusMessage>Loading open assignments...</StatusMessage>;
  if (error) return <StatusMessage tone="error">{error}</StatusMessage>;
  if (sortedOpenTasks.length === 0) {
    return <StatusMessage tone="empty">No open assignments right now.</StatusMessage>;
  }

  return (
    <>
      <div className="action-row">
        <label htmlFor="assignment-sort-select">Sort by:</label>
        <select id="assignment-sort-select" value={sortBy} onChange={(event) => setSortBy(event.target.value)}>
          <option value="due_date">Due Date</option>
          <option value="status">Status</option>
          <option value="course_id">Course</option>
        </select>
        <button type="button" onClick={() => setSortDirection((previous) => previous === "asc" ? "desc" : "asc")}
          aria-label={`Sort ${sortDirection === "asc" ? "descending" : "ascending"}`}>
          {sortDirection === "asc" ? "↑ Asc" : "↓ Desc"}
        </button>
      </div>
      <ul className="assignment-grid" aria-label="Open assignments">
        {sortedOpenTasks.map((task) => {
          const dueMeta = getDueMeta(task.due_date);
          const isCompleting = completingIds.includes(task.id);
          return (
            <li key={task.id}>
              <article className="assignment-tile assignment-tile--details" data-deadline={dueMeta.level}>
                <strong>{task.title}</strong>
                <span className="assignment-tile__course">{task.course_id}</span>
                <div className="assignment-tile__meta">
                  <span className="badge">{dueMeta.label}</span>
                  <span>Due: {dueMeta.formatted}</span>
                  <span>Status: {task.status.replace("_", " ")}</span>
                </div>
                <button type="button" disabled={isCompleting || !onComplete} onClick={() => onComplete?.(task.id)}>
                  {isCompleting ? "Completing..." : "Mark Done"}
                </button>
              </article>
            </li>
          );
        })}
      </ul>
    </>
  );
}
