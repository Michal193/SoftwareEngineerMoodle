import React, { useEffect, useState } from "react";
import { SERVICES } from "../../../api.js";
import { mockMaterials, mockTopics } from "./mockMaterials";

const MAX_FILE_SIZE_BYTES = 20 * 1024 * 1024;

function messageForStatus(status, action) {
  if (status === 403) {
    return action === "download"
      ? "אין לך הרשאה להוריד את הקובץ או שאינך רשומה לקורס (403). You are not enrolled or are unauthorized to download this file."
      : "אין לך הרשאה לצפות בחומרי הלימוד או שאינך רשומה לקורס (403). You are not enrolled or are unauthorized to view these materials.";
  }
  if (status === 503) {
    return "שירות האימות אינו זמין. הגישה נחסמה מטעמי אבטחה (503). Authentication service unavailable; access was denied (503).";
  }
  if (status === 404) {
    return "הקובץ או נקודת הקצה לא נמצאו (404). The material or download endpoint was not found (404).";
  }
  return action === "download"
    ? `הורדת הקובץ נכשלה (HTTP ${status}). File download failed (HTTP ${status}).`
    : `טעינת חומרי הלימוד נכשלה (HTTP ${status}). Loading course materials failed (HTTP ${status}).`;
}

function checkSize(sizeBytes) {
  if (Number.isFinite(sizeBytes) && sizeBytes > MAX_FILE_SIZE_BYTES) {
    throw new Error(
      "לא ניתן להוריד קובץ הגדול מ-20 MiB. Files larger than 20 MiB cannot be downloaded."
    );
  }
}

function saveBlob(blob, fileName) {
  const blobUrl = window.URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = blobUrl;
  link.download = fileName || "material";
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => window.URL.revokeObjectURL(blobUrl), 1000);
}

async function readLimitedBlob(response) {
  const reader = response.body?.getReader();
  if (!reader) {
    const blob = await response.blob();
    checkSize(blob.size);
    return blob;
  }

  const chunks = [];
  let totalBytes = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    totalBytes += value.byteLength;
    if (totalBytes > MAX_FILE_SIZE_BYTES) {
      await reader.cancel();
      checkSize(totalBytes);
    }
    chunks.push(value);
  }
  return new Blob(chunks, {
    type: response.headers.get("content-type") || "",
  });
}

async function readDownloadResponse(response, fallbackFileName) {
  if (!response.ok) {
    throw new Error(messageForStatus(response.status, "download"));
  }

  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    const data = await response.json();
    const fileName = data.file_name || fallbackFileName || "material";
    checkSize(data.file_size_bytes);

    if (!data.download_url) {
      throw new Error(
        "שרת ההורדות החזיר תשובה לא תקינה. The download service returned an invalid response."
      );
    }

    const expiresIn = Number(data.expires_in);
    const expiryMessage =
      Number.isFinite(expiresIn) && expiresIn > 0
        ? `הקישור הזמני תקף למשך ${expiresIn} שניות. Temporary link expires in ${expiresIn} seconds.`
        : "";
    const fileResponse = await fetch(data.download_url);
    if (!fileResponse.ok) {
      throw new Error(messageForStatus(fileResponse.status, "download"));
    }

    const contentLength = Number(fileResponse.headers.get("content-length"));
    checkSize(contentLength);
    const blob = await readLimitedBlob(fileResponse);
    checkSize(blob.size);
    return { blob, fileName, expiryMessage };
  }

  const contentLength = Number(response.headers.get("content-length"));
  checkSize(contentLength);
  const blob = await readLimitedBlob(response);
  checkSize(blob.size);
  const disposition = response.headers.get("content-disposition") || "";
  const dispositionMatch = disposition.match(/filename\*?=(?:UTF-8''|")?([^";]+)/i);
  const fileName = dispositionMatch
    ? decodeURIComponent(dispositionMatch[1].replace(/"$/, ""))
    : fallbackFileName || "material";
  return { blob, fileName, expiryMessage: "" };
}

export default function CourseMaterialsList({
  courseId = "course-1",
  role = "Student",
  useMock = true,
  authToken = "",
  simulateEmpty = false,
  simulateLoading = false,
}) {
  const [topics, setTopics] = useState([]);
  const [materials, setMaterials] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState("");
  const [downloadMessage, setDownloadMessage] = useState("");
  const [downloadingId, setDownloadingId] = useState(null);

  useEffect(() => {
    let isCancelled = false;
    const controller = new AbortController();

    async function loadCourseMaterials() {
      setIsLoading(true);
      setErrorMessage("");
      setDownloadMessage("");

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

      const headers = authToken
        ? { Authorization: `Bearer ${authToken}` }
        : {};
      const encodedCourseId = encodeURIComponent(courseId);

      try {
        const [topicsRes, materialsRes] = await Promise.all([
          fetch(
            `${SERVICES.courses}/api/courses/${encodedCourseId}/topics`,
            { headers, signal: controller.signal }
          ),
          fetch(
            `${SERVICES.courses}/api/courses/${encodedCourseId}/materials`,
            { headers, signal: controller.signal }
          ),
        ]);

        const failedResponse = [topicsRes, materialsRes].find(
          (response) => !response.ok
        );
        if (failedResponse) {
          throw new Error(messageForStatus(failedResponse.status, "load"));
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
        if (!isCancelled && err.name !== "AbortError") {
          setErrorMessage(
            err instanceof TypeError
              ? "שגיאת רשת בטעינת חומרי הלימוד. Network error while loading course materials."
              : err.message || "אירעה שגיאה בטעינת חומרי הלימוד."
          );
        }
      } finally {
        if (!isCancelled && !simulateLoading) {
          setIsLoading(false);
        }
      }
    }

    loadCourseMaterials();

    return () => {
      isCancelled = true;
      controller.abort();
    };
  }, [courseId, useMock, authToken, simulateEmpty, simulateLoading]);

  async function handleDownload(material) {
    setErrorMessage("");
    setDownloadMessage("");
    setDownloadingId(material.id);

    try {
      checkSize(Number(material.file_size_bytes));

      if (useMock) {
        if (material.file_url) {
          window.open(material.file_url, "_blank", "noopener,noreferrer");
          setDownloadMessage(
            `נפתח קישור הדגמה עבור ${material.file_name || material.title}. Mock download link opened.`
          );
        }
        return;
      }

      const headers = authToken
        ? { Authorization: `Bearer ${authToken}` }
        : {};
      const response = await fetch(
        `${SERVICES.courses}/api/courses/${encodeURIComponent(
          courseId
        )}/materials/${encodeURIComponent(material.id)}/download`,
        { headers }
      );
      const { blob, fileName, expiryMessage } = await readDownloadResponse(
        response,
        material.file_name
      );

      saveBlob(blob, fileName);
      setDownloadMessage(
        `הקובץ נשמר בשם ${fileName}.${expiryMessage ? ` ${expiryMessage}` : ""}`
      );
    } catch (err) {
      setErrorMessage(
        err instanceof TypeError
          ? "שגיאת רשת במהלך הורדת הקובץ. Network error while downloading the file."
          : err.message || "שגיאה בהורדת הקובץ."
      );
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

  function renderMaterial(item) {
    return (
      <li key={item.id}>
        <div>
          <strong>{item.title}</strong>
        </div>
        <div>שם קובץ: {item.file_name}</div>
        <div>תאריך העלאה: {formatDate(item.created_at)}</div>
        <div>
          גודל הקובץ:{" "}
          {item.file_size_bytes != null &&
          Number.isFinite(Number(item.file_size_bytes))
            ? `${(Number(item.file_size_bytes) / (1024 * 1024)).toFixed(2)} MiB`
            : "לא ידוע; תיבדק מגבלת 20 MiB בזמן ההורדה"}
        </div>
        <button
          type="button"
          onClick={() => handleDownload(item)}
          disabled={downloadingId === item.id}
        >
          {downloadingId === item.id ? "מוריד..." : "הורדה"}
        </button>
      </li>
    );
  }

  const unassignedMaterials = materials.filter((item) => item.topic_id === null);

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
      <p>
        תצוגת תפקיד זמנית: {role}. בחירת התפקיד אינה מעניקה הרשאות; השרת מאמת
        גישה להורדה.
      </p>
      {errorMessage && <div role="alert">{errorMessage}</div>}
      {downloadMessage && <div role="status">{downloadMessage}</div>}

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
              <ul>{topicMaterials.map(renderMaterial)}</ul>
            )}
          </div>
        );
      })}
      {unassignedMaterials.length > 0 && (
        <div>
          <h3>חומרי לימוד ללא נושא</h3>
          <ul>{unassignedMaterials.map(renderMaterial)}</ul>
        </div>
      )}
    </section>
  );
}
