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
  return import.meta.env.VITE_ANALYTICS_TOKEN || "";
}

export default function AssignmentDashboard({ token = "", courseId = "" }) {
  const [tasks, setTasks] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [completingIds, setCompletingIds] = useState([]);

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
        throw new Error(data.detail || `Failed to load assignments (${response.status})`);
      }

      setTasks(Array.isArray(data) ? data : []);
    } catch (err) {
      setError(err.message || "Unable to load open assignments.");
    } finally {
      setLoading(false);
    }
  }, [authToken, courseId]);

  useEffect(() => {
    fetchTasks();
  }, [fetchTasks]);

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
        throw new Error(data.detail || `Failed to complete assignment (${response.status})`);
      }

      setTasks((prev) => prev.filter((task) => task.id !== taskId));
    } catch (err) {
      setError(err.message || "Unable to complete assignment.");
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