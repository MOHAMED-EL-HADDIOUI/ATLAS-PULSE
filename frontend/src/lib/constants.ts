export const CATEGORY_COLORS: Record<string, string> = {
  politics: "#43D9FF",
  conflict: "#FF7A6B",
  economy: "#5ED6A0",
  society: "#B8A1FF",
  health: "#4FD1C5",
  climate: "#7DD3FC",
  disaster: "#FFB86B",
  technology: "#6EA8FE",
  energy: "#F6C76B",
  crime: "#F59E9E",
  education: "#A5B4FC",
  diplomacy: "#8FD3FF",
  sports: "#86EFAC",
  culture: "#E8B4FF",
  travel: "#93C5FD",
  science: "#7DD3FC",
  general: "#A9B8CC",
};

export const CATEGORY_KEYS = [
  "politics", "conflict", "economy", "society", "health", "climate", "disaster", "technology",
  "energy", "crime", "education", "diplomacy", "sports", "culture", "travel", "science",
];

export const PRIMARY_CATEGORIES = ["politics", "conflict", "economy", "society", "health", "climate", "disaster", "technology"];

export const MACRO_REGIONS = [
  { key: "global", name: "Global", center: [8, 22] as [number, number], zoom: 1.55 },
  { key: "africa", name: "Africa", center: [19, 3.5] as [number, number], zoom: 2.35 },
  { key: "middle-east", name: "Middle East", center: [45, 27.5] as [number, number], zoom: 3.05 },
  { key: "europe", name: "Europe", center: [12, 50] as [number, number], zoom: 3.15 },
  { key: "asia", name: "Asia", center: [96, 33] as [number, number], zoom: 2.65 },
  { key: "north-america", name: "North America", center: [-98, 42] as [number, number], zoom: 2.65 },
  { key: "south-america", name: "South America", center: [-61, -17] as [number, number], zoom: 2.75 },
  { key: "oceania", name: "Oceania", center: [146, -25] as [number, number], zoom: 3.0 },
];

export const POPULAR_COUNTRIES = ["MA", "FR", "US", "GB", "DE", "ES", "EG", "SA", "AE", "QA", "NG", "ZA", "KE", "IN", "JP", "BR", "CA", "AU"];

export const TIME_RANGES: { key: "now" | "today" | "last_7_days" | "last_30_days"; labelKey: string; hintKey: string; phrase: string }[] = [
  { key: "now", labelKey: "range.now", hintKey: "range.now.hint", phrase: "right now" },
  { key: "today", labelKey: "range.today", hintKey: "range.today.hint", phrase: "today" },
  { key: "last_7_days", labelKey: "range.last_7_days", hintKey: "range.last_7_days.hint", phrase: "this week" },
  { key: "last_30_days", labelKey: "range.last_30_days", hintKey: "range.last_30_days.hint", phrase: "this month" },
];

export const SORT_MODES: { key: "importance" | "recency"; labelKey: string }[] = [
  { key: "importance", labelKey: "search.sort.importance" },
  { key: "recency", labelKey: "search.sort.recency" },
];

export const DEFAULT_INITIAL_VIEW = { center: [8, 22] as [number, number], zoom: 1.62, bearing: 0, pitch: 0 };

export const SOURCE_TIER_LABELS: Record<number, string> = {
  1: "Established international / national",
  2: "Established regional / digital",
  3: "Unrated / unknown",
};

export const DEMO_PREFIX = "[DEMO SAMPLE]";
