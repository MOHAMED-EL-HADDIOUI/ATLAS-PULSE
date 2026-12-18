"use client";

import { create } from "zustand";
import type {
  CityLocation,
  Country,
  Health,
  LocationNewsResponse,
  ParsedQuery,
  PipelineEvent,
  ProviderLive,
  ProviderStatus,
  RegionInfo,
  SearchResult,
  Story,
  StoryDetailResponse,
  StoryLocation,
  StorySourcesResponse,
  UiLocale,
} from "@/lib/types";

export type SearchStatus = "idle" | "searching" | "complete" | "error" | "cancelled";
export type TimelineFilter = { mode: "bucket" | "upto"; index: number } | null;
export type MobileSheet = "peek" | "half" | "full";
export type DetailTab = "report" | "evidence" | "ranking";
export type ModalKind = "providers" | "methodology" | "language" | null;

export type FlyTarget =
  | { type: "global"; nonce: number; instant?: boolean }
  | { type: "country"; code: string; nonce: number; instant?: boolean }
  | { type: "region"; key: string; nonce: number; instant?: boolean }
  | { type: "city"; location: CityLocation | StoryLocation; nonce: number; instant?: boolean; zoom?: number }
  | { type: "story"; story: Story; nonce: number; instant?: boolean }
  | { type: "coords"; latitude: number; longitude: number; zoom: number; nonce: number; instant?: boolean };

export interface ToastMessage {
  id: number;
  message: string;
  tone?: "info" | "error" | "success";
}

export interface AtlasState {
  // boot & reference data
  booted: boolean;
  booting: boolean;
  bootError: string | null;
  health: Health | null;
  countries: Country[];
  regions: RegionInfo[];
  providers: ProviderStatus | null;

  // interface preferences
  uiLocale: UiLocale;
  leftOpen: boolean;
  rightOpen: boolean;
  mobileSheet: MobileSheet;
  modal: ModalKind;
  toast: ToastMessage | null;

  // search pipeline
  searchStatus: SearchStatus;
  searchError: string | null;
  activeSearchId: string | null;
  result: SearchResult | null;
  partialStories: Story[] | null;
  partialUnlocated: Story[] | null;
  parsedQuery: ParsedQuery | null;
  events: PipelineEvent[];
  liveProviders: ProviderLive[];
  liveRaw: number;
  liveUnique: number | null;
  liveLocated: number | null;
  liveStories: number | null;

  // active context & filters
  selectedCountry: string | null;
  selectedRegion: string | null;
  selectedLocationId: string | null;
  selectedLocationName: string | null;
  selectedCategory: string | null;
  timeRange: "now" | "today" | "last_7_days" | "last_30_days";
  locationResult: LocationNewsResponse | null;

  // story detail
  selectedStoryId: string | null;
  selectedStory: Story | null;
  detail: StoryDetailResponse | null;
  sources: StorySourcesResponse | null;
  detailLoading: boolean;
  detailError: string | null;
  detailTab: DetailTab;

  // timeline
  timelineFilter: TimelineFilter;
  timelinePlaying: boolean;

  // map controls
  flyTarget: FlyTarget | null;
  autoRotate: boolean;
  graticule: boolean;
  labels: boolean;
  projection: "globe" | "mercator";
  mapReady: boolean;

  // primitive actions
  setUiLocale: (locale: UiLocale) => void;
  toggleLeft: () => void;
  toggleRight: () => void;
  setPanels: (left: boolean, right: boolean) => void;
  setMobileSheet: (sheet: MobileSheet) => void;
  openModal: (modal: ModalKind) => void;
  closeModal: () => void;
  showToast: (message: string, tone?: ToastMessage["tone"]) => void;
  clearToast: (id?: number) => void;
  setDetailTab: (tab: DetailTab) => void;
  setTimelineFilter: (filter: TimelineFilter) => void;
  setAutoRotate: (value: boolean) => void;
  setGraticule: (value: boolean) => void;
  setLabels: (value: boolean) => void;
  setProjection: (value: "globe" | "mercator") => void;
  setMapReady: (ready: boolean) => void;
}

export const useAtlas = create<AtlasState>((set) => ({
  booted: false,
  booting: false,
  bootError: null,
  health: null,
  countries: [],
  regions: [],
  providers: null,

  uiLocale: "en",
  leftOpen: true,
  rightOpen: true,
  mobileSheet: "half",
  modal: null,
  toast: null,

  searchStatus: "idle",
  searchError: null,
  activeSearchId: null,
  result: null,
  partialStories: null,
  partialUnlocated: null,
  parsedQuery: null,
  events: [],
  liveProviders: [],
  liveRaw: 0,
  liveUnique: null,
  liveLocated: null,
  liveStories: null,

  selectedCountry: null,
  selectedRegion: null,
  selectedLocationId: null,
  selectedLocationName: null,
  selectedCategory: null,
  timeRange: "last_7_days",
  locationResult: null,

  selectedStoryId: null,
  selectedStory: null,
  detail: null,
  sources: null,
  detailLoading: false,
  detailError: null,
  detailTab: "report",

  timelineFilter: null,
  timelinePlaying: false,

  flyTarget: null,
  autoRotate: true,
  graticule: true,
  labels: true,
  projection: "globe",
  mapReady: false,

  setUiLocale: (locale) => set({ uiLocale: locale }),
  toggleLeft: () => set((s) => ({ leftOpen: !s.leftOpen })),
  toggleRight: () => set((s) => ({ rightOpen: !s.rightOpen })),
  setPanels: (left, right) => set({ leftOpen: left, rightOpen: right }),
  setMobileSheet: (sheet) => set({ mobileSheet: sheet }),
  openModal: (modal) => set({ modal }),
  closeModal: () => set({ modal: null }),
  showToast: (message, tone = "info") => set({ toast: { id: Date.now(), message, tone } }),
  clearToast: (id) => set((s) => (!id || s.toast?.id === id ? { toast: null } : {})),
  setDetailTab: (tab) => set({ detailTab: tab }),
  setTimelineFilter: (filter) => set({ timelineFilter: filter, timelinePlaying: false }),
  setAutoRotate: (value) => set({ autoRotate: value }),
  setGraticule: (value) => set({ graticule: value }),
  setLabels: (value) => set({ labels: value }),
  setProjection: (value) => set({ projection: value }),
  setMapReady: (ready) => set({ mapReady: ready }),
}));

/** Stories that should currently be rendered on map & feed (before timeline vs. after timeline). */
export function selectCurrentStories(state: AtlasState): { located: Story[]; unlocated: Story[]; isPartial: boolean } {
  if (state.result) {
    return { located: state.result.stories, unlocated: state.result.unlocated_stories, isPartial: false };
  }
  return { located: state.partialStories || [], unlocated: state.partialUnlocated || [], isPartial: state.searchStatus === "searching" };
}

export function selectContextLabel(state: AtlasState, locale: UiLocale = "en"): string {
  if (state.selectedCountry) {
    const c = state.countries.find((x) => x.code === state.selectedCountry);
    if (c) return locale === "ar" ? c.translations.ara || c.name : locale === "fr" ? c.translations.fra || c.name : c.name;
    return state.selectedCountry;
  }
  if (state.selectedRegion) return state.selectedRegion;
  return "global";
}
