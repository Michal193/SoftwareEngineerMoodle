import React, { useCallback, useEffect, useRef, useState } from "react";
import { SERVICES } from "../../api.js";
import AssignmentList from "./AssignmentList.jsx";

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

export default function AssignmentDashboard({ token = "", courseId = "" }) {
  const [tasks, setTasks] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [completingIds, setCompletingIds] = useState([]);

  const [title, setTitle] = useState("");
  const [newCourseId, setNewCourseId] = useState(courseId);
  const [dueDate, setDueDate] = useState("");
  const [creating, setCreating] = useState(false);

  const activeFetchRef = useRef(null);

  useEffect(() => {
    if (courseId) {
      setNewCourseId(courseId);
    }
  }, [courseId]);

  const authToken = resolveAuthToken(token);

  const fetchTasks = useCallback(async () => {
    if (activeFetchRef.current) {
      activeFetchRef.current.abort();
    }
    const controller = new AbortController();
    activeFetchRef.current = controller;

    setLoading(true);
    setError(null);

    try {
      const params = new URLSearchParams({ open_only: "true" });
      if (courseId) {
        params.set("course_id", courseId);
      }

      const headers = {};
      if (authToken) {
        headers.Authorization = `Bearer ${authToken}`;
      }

      const response = await fetch(
        `${SERVICES.analytics}/api/analytics/tasks?${params.toString()}`,
        { headers, signal: controller.signal }
      );
      const data = await response.json();

      if (!response.ok) {
        throw new Error("לא ניתן לטעון את המשימות כעת. נסו שוב מאוחר יותר.");
      }

      if (!controller.signal.aborted) {
        setTasks(Array.isArray(data) ? data : []);
      }
    } catch (err) {
      if (err?.name === "AbortError" || controller.signal.aborted) {
        return;
      }
      setError("לא ניתן לטעון את המשימות כעת. נסו שוב מאוחר יותר.");
    } finally {
      if (activeFetchRef.current === controller) {
        activeFetchRef.current = null;
        setLoading(false);
      }
    }
  }, [authToken, courseId]);

  useEffect(() => {
    fetchTasks();
    return () => {
      if (activeFetchRef.current) {
        activeFetchRef.current.abort();
      }
    };
  }, [fetchTasks]);

  async function handleCreateTask(e) {
    e.preventDefault();
    const trimmedTitle = title.trim();
    const trimmedCourseId = (newCourseId || courseId).trim();

    if (!trimmedTitle || !trimmedCourseId) {
      setError("יש להזין כותרת ומזהה קורס.");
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
      const data = await response.json();

      if (!response.ok) {
        throw new Error("לא ניתן ליצור את המשימה כעת. נסו שוב מאוחר יותר.");
      }

      if (data && data.status !== "completed") {
        setTasks((prev) => [data, ...prev]);
      }

      setTitle("");
      if (!courseId) {
        setNewCourseId("");
      }
      setDueDate("");
    } catch (err) {
      setError("לא ניתן ליצור את המשימה כעת. נסו שוב מאוחר יותר.");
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
      await response.json();

      if (!response.ok) {
        throw new Error("לא ניתן להשלים את המשימה כעת. נסו שוב מאוחר יותר.");
      }

      setTasks((prev) => prev.filter((task) => task.id !== taskId));
    } catch (err) {
      setError("לא ניתן להשלים את המשימה כעת. נסו שוב מאוחר יותר.");
    } finally {
      setCompletingIds((prev) => prev.filter((id) => id !== taskId));
    }
  }

  return (
    <section
      aria-busy={loading}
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
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <h2 style={{ margin: 0 }}>Open Assignments</h2>
          {loading && (
            <span
              role="status"
              aria-live="polite"
              data-testid="dashboard-loader"
              style={{ fontSize: 13, color: "#4b5563" }}
            >
              Loading…
            </span>
          )}
        </div>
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
