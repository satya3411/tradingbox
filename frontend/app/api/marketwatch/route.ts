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

export async function GET(request: Request) {
  const requestUrl = new URL(request.url);
  const backendUrl = new URL("/marketwatch", getApiBaseUrl());
  requestUrl.searchParams.forEach((value, key) => {
    backendUrl.searchParams.set(key, value);
  });

  const authorization = request.headers.get("authorization");
  const headers: Record<string, string> = {};
  if (authorization) {
    headers.Authorization = authorization;
  }

  try {
    const backendResponse = await fetch(backendUrl, {
      cache: "no-store",
      headers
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