import { NextResponse } from "next/server";

export const dynamic = "force-dynamic";

async function readBackendPayload(response: Response) {
  const rawText = await response.text();

  if (!rawText.trim()) {
    return {};
  }

  try {
    return JSON.parse(rawText) as unknown;
  } catch {
    return { detail: rawText };
  }
}

function getApiBaseUrl() {
  return process.env.API_BASE_URL || "http://127.0.0.1:8090";
}

export async function DELETE(
  request: Request,
  { params }: { params: Promise<{ id: string }> }
) {
  const { id } = await params;

  if (!id) {
    return NextResponse.json({ detail: "Alert id is required." }, { status: 400 });
  }

  const backendUrl = new URL(`/alerts/${encodeURIComponent(id)}`, getApiBaseUrl());
  const authorization = request.headers.get("authorization");
  const headers: Record<string, string> = {};

  if (authorization) {
    headers.Authorization = authorization;
  }

  try {
    const backendResponse = await fetch(backendUrl, {
      cache: "no-store",
      headers,
      method: "DELETE"
    });
    const payload = await readBackendPayload(backendResponse);

    return NextResponse.json(payload, { status: backendResponse.status });
  } catch {
    return NextResponse.json(
      { detail: "Unable to reach TradingBox API." },
      { status: 502 }
    );
  }
}