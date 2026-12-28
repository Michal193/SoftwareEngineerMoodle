import React, { useCallback, useEffect, useMemo, useState } from "react";
import { SERVICES } from "../../api.js";
import AssignmentList from "./AssignmentList.jsx";
import { useCourseLibrary } from "../ai/useCourseLibrary.js";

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

export default function AssignmentDashboard({ token = "", courseId = "", onSessionExpired }) {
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
  const librarySession = useMemo(() => ({ access_token: authToken }), [authToken]);
  const library = useCourseLibrary(Boolean(authToken), librarySession, undefined, onSessionExpired);
  const courseNames = useMemo(() => new Map(library.courses.map(course => [course.id, course.title])), [library.courses]);
  const selectedCourseId = courseNames.has(newCourseId) ? newCourseId : "";
  const canSelectCourse = Boolean(authToken) && !library.loading && !library.error && library.courses.length > 0;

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
    const trimmedCourseId = selectedCourseId;

    if (!trimmedTitle || !trimmedCourseId || !canSelectCourse) {
      setError("יש להזין כותרת ולבחור קורס זמין להוספת משימה.");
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
        <button type="button" onClick={() => { fetchTasks(); library.reload(); }} disabled={loading || library.loading}>
          {loading || library.loading ? "מרענן…" : "רענון"}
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
          <select
            name="course_id"
            value={selectedCourseId}
            onChange={(e) => setNewCourseId(e.target.value)}
            disabled={!canSelectCourse || creating}
            required
          >
            <option value="">{library.loading ? "טוען קורסים…" : "בחירת קורס"}</option>
            {library.courses.map(course => (
              <option key={course.id} value={course.id}>{course.title}</option>
            ))}
          </select>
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
        <button type="submit" disabled={creating || !canSelectCourse || !selectedCourseId}>
          {creating ? "מוסיף…" : "הוספת משימה"}
        </button>
        {library.error && <p role="alert">לא ניתן לטעון את הקורסים. לחצו על רענון לניסיון חוזר.</p>}
        {!library.loading && !library.error && library.courses.length === 0 && (
          <p role="status">אין קורסים רשומים. ניתן להוסיף משימה לאחר שיוך לקורס.</p>
        )}
      </form>

      <AssignmentList
        tasks={tasks}
        courseNames={courseNames}
        onComplete={handleCompleteTask}
        completingIds={completingIds}
        loading={loading}
        error={error}
      />
    </section>
  );
}