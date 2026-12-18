import { CATEGORY_COLORS, TIME_RANGES } from "./constants";
import { localeTag } from "./i18n";
import type { Country, ParsedQuery, Story, TimelinePoint, UiLocale } from "./types";

export function cx(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

export function categoryColor(key: string | null | undefined): string {
  return CATEGORY_COLORS[key || "general"] || CATEGORY_COLORS.general;
}

export function localizedCountryName(country: Country | null | undefined, locale: UiLocale, fallback?: string | null): string {
  if (!country) return fallback || "";
  const tr = country.translations || {};
  if (locale === "ar") return tr.ara || country.name;
  if (locale === "fr") return tr.fra || country.name;
  return country.name;
}

export function parseDate(iso: string | null | undefined): Date | null {
  if (!iso) return null;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? null : d;
}

export function formatTime(iso: string | null | undefined, tz: string | undefined, locale: UiLocale = "en", withSeconds = false): string {
  const d = parseDate(iso);
  if (!d) return "—";
  try {
    return new Intl.DateTimeFormat(localeTag(locale), {
      hour: "2-digit",
      minute: "2-digit",
      ...(withSeconds ? { second: "2-digit" as const } : {}),
      hour12: false,
      timeZone: tz || "UTC",
    }).format(d);
  } catch {
    return d.toISOString().slice(11, withSeconds ? 19 : 16);
  }
}

export function formatDate(iso: string | null | undefined, tz: string | undefined, locale: UiLocale = "en", opts: "short" | "medium" | "long" | "dateOnly" = "medium"): string {
  const d = parseDate(iso);
  if (!d) return "—";
  try {
    const base: Intl.DateTimeFormatOptions = { timeZone: tz || "UTC" };
    if (opts === "dateOnly") return new Intl.DateTimeFormat(localeTag(locale), { ...base, day: "2-digit", month: "short", year: "numeric" }).format(d);
    if (opts === "short") return new Intl.DateTimeFormat(localeTag(locale), { ...base, day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: false }).format(d);
    if (opts === "long") return new Intl.DateTimeFormat(localeTag(locale), { ...base, weekday: "short", day: "2-digit", month: "long", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }).format(d);
    return new Intl.DateTimeFormat(localeTag(locale), { ...base, day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }).format(d);
  } catch {
    return d.toISOString().slice(0, 16).replace("T", " ");
  }
}

export function formatClock(date: Date, tz: string | undefined, locale: UiLocale = "en"): string {
  try {
    return new Intl.DateTimeFormat(localeTag(locale), {
      hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false, timeZone: tz || "UTC",
    }).format(date);
  } catch {
    return date.toISOString().slice(11, 19);
  }
}

export function formatDateHeader(date: Date, tz: string | undefined, locale: UiLocale = "en"): string {
  try {
    return new Intl.DateTimeFormat(localeTag(locale), {
      weekday: "short", day: "2-digit", month: "short", year: "numeric", timeZone: tz || "UTC",
    }).format(date);
  } catch {
    return date.toISOString().slice(0, 10);
  }
}

export function formatRelative(iso: string | null | undefined, nowMs: number, locale: UiLocale = "en"): string {
  const d = parseDate(iso);
  if (!d) return "—";
  const diffSec = Math.round((nowMs - d.getTime()) / 1000);
  const abs = Math.abs(diffSec);
  const rtf = new Intl.RelativeTimeFormat(localeTag(locale), { numeric: "auto", style: "narrow" });
  const future = diffSec < 0;
  const sign = future ? 1 : -1;
  if (abs < 45) return new Intl.RelativeTimeFormat(localeTag(locale), { numeric: "auto", style: "short" }).format(0, "second");
  if (abs < 3600) return rtf.format(sign * Math.round(abs / 60), "minute");
  if (abs < 86400) return rtf.format(sign * Math.round(abs / 3600), "hour");
  if (abs < 86400 * 14) return rtf.format(sign * Math.round(abs / 86400), "day");
  return formatDate(iso, undefined, locale, "short");
}

export function formatNumber(n: number | null | undefined, locale: UiLocale = "en"): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  try {
    return new Intl.NumberFormat(localeTag(locale)).format(n);
  } catch {
    return String(n);
  }
}

export function formatCoord(lat: number | null | undefined, lon: number | null | undefined): string {
  if (lat === null || lat === undefined || lon === null || lon === undefined) return "—";
  const ns = lat >= 0 ? "N" : "S";
  const ew = lon >= 0 ? "E" : "W";
  return `${Math.abs(lat).toFixed(4)}° ${ns} · ${Math.abs(lon).toFixed(4)}° ${ew}`;
}

export function formatPercent(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined) return "—";
  return `${value.toFixed(digits)}%`;
}

export function truncate(text: string | null | undefined, max = 160): string {
  const s = (text || "").trim();
  if (s.length <= max) return s;
  return s.slice(0, max - 1).replace(/\s+\S*$/, "") + "…";
}

export function cleanTitleForDisplay(title: string): string {
  return (title || "").trim();
}

export function timeRangePhrase(range: string | null | undefined): string {
  const found = TIME_RANGES.find((r) => r.key === range);
  return found ? found.phrase : "this week";
}

export function mapParsedRangeToUi(range: string | null | undefined): "now" | "today" | "last_7_days" | "last_30_days" {
  if (range === "now") return "now";
  if (range === "today" || range === "yesterday") return "today";
  if (range === "last_30_days") return "last_30_days";
  return "last_7_days";
}

/** Build a natural-language query the backend parser reliably maps to structured filters. */
export function buildContextQuery(opts: {
  countryName?: string | null;
  cityName?: string | null;
  regionName?: string | null;
  global?: boolean;
  category?: string | null;
  timeRange?: string | null;
  limit?: number;
}): string {
  const limit = opts.limit ?? 30;
  let scope = "around the world";
  if (opts.cityName) scope = `in ${opts.cityName}`;
  else if (opts.countryName) scope = `in ${opts.countryName}`;
  else if (opts.regionName) scope = `in ${opts.regionName}`;
  else if (opts.global) scope = "around the world";
  const cat = opts.category && opts.category !== "all" ? `${opts.category} ` : "";
  const phrase = timeRangePhrase(opts.timeRange);
  return `Top ${limit} ${cat}news ${scope} ${phrase}`.replace(/\s+/g, " ").trim();
}

export function storyMatchesLocation(story: Story, locationId: string | null, cityName?: string | null): boolean {
  if (!locationId) return true;
  const loc = story.location;
  if (!loc) return false;
  if (loc.id === locationId) return true;
  if (loc.precision === "district" || loc.precision === "venue") {
    return normalizeName(loc.city || "") === normalizeName(cityName || loc.name);
  }
  return false;
}

export function normalizeName(text: string): string {
  return (text || "")
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim();
}

export function storyTimeRange(story: Story): [number, number] {
  const start = parseDate(story.published_at)?.getTime() ?? 0;
  const latest = parseDate(story.updated_at || story.latest_published_at || story.published_at)?.getTime() ?? start;
  return [start, Math.max(start, latest)];
}

export function storyFallsInBucket(story: Story, point: TimelinePoint, inclusive: boolean): boolean {
  const [start, latest] = storyTimeRange(story);
  const bStart = parseDate(point.start)?.getTime() ?? 0;
  const bEnd = parseDate(point.end)?.getTime() ?? 0;
  if (inclusive) return start < bEnd;
  // A story is in a bucket if its first publication falls inside it.
  return start >= bStart && start < bEnd;
}

export function bucketLabel(point: TimelinePoint, tz: string | undefined, locale: UiLocale, granularity: string): string {
  const d = parseDate(point.start);
  if (!d) return "";
  try {
    if (granularity === "30m" || granularity === "1h" || granularity === "2h" || granularity === "4h") {
      return new Intl.DateTimeFormat(localeTag(locale), { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: tz || "UTC" }).format(d);
    }
    if (granularity === "6h" || granularity === "12h") {
      return new Intl.DateTimeFormat(localeTag(locale), { weekday: "short", hour: "2-digit", minute: "2-digit", hour12: false, timeZone: tz || "UTC" }).format(d);
    }
    return new Intl.DateTimeFormat(localeTag(locale), { day: "2-digit", month: "short", timeZone: tz || "UTC" }).format(d);
  } catch {
    return point.start.slice(11, 16);
  }
}

export function timezoneLabel(tz: string | null | undefined): string {
  if (!tz) return "UTC";
  if (tz === "UTC") return "UTC";
  return tz.split("/").pop()?.replace(/_/g, " ") || tz;
}

export function targetLabel(parsed: ParsedQuery | null, country?: Country | null, locale: UiLocale = "en"): string {
  if (!parsed) return "";
  if (parsed.city) return parsed.city;
  if (parsed.country) return localizedCountryName(country, locale, parsed.country_name || parsed.country);
  if (parsed.region_name) return parsed.region_name;
  return "Global";
}

export function isArabicText(text: string | null | undefined): boolean {
  return Boolean(text && /[\u0600-\u06FF]/.test(text));
}
