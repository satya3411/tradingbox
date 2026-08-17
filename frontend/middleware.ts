import { NextRequest, NextResponse } from "next/server";

export function middleware(request: NextRequest) {
  if (request.method !== "POST") {
    return NextResponse.next();
  }

  const apiBaseUrl = process.env.API_BASE_URL || "http://127.0.0.1:8090";
  return NextResponse.rewrite(new URL("/signup", apiBaseUrl));
}

export const config = {
  matcher: ["/signup"]
};