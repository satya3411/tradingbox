function getPayloadMessage(payload: unknown) {
  if (payload && typeof payload === "object" && "detail" in payload) {
    const detail = (payload as { detail?: unknown }).detail;

    if (typeof detail === "string") {
      return detail;
    }

    if (Array.isArray(detail)) {
      return detail.map(String).join(", ");
    }

    if (detail !== undefined) {
      return JSON.stringify(detail);
    }
  }

  if (payload && typeof payload === "object" && "message" in payload) {
    const message = (payload as { message?: unknown }).message;

    if (typeof message === "string") {
      return message;
    }
  }

  return null;
}

function previewText(value: string) {
  const normalized = value.replace(/\s+/g, " ").trim();

  return normalized.length > 220
    ? `${normalized.slice(0, 220)}...`
    : normalized;
}

export async function readJsonResponse<T>(
  response: Response,
  fallbackMessage: string
): Promise<T> {
  const rawText = await response.text();
  let payload: unknown = null;

  if (rawText.trim()) {
    try {
      payload = JSON.parse(rawText);
    } catch {
      const message = previewText(rawText) || response.statusText || fallbackMessage;

      if (!response.ok) {
        throw new Error(`${fallbackMessage} (${response.status}): ${message}`);
      }

      throw new Error(`Server returned invalid JSON: ${message}`);
    }
  }

  if (!response.ok) {
    const detail = getPayloadMessage(payload);
    const statusText = response.statusText ? ` ${response.statusText}` : "";

    throw new Error(
      detail || `${fallbackMessage} (${response.status}${statusText})`
    );
  }

  return payload as T;
}
