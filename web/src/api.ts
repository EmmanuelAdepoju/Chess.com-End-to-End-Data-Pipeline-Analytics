// The calls the site makes. Errors from the API are {"error": {"code", "message"}}
// with copy written to be shown as is.
import type { WrappedStats } from "../../pipeline/contracts/wrapped-stats";

export class ApiError extends Error {
  constructor(readonly status: number, readonly code: string, message: string) {
    super(message);
  }
}

async function post<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  let resp: Response;
  try {
    resp = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal,
    });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiError(0, "network", "We couldn't reach the server. Check your connection and try again.");
  }
  const data = await resp.json().catch(() => null);
  if (!resp.ok) {
    const err = data?.error;
    throw new ApiError(resp.status, err?.code ?? "unknown", err?.message ?? "Something went wrong. Try again.");
  }
  return data as T;
}

export const timezone = (): string => Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";

export const fetchWrapped = (username: string, year: number | undefined, signal?: AbortSignal) =>
  post<WrappedStats>("/api/wrapped", { username, tz: timezone(), ...(year ? { year } : {}) }, signal);

export const subscribe = (username: string, email: string) =>
  post<{ status: string; message: string }>("/api/subscribe", { username, email, tz: timezone() });

export type VideoStatus =
  | { status: "ready"; url: string; filename: string }
  | { status: "rendering"; expected_seconds: number };

/** Ask for the MP4; repeat the same call to poll (202 while it renders). */
export const fetchVideo = (username: string, year: number, signal?: AbortSignal) =>
  post<VideoStatus>("/api/video", { username, tz: timezone(), year }, signal);
