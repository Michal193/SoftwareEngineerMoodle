import React, { useCallback, useEffect, useState } from "react";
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

  useEffect(() => {
    if (courseId) {
      setNewCourseId(courseId);
    }
  }, [courseId]);

  const authToken = resolveAuthToken(token);

  const fetchTasks = useCallback(async () => {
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
        { headers }
      );
      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || `טעינת המשימות נכשלה (${response.status})`);
      }

      setTasks(Array.isArray(data) ? data : []);
    } catch (err) {
      setError(err.message || "לא ניתן לטעון משימות פתוחות.");
    } finally {
      setLoading(false);
    }
  }, [authToken, courseId]);

  useEffect(() => {
    fetchTasks();
  }, [fetchTasks]);

  async function handleCreateTask(e) {
    e.preventDefault();
    const trimmedTitle = title.trim();
    const trimmedCourseId = (newCourseId || courseId).trim();

    if (!trimmedTitle || !trimmedCourseId) {
      setError("כותרת ומזהה קורס נדרשים להוספת משימה.");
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
        throw new Error(data.detail || `יצירת המשימה נכשלה (${response.status})`);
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
      setError(err.message || "לא ניתן ליצור משימה.");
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
      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || `סימון המשימה נכשל (${response.status})`);
      }

      setTasks((prev) => prev.filter((task) => task.id !== taskId));
    } catch (err) {
      setError(err.message || "לא ניתן לסמן את המשימה כהושלמה.");
    } finally {
      setCompletingIds((prev) => prev.filter((id) => id !== taskId));
    }
  }

  return (
    <section className="content-page">
      <div className="action-row">
        <h2>משימות פתוחות</h2>
        <button type="button" onClick={fetchTasks} disabled={loading}>
          {loading ? "מרענן…" : "רענון"}
        </button>
      </div>
      <form onSubmit={handleCreateTask} aria-label="הוספת משימה" className="content-card action-row">
        <label>
          כותרת{" "}
          <input
            type="text"
            name="title"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="כותרת המשימה"
            required
          />
        </label>
        <label>
          קורס{" "}
          <input
            type="text"
            name="course_id"
            value={newCourseId}
            onChange={(e) => setNewCourseId(e.target.value)}
            placeholder="לדוגמה CS301"
            required
          />
        </label>
        <label>
          מועד הגשה{" "}
          <input
            type="datetime-local"
            name="due_date"
            value={dueDate}
            onChange={(e) => setDueDate(e.target.value)}
          />
        </label>
        <button type="submit" disabled={creating}>
          {creating ? "מוסיף…" : "הוספת משימה"}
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