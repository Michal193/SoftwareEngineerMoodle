import React, { useEffect, useState } from "react";
import { mockMaterials, mockTopics } from "./mockMaterials";

const API_BASE_URL = import.meta.env.VITE_API_URL || "";

export default function CourseMaterialsList({
  courseId = "course-1",
  useMock = true,
  authToken = "",
  simulateEmpty = false,
  simulateLoading = false,
}) {
  const [topics, setTopics] = useState([]);
  const [materials, setMaterials] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState("");
  const [downloadingId, setDownloadingId] = useState(null);

  useEffect(() => {
    let isCancelled = false;

    async function loadCourseMaterials() {
      setIsLoading(true);
      setErrorMessage("");

      if (simulateLoading) {
        return;
      }

      if (useMock) {
        const filteredTopics = mockTopics.filter(
          (topic) => topic.course_id === courseId
        );
        const filteredMaterials = simulateEmpty
          ? []
          : mockMaterials.filter((item) => item.course_id === courseId);

        if (!isCancelled) {
          setTopics(filteredTopics);
          setMaterials(filteredMaterials);
          setIsLoading(false);
        }
        return;
      }

      try {
        const headers = authToken
          ? { Authorization: `Bearer ${authToken}` }
          : {};

        const [topicsRes, materialsRes] = await Promise.all([
          fetch(`${API_BASE_URL}/courses/${courseId}/topics`, { headers }),
          fetch(`${API_BASE_URL}/courses/${courseId}/materials`, { headers }),
        ]);

        if (topicsRes.status === 403 || materialsRes.status === 403) {
          throw new Error("אין לך הרשאה לצפות בחומרי הלימוד של קורס זה (403).");
        }

        if (!topicsRes.ok || !materialsRes.ok) {
          throw new Error("אירעה שגיאה בטעינת חומרי הלימוד מהשרת.");
        }

        const [topicsData, materialsData] = await Promise.all([
          topicsRes.json(),
          materialsRes.json(),
        ]);

        if (!isCancelled) {
          setTopics(Array.isArray(topicsData) ? topicsData : []);
          setMaterials(Array.isArray(materialsData) ? materialsData : []);
        }
      } catch (err) {
        if (!isCancelled) {
          setErrorMessage(
            err.message || "אירעה שגיאה בטעינת חומרי הלימוד."
          );
        }
      } finally {
        if (!isCancelled) {
          setIsLoading(false);
        }
      }
    }

    loadCourseMaterials();

    return () => {
      isCancelled = true;
    };
  }, [courseId, useMock, authToken, simulateEmpty, simulateLoading]);

  async function handleDownload(material) {
    setErrorMessage("");
    setDownloadingId(material.id);

    try {
      if (useMock) {
        if (material.file_url) {
          window.open(material.file_url, "_blank", "noopener,noreferrer");
        }
        return;
      }

      const headers = authToken
        ? { Authorization: `Bearer ${authToken}` }
        : {};

      const response = await fetch(
        `${API_BASE_URL}/materials/${material.id}/download`,
        { headers }
      );

      if (response.status === 403) {
        throw new Error("אין לך הרשאה להוריד קובץ זה (403).");
      }

      if (!response.ok) {
        throw new Error("הורדת הקובץ נכשלה. נסי שוב מאוחר יותר.");
      }

      const contentType = response.headers.get("content-type") || "";
      if (contentType.includes("application/json")) {
        const data = await response.json();
        const downloadUrl = data.download_url || data.url || data.file_url;
        if (downloadUrl) {
          window.open(downloadUrl, "_blank", "noopener,noreferrer");
          return;
        }
      }

      const blob = await response.blob();
      const blobUrl = window.URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = blobUrl;
      link.download = material.file_name || "material";
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(blobUrl);
    } catch (err) {
      setErrorMessage(err.message || "שגיאה בהורדת הקובץ.");
    } finally {
      setDownloadingId(null);
    }
  }

  function formatDate(isoDate) {
    if (!isoDate) return "";
    const parsed = new Date(isoDate);
    if (Number.isNaN(parsed.getTime())) return isoDate;
    return parsed.toLocaleDateString("he-IL");
  }

  if (isLoading) {
    return <div role="status">טוען חומרי לימוד...</div>;
  }

  if (errorMessage && materials.length === 0) {
    return <div role="alert">{errorMessage}</div>;
  }

  if (materials.length === 0) {
    return <div>עדיין לא הועלו חומרי לימוד לקורס זה</div>;
  }

  return (
    <section dir="rtl" aria-label="חומרי לימוד לפי נושאים">
      {errorMessage && <div role="alert">{errorMessage}</div>}

      {topics.map((topic) => {
        const topicMaterials = materials.filter(
          (item) => item.topic_id === topic.id
        );

        return (
          <div key={topic.id}>
            <h3>{topic.title}</h3>

            {topicMaterials.length === 0 ? (
              <p>אין חומרי לימוד בנושא זה.</p>
            ) : (
              <ul>
                {topicMaterials.map((item) => (
                  <li key={item.id}>
                    <div>
                      <strong>{item.title}</strong>
                    </div>
                    <div>שם קובץ: {item.file_name}</div>
                    <div>תאריך העלאה: {formatDate(item.created_at)}</div>
                    <button
                      type="button"
                      onClick={() => handleDownload(item)}
                      disabled={downloadingId === item.id}
                    >
                      {downloadingId === item.id ? "מוריד..." : "הורדה / פתיחה"}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        );
      })}
    </section>
  );
}