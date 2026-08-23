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

export async function POST(request: Request) {
  const backendUrl = new URL("/set_alert/", getApiBaseUrl());
  const authorization = request.headers.get("authorization");
  const headers: Record<string, string> = {
    "Content-Type": "application/json"
  };

  if (authorization) {
    headers.Authorization = authorization;
  }

  try {
    const backendResponse = await fetch(backendUrl, {
      body: await request.text(),
      cache: "no-store",
      headers,
      method: "POST"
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