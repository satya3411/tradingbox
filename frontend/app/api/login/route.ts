import { NextResponse } from "next/server";

export const dynamic = "force-dynamic";

type LoginRequest = {
  username?: unknown;
  password?: unknown;
};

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
  let body: LoginRequest;

  try {
    body = (await request.json()) as LoginRequest;
  } catch {
    return NextResponse.json(
      { detail: "Invalid login request." },
      { status: 400 }
    );
  }

  const username = typeof body.username === "string" ? body.username.trim() : "";
  const password = typeof body.password === "string" ? body.password : "";

  if (!username || !password) {
    return NextResponse.json(
      { detail: "Username and password are required." },
      { status: 400 }
    );
  }

  const formData = new URLSearchParams();
  formData.set("grant_type", "password");
  formData.set("username", username);
  formData.set("password", password);

  try {
    const backendResponse = await fetch(new URL("/token", getApiBaseUrl()), {
      method: "POST",
      headers: {
        "Content-Type": "application/x-www-form-urlencoded"
      },
      body: formData.toString(),
      cache: "no-store"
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
