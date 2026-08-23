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
  try {
    const backendResponse = await fetch(new URL("/mock/trade", getApiBaseUrl()), {
      body: await request.text(),
      cache: "no-store",
      headers: { "Content-Type": "application/json" },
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