import React, { useCallback, useEffect, useState } from "react";
import { SERVICES } from "../../api.js";
import AssignmentList from "./AssignmentList.jsx";

const COURSE_ID_PATTERN = /^[A-Za-z0-9_-]{1,32}$/;

const HEBREW_ERRORS = {
  load: "לא ניתן לטעון את המשימות כעת. נסו שוב מאוחר יותר.",
  create: "לא ניתן ליצור את המשימה כעת. נסו שוב מאוחר יותר.",
  complete: "לא ניתן להשלים את המשימה כעת. נסו שוב מאוחר יותר.",
  missingFields: "יש להזין כותרת ומזהה קורס.",
  invalidCourseScope: "מזהה הקורס אינו תקין או חורג מהתחום המורשה.",
};

function resolveAuthToken(explicitToken) {
  if (explicitToken) return explicitToken;
  if (typeof window !== "undefined") {
    const stored =
      window.localStorage.getItem("access_token") ||
      window.localStorage.getItem("supabase_token");
    if (stored) return stored;
  }
  return "";
}

function normalizeCourseId(rawCourseId) {
  if (typeof rawCourseId !== "string") return "";
  return rawCourseId.trim();
}

function isValidCourseId(courseId) {
  return COURSE_ID_PATTERN.test(courseId);
}

function filterTasksByScope(tasks, scopedCourseId) {
  if (!Array.isArray(tasks)) return [];
  if (!scopedCourseId) return tasks;
  return tasks.filter(
    (task) => task && String(task.course_id || "").trim() === scopedCourseId
  );
}

function sanitizeTaskError(_err, fallbackMessage) {
  return fallbackMessage;
}

async function parseJsonSafely(response) {
  try {
    return await response.json();
  } catch {
    return null;
  }
}

export default function AssignmentDashboard({ token = "", courseId = "" }) {
  const scopedCourseId = normalizeCourseId(courseId);

  const [tasks, setTasks] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [completingIds, setCompletingIds] = useState([]);

  const [title, setTitle] = useState("");
  const [newCourseId, setNewCourseId] = useState(scopedCourseId);
  const [dueDate, setDueDate] = useState("");
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    setNewCourseId(scopedCourseId);
  }, [scopedCourseId]);

  const authToken = resolveAuthToken(token);

  const fetchTasks = useCallback(async () => {
    setLoading(true);
    setError(null);

    if (scopedCourseId && !isValidCourseId(scopedCourseId)) {
      setTasks([]);
      setError(HEBREW_ERRORS.invalidCourseScope);
      setLoading(false);
      return;
    }

    try {
      const params = new URLSearchParams({ open_only: "true" });
      if (scopedCourseId) {
        params.set("course_id", scopedCourseId);
      }

      const headers = {};
      if (authToken) {
        headers.Authorization = `Bearer ${authToken}`;
      }

      const response = await fetch(
        `${SERVICES.analytics}/api/analytics/tasks?${params.toString()}`,
        { headers }
      );
      const data = await parseJsonSafely(response);

      if (!response.ok) {
        throw new Error(HEBREW_ERRORS.load);
      }

      setTasks(filterTasksByScope(data, scopedCourseId));
    } catch (err) {
      setError(sanitizeTaskError(err, HEBREW_ERRORS.load));
    } finally {
      setLoading(false);
    }
  }, [authToken, scopedCourseId]);

  useEffect(() => {
    fetchTasks();
  }, [fetchTasks]);

  async function handleCreateTask(e) {
    e.preventDefault();
    const trimmedTitle = title.trim();
    const trimmedCourseId = normalizeCourseId(newCourseId || scopedCourseId);

    if (!trimmedTitle || !trimmedCourseId) {
      setError(HEBREW_ERRORS.missingFields);
      return;
    }

    if (!isValidCourseId(trimmedCourseId)) {
      setError(HEBREW_ERRORS.invalidCourseScope);
      return;
    }

    if (scopedCourseId && trimmedCourseId !== scopedCourseId) {
      setError(HEBREW_ERRORS.invalidCourseScope);
      return;
    }

    setCreating(true);
    setError(null);

    try {
      const headers = {
        "Content-Type": "application/json",
      };
      if (authToken) {
        headers.Authorization = `Bearer ${authToken}`;
      }

      const payload = {
        title: trimmedTitle,
        course_id: trimmedCourseId,
        status: "pending",
      };
      if (dueDate) {
        payload.due_date = new Date(dueDate).toISOString();
      }

      const response = await fetch(`${SERVICES.analytics}/api/analytics/tasks`, {
        method: "POST",
        headers,
        body: JSON.stringify(payload),
      });
      const data = await parseJsonSafely(response);

      if (!response.ok) {
        throw new Error(HEBREW_ERRORS.create);
      }

      if (data && data.status !== "completed") {
        const matchesScope =
          !scopedCourseId ||
          String(data.course_id || "").trim() === scopedCourseId;
        if (matchesScope) {
          setTasks((prev) => [data, ...prev]);
        }
      }

      setTitle("");
      if (!scopedCourseId) {
        setNewCourseId("");
      }
      setDueDate("");
    } catch (err) {
      setError(sanitizeTaskError(err, HEBREW_ERRORS.create));
    } finally {
      setCreating(false);
    }
  }

  async function handleCompleteTask(taskId) {
    if (completingIds.includes(taskId)) return;

    setCompletingIds((prev) => [...prev, taskId]);
    setError(null);

    try {
      const headers = {};
      if (authToken) {
        headers.Authorization = `Bearer ${authToken}`;
      }

      const response = await fetch(
        `${SERVICES.analytics}/api/analytics/tasks/${encodeURIComponent(taskId)}/complete`,
        {
          method: "PATCH",
          headers,
        }
      );
      await parseJsonSafely(response);

      if (!response.ok) {
        throw new Error(HEBREW_ERRORS.complete);
      }

      setTasks((prev) => prev.filter((task) => task.id !== taskId));
    } catch (err) {
      setError(sanitizeTaskError(err, HEBREW_ERRORS.complete));
    } finally {
      setCompletingIds((prev) => prev.filter((id) => id !== taskId));
    }
  }

  return (
    <section
      style={{
        border: "1px solid #ccc",
        borderRadius: 8,
        padding: 16,
        marginBottom: 16,
      }}
    >
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          marginBottom: 12,
        }}
      >
        <h2 style={{ margin: 0 }}>Open Assignments</h2>
        <button
          type="button"
          onClick={fetchTasks}
          disabled={loading}
          style={{
            padding: "6px 10px",
            borderRadius: "6px",
            border: "1px solid #d1d5db",
            backgroundColor: "#f9fafb",
            cursor: loading ? "not-allowed" : "pointer",
          }}
        >
          {loading ? "Refreshing..." : "Refresh"}
        </button>
      </div>

      <form
        onSubmit={handleCreateTask}
        aria-label="Add Task"
        style={{
          display: "flex",
          flexWrap: "wrap",
          gap: 8,
          marginBottom: 16,
        }}
      >
        <label>
          Title{" "}
          <input
            type="text"
            name="title"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Assignment title"
            required
          />
        </label>
        <label>
          Course{" "}
          <input
            type="text"
            name="course_id"
            value={newCourseId}
            onChange={(e) => setNewCourseId(e.target.value)}
            placeholder="e.g. CS301"
            readOnly={Boolean(scopedCourseId)}
            required
          />
        </label>
        <label>
          Due Date{" "}
          <input
            type="datetime-local"
            name="due_date"
            value={dueDate}
            onChange={(e) => setDueDate(e.target.value)}
          />
        </label>
        <button type="submit" disabled={creating}>
          {creating ? "Adding..." : "Add Task"}
        </button>
      </form>

      <AssignmentList
        tasks={tasks}
        onComplete={handleCompleteTask}
        completingIds={completingIds}
        loading={loading}
        error={error}
      />
    </section>
  );
}
