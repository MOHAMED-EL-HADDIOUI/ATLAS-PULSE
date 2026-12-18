import type {
  CountriesResponse,
  Health,
  LocationNewsResponse,
  ParsedQuery,
  ProviderStatus,
  SearchResult,
  SearchStarted,
  StoryDetailResponse,
  StorySourcesResponse,
  TimelineData,
} from "./types";

export const API_BASE = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/+$/, "");

export class ApiError extends Error {
  status: number;
  code?: string;
  constructor(message: string, status: number, code?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

export function apiUrl(path: string): string {
  return `${API_BASE}${path.startsWith("/") ? path : `/${path}`}`;
}

function buildQuery(params?: Record<string, string | number | boolean | undefined | null>): string {
  if (!params) return "";
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
  }
  const s = q.toString();
  return s ? `?${s}` : "";
}

async function parseError(resp: Response): Promise<ApiError> {
  let message = `Request failed (HTTP ${resp.status})`;
  let code: string | undefined;
  try {
    const data = await resp.json();
    const detail = data?.detail;
    if (typeof detail === "string") message = detail;
    else if (detail && typeof detail === "object") {
      message = detail.message || detail.error || JSON.stringify(detail);
      code = detail.code;
    } else if (data?.error) message = data.error;
  } catch {
    // ignore non-JSON error bodies
  }
  return new ApiError(message, resp.status, code);
}

async function apiGet<T>(path: string, params?: Record<string, string | number | boolean | undefined | null>, signal?: AbortSignal): Promise<T> {
  let resp: Response;
  try {
    resp = await fetch(apiUrl(path + buildQuery(params)), { signal, headers: { Accept: "application/json" }, cache: "no-store" });
  } catch (err) {
    if ((err as Error).name === "AbortError") throw err;
    throw new ApiError("Unable to reach the ATLAS PULSE API. Is the backend running?", 0);
  }
  if (!resp.ok) throw await parseError(resp);
  return (await resp.json()) as T;
}

async function apiSend<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  let resp: Response;
  try {
    resp = await fetch(apiUrl(path), {
      method,
      signal,
      headers: { Accept: "application/json", ...(body !== undefined ? { "Content-Type": "application/json" } : {}) },
      body: body !== undefined ? JSON.stringify(body) : undefined,
      cache: "no-store",
    });
  } catch (err) {
    if ((err as Error).name === "AbortError") throw err;
    throw new ApiError("Unable to reach the ATLAS PULSE API. Is the backend running?", 0);
  }
  if (!resp.ok) throw await parseError(resp);
  return (await resp.json()) as T;
}

export interface SearchStatusResponse {
  search_id: string;
  status: string;
  cached?: boolean;
  query?: string;
  parsed_query?: ParsedQuery;
  error?: string | null;
  result?: SearchResult | null;
  created_at?: string | null;
  completed_at?: string | null;
  duration_ms?: number | null;
}

export const api = {
  health: (signal?: AbortSignal) => apiGet<Health>("/api/health", undefined, signal),
  countries: (signal?: AbortSignal) => apiGet<CountriesResponse>("/api/countries", undefined, signal),
  providers: (signal?: AbortSignal) => apiGet<ProviderStatus>("/api/providers/status", undefined, signal),
  globalNews: (params: { date_range?: string; categories?: string; limit?: number; sort?: string; language?: string; refresh?: boolean } = {}, signal?: AbortSignal) =>
    apiGet<SearchResult>("/api/news/global", { date_range: "last_7_days", limit: 30, sort: "importance", language: "en", ...params }, signal),
  countryNews: (code: string, params: Record<string, string | number | boolean | undefined> = {}, signal?: AbortSignal) =>
    apiGet<SearchResult>(`/api/countries/${code}/news`, { limit: 30, ...params }, signal),
  startSearch: (query: string, options: { force_refresh?: boolean } = {}) =>
    apiSend<SearchStarted>("POST", "/api/news/search", { query, force_refresh: Boolean(options.force_refresh) }),
  searchStatus: (searchId: string, signal?: AbortSignal) => apiGet<SearchStatusResponse>(`/api/news/search/${searchId}`, undefined, signal),
  cancelSearch: (searchId: string) => apiSend<{ cancelled: boolean; status: string }>("DELETE", `/api/news/search/${searchId}`),
  storyDetail: (storyId: string, signal?: AbortSignal) => apiGet<StoryDetailResponse>(`/api/news/${storyId}`, undefined, signal),
  storySources: (storyId: string, signal?: AbortSignal) => apiGet<StorySourcesResponse>(`/api/news/${storyId}/sources`, undefined, signal),
  locationNews: (locationId: string, params: { date_range?: string; limit?: number; categories?: string } = {}, signal?: AbortSignal) =>
    apiGet<LocationNewsResponse>(`/api/locations/${encodeURIComponent(locationId)}/news`, { date_range: "last_30_days", limit: 20, ...params }, signal),
  timeline: (params: Record<string, string | number | undefined>, signal?: AbortSignal) => apiGet<{ timeline: TimelineData }>("/api/timeline", params, signal),
};

export interface SseEvent {
  id?: string;
  event: string;
  data: Record<string, unknown>;
}

function parseSseBlock(block: string): SseEvent | null {
  const lines = block.split(/\r?\n/);
  let event = "message";
  let id: string | undefined;
  const dataLines: string[] = [];
  for (const line of lines) {
    if (!line || line.startsWith(":")) continue;
    const idx = line.indexOf(":");
    const field = idx === -1 ? line : line.slice(0, idx);
    let value = idx === -1 ? "" : line.slice(idx + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") event = value || "message";
    else if (field === "data") dataLines.push(value);
    else if (field === "id") id = value;
  }
  if (!dataLines.length) return null;
  try {
    const data = JSON.parse(dataLines.join("\n"));
    return { id, event, data: data && typeof data === "object" ? data : { value: data } };
  } catch {
    return null;
  }
}

/**
 * Consume the backend SSE stream using fetch streaming (supports AbortSignal).
 * Resolves when the stream reaches a terminal event or the server closes it.
 */
export async function streamSearch(
  searchId: string,
  handlers: { onEvent: (ev: SseEvent) => void; onOpen?: () => void; signal?: AbortSignal },
): Promise<void> {
  let resp: Response;
  try {
    resp = await fetch(apiUrl(`/api/news/search/${searchId}/stream`), {
      headers: { Accept: "text/event-stream" },
      signal: handlers.signal,
      cache: "no-store",
    });
  } catch (err) {
    if ((err as Error).name === "AbortError") return;
    throw new ApiError("Unable to open the live search stream.", 0);
  }
  if (!resp.ok) throw await parseError(resp);
  handlers.onOpen?.();
  if (!resp.body) throw new ApiError("Streaming is not supported by this browser.", 0);
  const reader = resp.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  let terminal = false;
  try {
    while (!terminal) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      // Normalise CRLF and process complete blocks.
      let sepIndex = buffer.search(/\r?\n\r?\n/);
      while (sepIndex !== -1) {
        const block = buffer.slice(0, sepIndex);
        const match = buffer.slice(sepIndex).match(/^\r?\n\r?\n/);
        buffer = buffer.slice(sepIndex + (match ? match[0].length : 2));
        const ev = parseSseBlock(block);
        if (ev) {
          handlers.onEvent(ev);
          if (ev.event === "search_completed" || ev.event === "search_error" || ev.event === "search_cancelled") {
            terminal = true;
            break;
          }
        }
        sepIndex = buffer.search(/\r?\n\r?\n/);
      }
    }
  } finally {
    try {
      await reader.cancel();
    } catch {
      // ignore
    }
  }
}
