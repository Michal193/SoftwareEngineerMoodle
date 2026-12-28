import React, { useMemo, useState } from "react";
import StatusMessage from "../../components/StatusMessage.jsx";

const EMPTY_COURSE_NAMES = new Map();
const courseName = (task, names) => names.get(task.course_id) || "קורס לא זמין";

const APPROACHING_WINDOW_MS = 48 * 60 * 60 * 1000;
const DEADLINE_GROUPS = [
  { level: "overdue", label: "משימות באיחור" },
  { level: "approaching", label: "משימות שמועד הגשתן קרוב" },
  { level: "normal", label: "משימות בהמשך או ללא מועד" },
];
const STATUS_RANK = {
  in_progress: 0,
  pending: 1,
  completed: 2,
};

function getDueMeta(dueDateStr) {
  if (!dueDateStr) {
    return { level: "normal", label: "ללא מועד", formatted: "לא נקבע מועד", timestamp: Infinity };
  }

  const dueTime = new Date(dueDateStr).getTime();
  if (Number.isNaN(dueTime)) {
    return { level: "normal", label: "מועד הגשה", formatted: dueDateStr, timestamp: Infinity };
  }

  const diffMs = dueTime - Date.now();
  const formatted = new Intl.DateTimeFormat("he-IL", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(dueTime));

  if (diffMs < 0) {
    return { level: "overdue", label: "באיחור", formatted, timestamp: dueTime };
  }
  if (diffMs <= APPROACHING_WINDOW_MS) {
    return { level: "approaching", label: "מועד קרוב", formatted, timestamp: dueTime };
  }
  return { level: "normal", label: "בהמשך", formatted, timestamp: dueTime };
}

function compareTasks(a, b, sortBy, direction, names) {
  let result = 0;

  if (sortBy === "due_date") {
    const timeA = getDueMeta(a.due_date).timestamp;
    const timeB = getDueMeta(b.due_date).timestamp;
    result = timeA === timeB ? 0 : timeA < timeB ? -1 : 1;
  } else if (sortBy === "status") {
    const rankA = STATUS_RANK[a.status] ?? 99;
    const rankB = STATUS_RANK[b.status] ?? 99;
    result = rankA - rankB;
  } else if (sortBy === "course_id") {
    result = courseName(a, names).localeCompare(courseName(b, names), "he-IL");
  }

  if (result === 0) {
    result = Number(a.id || 0) - Number(b.id || 0);
  }

  return direction === "asc" ? result : -result;
}

export default function AssignmentList({
  tasks = [],
  courseNames = EMPTY_COURSE_NAMES,
  onComplete,
  completingIds = [],
  loading = false,
  error = null,
}) {
  const [sortBy, setSortBy] = useState("due_date");
  const [sortDirection, setSortDirection] = useState("asc");

  const sortedOpenTasks = useMemo(() => {
    const open = tasks.filter((t) => t.status !== "completed");
    return [...open].sort((a, b) => compareTasks(a, b, sortBy, sortDirection, courseNames));
  }, [tasks, sortBy, sortDirection, courseNames]);

  if (loading) return <StatusMessage>טוען משימות פתוחות…</StatusMessage>;
  if (error) return <StatusMessage tone="error">{error}</StatusMessage>;
  if (sortedOpenTasks.length === 0) {
    return <StatusMessage tone="empty">אין משימות פתוחות כרגע.</StatusMessage>;
  }

  // Group by the same deadline metadata that controls the card color.
  const groups = new Map(DEADLINE_GROUPS.map(({ level }) => [level, []]));
  for (const task of sortedOpenTasks) {
    const dueMeta = getDueMeta(task.due_date);
    groups.get(dueMeta.level).push({ task, dueMeta });
  }

  return (
    <>
      <div className="action-row">
        <label htmlFor="assignment-sort-select">מיון לפי:</label>
        <select id="assignment-sort-select" value={sortBy} onChange={(event) => setSortBy(event.target.value)}>
          <option value="due_date">מועד הגשה</option>
          <option value="status">מצב</option>
          <option value="course_id">קורס</option>
        </select>
        <button type="button" onClick={() => setSortDirection((previous) => previous === "asc" ? "desc" : "asc")}
          aria-label={sortDirection === "asc" ? "מיון יורד" : "מיון עולה"}>
          {sortDirection === "asc" ? "↑ עולה" : "↓ יורד"}
        </button>
      </div>
      <div className="assignment-groups" role="group" aria-label="משימות פתוחות לפי דחיפות">
        {DEADLINE_GROUPS.filter(({ level }) => groups.get(level).length > 0).map(({ level, label }) => (
          <ul key={level} className="assignment-grid assignment-grid--deadline" aria-label={label} data-deadline-group={level}>
            {groups.get(level).map(({ task, dueMeta }) => {
          const isCompleting = completingIds.includes(task.id);
          return (
            <li key={task.id}>
              <article className="assignment-tile assignment-tile--details" data-deadline={dueMeta.level}>
                <strong>{task.title}</strong>
                <span className="assignment-tile__course">{courseName(task, courseNames)}</span>
                <div className="assignment-tile__meta">
                  <span className="badge">{dueMeta.label}</span>
                  <span>מועד: {dueMeta.formatted}</span>
                  <span>מצב: {({ pending: "ממתינה", in_progress: "בתהליך", completed: "הושלמה" })[task.status] ?? "לא ידוע"}</span>
                </div>
                <button type="button" disabled={isCompleting || !onComplete} onClick={() => onComplete?.(task.id)}>
                  {isCompleting ? "מסמן…" : "סימון כהושלם"}
                </button>
              </article>
            </li>
          );
            })}
          </ul>
        ))}
      </div>
    </>
  );
}
