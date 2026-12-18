"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Search, Heart, Download, ExternalLink, Play, SlidersHorizontal, Monitor,
  Sparkles, Star, Info, Compass, Globe, Check, X, Film, Leaf, LoaderCircle,
  Lock, Moon, Layers, Sliders, ListMusic, History, ShieldAlert, Maximize2,
  RotateCw, Settings, AlertTriangle, Eye, ArrowRight, ShieldCheck, CheckCircle2
} from "lucide-react";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from "@/components/ui/select";
import { Sheet, SheetContent, SheetTitle, SheetDescription } from "@/components/ui/sheet";
import { Dialog, DialogContent, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { Empty, EmptyTitle, EmptyDescription } from "@/components/ui/empty";
import { Toaster } from "@/components/ui/sonner";
import { toast } from "sonner";
import type { Wallpaper } from "@/lib/hub";
import type { SourceStatus } from "@/lib/sources/wallpaper-search";
import {
  COLLECTION_STORAGE_KEY,
  addToLocalCollection,
  createLocalCollection,
  deleteLocalCollection,
  parseLocalCollections,
  removeFromLocalCollection,
  serializeLocalCollections,
  type LocalCollection,
} from "@/lib/local-collections";
import { EngineConnection } from "@/components/engine-connection";
import { translateHub, type HubLanguage } from "@/lib/i18n";
import { mixRecommendations, recommendationSummary, type EngineProfile } from "@/lib/recommendations";
import {
  type LocalMediaItem, type Playlist, type HistoryEntry, type WebProject,
  type MonitorConfig, type LockscreenConfig, type ScreensaverConfig,
  type VideoOptimizerParams, type ImageOptimizerParams,
  DEFAULT_LOCAL_LIBRARY, DEFAULT_MONITORS, DEFAULT_WEB_PROJECTS,
  INITIAL_OPTIMIZER_VIDEO, INITIAL_OPTIMIZER_IMAGE,
  estimateVideoOptimization, estimateImageOptimization
} from "@/lib/local-hub";

type Item = Wallpaper & {
  favorites: number;
  votes: number;
  average: number | null;
  downloads: number;
  views: number;
  weekly: number;
  score: number | null;
  favorite: boolean;
  rating: number | null;
  external?: boolean;
};

const SOURCE_COLORS: Record<string, string> = {
  "YouTube": "#ff4242",
  "MotionBGS": "#b89aff",
  "LivelyWallpaper.app": "#5cdbcb",
  "MyLiveWallpapers": "#f29bbc",
  "MoeWalls": "#ffc87a",
  "Wallsflow": "#99b7ff",
  "Backiee": "#ff9b79",
  "VSThemes": "#b4baff",
  "Steam Workshop": "#79b3d4",
  "Wallhaven": "#9e91e8",
  "NASA Images": "#8eb8ff",
};

const CATEGORIES = ["Tous", "Anime", "Jeux", "Nature", "Ville", "Espace"];

function Choice({
  label, value, set, options, translate = (message) => message
}: {
  label: string; value: string; set: (v: string) => void; options: [string, string][];
  translate?: (message: string) => string;
}) {
  return (
    <Select value={value} onValueChange={set}>
      <SelectTrigger aria-label={label} className="filter-select">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {options.map(([v, t]) => (
          <SelectItem key={v} value={v}>{translate(t)}</SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

function Thumb({ item, className = "" }: { item: { thumbnail?: string; title: string; source?: string }; className?: string }) {
  const [failed, setFailed] = useState(false);
  return item.thumbnail && !failed ? (
    <img
      className={className}
      src={item.thumbnail}
      alt={item.title}
      loading="lazy"
      referrerPolicy="no-referrer"
      onError={() => setFailed(true)}
    />
  ) : (
    <div className={"image-fallback " + className}>
      <Film size={32} />
      <span>{item.source || "Média"}</span>
    </div>
  );
}

export default function Hub() {
  const [language, setLanguage] = useState<HubLanguage>("fr");
  const t = useCallback((message: string) => translateHub(message, language), [language]);
  useEffect(() => {
    let saved: string | null = null;
    try { saved = window.localStorage.getItem("mpvpaper-hub-language"); } catch { /* private mode */ }
    const detected = saved === "en" || saved === "fr"
      ? saved
      : navigator.language.toLowerCase().startsWith("fr") ? "fr" : "en";
    setLanguage(detected);
  }, []);
  useEffect(() => {
    document.documentElement.lang = language;
    try { window.localStorage.setItem("mpvpaper-hub-language", language); } catch { /* preference remains active for this page */ }
  }, [language]);

  // Navigation: The 9 unified functional areas
  const [mainTab, setMainTab] = useState<
    "explore" | "suggestions" | "personal" | "web" | "library" | "optimize" | "lockscreen" | "screensaver" | "monitors" | "sources"
  >("explore");

  // Catalog & Community State
  const [items, setItems] = useState<Item[]>([]);
  const [remoteItems, setRemoteItems] = useState<Item[]>([]);
  const [searchSources, setSearchSources] = useState<SourceStatus[]>([]);
  const [remoteLoading, setRemoteLoading] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [signedIn, setSignedIn] = useState(false);
  const [stats, setStats] = useState(true);

  // Filters & Search
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("Tous");
  const [source, setSource] = useState("all");
  const [resolution, setResolution] = useState("all");
  const [mode, setMode] = useState("all");
  const [sort, setSort] = useState("curated");

  // Selection & Details
  const [selected, setSelected] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);
  const [compactDetails, setCompactDetails] = useState(false);
  const [scoreInfo, setScoreInfo] = useState(false);
  const [collectionToDelete, setCollectionToDelete] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [downloadState, setDownloadState] = useState<{
    id: string; title: string; downloaded: number; total: number; canceling: boolean;
  } | null>(null);
  const downloadAbortRef = useRef<AbortController | null>(null);

  // Engine Connection
  const [engineProfile, setEngineProfile] = useState<EngineProfile | null>(null);
  const receiveProfile = useCallback((p: EngineProfile | null) => {
    setEngineProfile(p);
    if (p) setSort("curated");
  }, []);

  // 1. Local Library State
  const [localLibrary, setLocalLibrary] = useState<LocalMediaItem[]>(DEFAULT_LOCAL_LIBRARY);
  const [libraryFilter, setLibraryFilter] = useState<string>("all");

  // 2. Personal Hub Playlists & History
  const [playlists, setPlaylists] = useState<Playlist[]>([
    {
      id: "pl-chill",
      name: "Ambiance Calme & Soir",
      itemIds: ["lib-lofi-night", "lib-aurora-borealis"],
      intervalSeconds: 300,
      shuffle: false,
      createdAt: "2026-10-25T10:00:00Z",
    },
    {
      id: "pl-gaming",
      name: "Cyber & Synthwave",
      itemIds: ["lib-tokyo-neon", "web-shader-cyber"],
      intervalSeconds: 180,
      shuffle: true,
      createdAt: "2026-11-02T19:30:00Z",
    },
  ]);
  const [history, setHistory] = useState<HistoryEntry[]>([
    { id: "h1", title: "Lofi Night Study Room", source: "Bibliothèque", timestamp: "Aujourd'hui à 11:20", output: "eDP-1" },
    { id: "h2", title: "Fjord & Aurore Boréale", source: "MotionBGS", timestamp: "Hier à 18:40", output: "HDMI-A-1" },
    { id: "h3", title: "Shinjuku Rain Alley", source: "Wallsflow", timestamp: "12 nov. à 09:15", output: "eDP-1" },
  ]);
  const [newPlaylistName, setNewPlaylistName] = useState("");
  const [localCollections, setLocalCollections] = useState<LocalCollection[]>([]);
  const [collectionsReady, setCollectionsReady] = useState(false);
  const [collectionsStorageAvailable, setCollectionsStorageAvailable] = useState(true);
  const [newCollectionName, setNewCollectionName] = useState("");
  const [targetCollectionId, setTargetCollectionId] = useState("");

  // 3. Web Projects
  const [webProjects, setWebProjects] = useState<WebProject[]>(DEFAULT_WEB_PROJECTS);
  const [selectedWeb, setSelectedWeb] = useState<WebProject | null>(null);

  // 4. Content Optimizer State (Section 4 specs: manual only, 720p & 150MB initial profile)
  const [optMediaType, setOptMediaType] = useState<"video" | "image">("video");
  const [videoOptParams, setVideoOptParams] = useState<VideoOptimizerParams>(INITIAL_OPTIMIZER_VIDEO);
  const [imageOptParams, setImageOptParams] = useState<ImageOptimizerParams>(INITIAL_OPTIMIZER_IMAGE);
  const [optConfirmLossyOpen, setOptConfirmLossyOpen] = useState(false);
  const [optSourceMedia, setOptSourceMedia] = useState<LocalMediaItem>(DEFAULT_LOCAL_LIBRARY[0]);

  // IPC & Background Tasks State (Phase 2 & 3 & 5)
  const [engineConnected, setEngineConnected] = useState<boolean | null>(null);
  const [engineInfo, setEngineInfo] = useState<{ pid?: number; active_tasks_count?: number } | null>(null);
  const [engineEstimateLoading, setEngineEstimateLoading] = useState(false);
  const [engineEstimate, setEngineEstimate] = useState<any>(null);
  const [activeTask, setActiveTask] = useState<{
    id: string;
    state: string;
    progress: number;
    result?: any;
    error?: any;
  } | null>(null);

  const checkEngineStatus = useCallback(async () => {
    try {
      const res = await fetch("/api/engine", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ method: "engine.status" }),
      });
      const data = (await res.json()) as any;
      if (res.ok && data?.ok) {
        setEngineConnected(true);
        setEngineInfo(data.result);
      } else {
        setEngineConnected(false);
        setEngineInfo(null);
      }
    } catch {
      setEngineConnected(false);
      setEngineInfo(null);
    }
  }, []);

  useEffect(() => {
    void checkEngineStatus();
    const timer = setInterval(() => void checkEngineStatus(), 6000);
    return () => clearInterval(timer);
  }, [checkEngineStatus]);

  async function fetchEngineEstimate() {
    setEngineEstimateLoading(true);
    try {
      const res = await fetch("/api/engine", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          method: "media.estimate",
          params: {
            file_path: optSourceMedia.path.replace(/^~\//, ""),
            media_type: optMediaType,
            ...(optMediaType === "video" ? videoOptParams : imageOptParams),
          },
        }),
      });
      const data = (await res.json()) as any;
      if (res.ok && data?.ok) {
        setEngineEstimate(data.result.estimate);
        toast.success(t("Estimation Engine calculée avec succès."));
      } else {
        toast.info(t(data?.error?.message || "Engine hors ligne : utilisation de l'estimateur local."));
      }
    } catch {
      toast.info(t("Engine hors ligne : utilisation du calcul local."));
    } finally {
      setEngineEstimateLoading(false);
    }
  }

  async function startEngineOptimization() {
    try {
      const res = await fetch("/api/engine", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          method: "media.optimize",
          params: {
            file_path: optSourceMedia.path.replace(/^~\//, ""),
            media_type: optMediaType,
            confirmed_lossy: true,
            ...(optMediaType === "video" ? videoOptParams : imageOptParams),
          },
        }),
      });
      const data = (await res.json()) as any;
      if (res.ok && data?.ok) {
        setActiveTask({ id: data.result.task_id, state: "queued", progress: 0.0 });
        toast.success(t(`Tâche d'optimisation démarrée (ID : ${data.result.task_id})`));
        setOptConfirmLossyOpen(false);
      } else {
        toast.error(t(data?.error?.message || "Impossible de démarrer la tâche"));
      }
    } catch (e: any) {
      toast.error(t(e.message || "Erreur de connexion avec Engine"));
    }
  }

  // Poll task status while active
  useEffect(() => {
    if (!activeTask || activeTask.state === "completed" || activeTask.state === "failed" || activeTask.state === "cancelled") {
      return;
    }
    const interval = setInterval(async () => {
      try {
        const res = await fetch("/api/engine", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            method: "task.status",
            params: { task_id: activeTask.id },
          }),
        });
        const data = (await res.json()) as any;
        if (res.ok && data?.ok) {
          setActiveTask(data.result);
          if (data.result.state === "completed") {
            toast.success(t("Optimisation terminée avec succès !"));
          } else if (data.result.state === "failed") {
            toast.error(t(`Échec optimisation : ${data.result.error?.message || "Erreur inconnue"}`));
          }
        }
      } catch {
        // network polling fallback
      }
    }, 600);
    return () => clearInterval(interval);
  }, [activeTask]);

  async function cancelEngineTask() {
    if (!activeTask) return;
    try {
      const res = await fetch("/api/engine", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          method: "task.cancel",
          params: { task_id: activeTask.id },
        }),
      });
      const data = (await res.json()) as any;
      if (res.ok && data?.ok) {
        setActiveTask(data.result);
        toast.info(t("Tâche d'optimisation annulée."));
      }
    } catch {
      toast.error(t("Impossible d'annuler la tâche."));
    }
  }

  // 5. Modular Lockscreen State (Section 5 specs: Hyprland, GNOME, KDE, preview, distinct wallpaper)
  const [lockConfig, setLockConfig] = useState<LockscreenConfig>({
    adapter: "Hyprland",
    supported: true,
    toolName: "hyprlock (Debian-Hyprland)",
    wallpaperPath: "~/Vidéos/Wallpapers/aurora_fjord_4k.mp4",
    wallpaperTitle: "Fjord & Aurore Boréale",
    blurPasses: 3,
    blurSize: 7,
    previewActive: false,
    distinctFromDesktop: true,
  });

  // 6. Modular Screensaver State (Section 5 specs: modular, timeout, preview)
  const [screensaverConfig, setScreensaverConfig] = useState<ScreensaverConfig>({
    adapter: "Hyprland",
    supported: true,
    toolName: "hypridle",
    wallpaperPath: "~/Vidéos/Wallpapers/lofi_night_study.mp4",
    wallpaperTitle: "Lofi Night Study Room",
    idleDelayMinutes: 5,
    dpmsOff: true,
    previewActive: false,
  });

  // 7. Multi-Monitor State (Section 9 specs: per-monitor settings, visual preview)
  const [monitors, setMonitors] = useState<MonitorConfig[]>(DEFAULT_MONITORS);
  const [selectedMonitor, setSelectedMonitor] = useState<string>("eDP-1");

  // Load catalog
  async function load() {
    try {
      const response = await fetch("/api/catalog");
      if (!response.ok) throw new Error("Le catalogue ne répond pas.");
      const data = await response.json() as { items: Item[]; signedIn: boolean; statsAvailable: boolean };
      setItems(data.items);
      setSignedIn(data.signedIn);
      setStats(data.statsAvailable);
      setError(t(""));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Impossible de charger le catalogue.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  useEffect(() => {
    const updateLayout = () => setCompactDetails(window.matchMedia("(max-width: 1180px)").matches);
    updateLayout();
    window.addEventListener("resize", updateLayout);
    return () => window.removeEventListener("resize", updateLayout);
  }, []);

  useEffect(() => {
    const term = query.trim();
    if (term.length < 2) {
      setRemoteItems([]);
      setSearchSources([]);
      setRemoteLoading(false);
      return;
    }
    const controller = new AbortController();
    setRemoteLoading(true);
    setSearchSources([]);
    const timer = setTimeout(async () => {
      setRemoteLoading(true);
      try {
        const response = await fetch(`/api/search?q=${encodeURIComponent(term)}`, { signal: controller.signal });
        if (!response.ok) throw new Error("La recherche externe est momentanément indisponible.");
        const result = await response.json() as {
          items: Array<Wallpaper & Partial<Item>>;
          sources: SourceStatus[];
        };
        if (controller.signal.aborted) return;
        const mapped: Item[] = result.items
          .filter((item) => item.external === true)
          .map((item) => ({
            ...item,
            favorites: 0,
            votes: 0,
            average: null,
            downloads: 0,
            views: 0,
            weekly: 0,
            score: null,
            favorite: false,
            rating: null,
          }));
        setRemoteItems(mapped);
        setSearchSources(result.sources);
      } catch (reason) {
        if (!controller.signal.aborted) {
          setRemoteItems([]);
          setSearchSources([
            { id: "wallhaven", name: "Wallhaven", status: "unavailable", count: 0 },
            { id: "nasa", name: "NASA Images", status: "unavailable", count: 0 },
          ]);
        }
      } finally {
        if (!controller.signal.aborted) setRemoteLoading(false);
      }
    }, 300);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [query]);

  useEffect(() => {
    try {
      const saved = parseLocalCollections(window.localStorage.getItem(COLLECTION_STORAGE_KEY));
      setLocalCollections(saved);
      setTargetCollectionId(saved[0]?.id || "");
    } catch {
      setCollectionsStorageAvailable(false);
    } finally {
      setCollectionsReady(true);
    }
  }, []);

  useEffect(() => {
    if (!collectionsReady || !collectionsStorageAvailable) return;
    try {
      window.localStorage.setItem(COLLECTION_STORAGE_KEY, serializeLocalCollections(localCollections));
    } catch (reason) {
      const message = reason instanceof Error ? reason.message : "Le stockage local n’est pas disponible.";
      setCollectionsStorageAvailable(false);
      toast.error(t(message));
    }
  }, [collectionsReady, collectionsStorageAvailable, localCollections]);

  function resetFilters() {
    setQuery("");
    setCategory("Tous");
    setSource("all");
    setResolution("all");
    setMode("all");
    setSort("curated");
  }

  function open(w: Item) {
    setSelected(w.id);
    setPlaying(false);
    if (w.external) return;
    void fetch("/api/interactions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: w.id, action: "view" }),
    });
  }

  async function interact(w: Item, action: "favorite" | "rating", value: boolean | number) {
    if (w.external) {
      toast.info(t("Les favoris et notes du Hub sont disponibles pour les fiches de son catalogue vérifié."));
      return;
    }
    if (!signedIn) {
      toast.info(t("Connecte-toi pour retrouver tes favoris et noter les fonds."), {
        action: {
          label: "Connexion",
          onClick: () => {
            window.location.href = "/signin-with-chatgpt?return_to=%2F";
          },
        },
      });
      return;
    }
    setBusy(true);
    try {
      const r = await fetch("/api/interactions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: w.id, action, value }),
      });
      const d = await r.json() as { error?: string };
      if (!r.ok) throw new Error(d.error);
      await load();
      toast.success(
        t(action === "favorite"
          ? value
            ? "Ajouté à tes favoris"
            : "Retiré des favoris"
          : "Ta note est enregistrée")
      );
    } catch (e) {
      toast.error(t(e instanceof Error ? e.message : "Enregistrement impossible."));
    } finally {
      setBusy(false);
    }
  }

  // Filtered catalog
  const filtered = useMemo(() => {
    const q = query.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
    const list = [...items, ...remoteItems].filter(
      (w) =>
        (category === "Tous" || w.category === category) &&
        (source === "all" || w.source === source) &&
        (mode !== "direct" || w.downloadMode === "direct") &&
        (resolution === "all" ||
          (resolution === "4k" && (w.width || 0) >= 3840) ||
          (resolution === "1080" && w.height === 1080) ||
          (resolution === "light" && (w.width || 0) <= 1920 && !!w.width)) &&
        (w.external || [w.title, w.source, ...w.tags]
          .join(" ")
          .toLowerCase()
          .normalize("NFD")
          .replace(/[\u0300-\u036f]/g, "")
          .includes(q))
    );
    if (sort === "score") list.sort((a, b) => (b.score ?? -1) - (a.score ?? -1));
    if (sort === "rated") list.sort((a, b) => (b.average ?? -1) - (a.average ?? -1));
    if (sort === "downloads") list.sort((a, b) => b.downloads - a.downloads);
    if (sort === "trending") list.sort((a, b) => b.weekly - a.weekly);
    return list;
  }, [items, remoteItems, query, category, source, mode, resolution, sort]);

  const recommendations = useMemo(
    () => mixRecommendations(filtered, sort === "curated" && mainTab === "explore" ? engineProfile : null),
    [filtered, sort, mainTab, engineProfile]
  );
  const personalSuggestions = useMemo(
    () => mixRecommendations(items, engineProfile),
    [items, engineProfile]
  );

  const selectedItem = [...items, ...remoteItems].find((w) => w.id === selected);
  const directCount = items.filter((w) => w.downloadMode === "direct").length;

  // Video and Image Optimization Estimates
  const currentVideoEstimate = useMemo(() => {
    return estimateVideoOptimization(
      {
        width: optSourceMedia.resolution ? parseInt(optSourceMedia.resolution.split("x")[0]) : 1920,
        height: optSourceMedia.resolution ? parseInt(optSourceMedia.resolution.split("x")[1]) : 1080,
        sizeMB: optSourceMedia.sizeMB || 100,
        fps: optSourceMedia.fps || 30,
      },
      videoOptParams
    );
  }, [optSourceMedia, videoOptParams]);

  const currentImageEstimate = useMemo(() => {
    return estimateImageOptimization(
      {
        width: optSourceMedia.resolution ? parseInt(optSourceMedia.resolution.split("x")[0]) : 1920,
        height: optSourceMedia.resolution ? parseInt(optSourceMedia.resolution.split("x")[1]) : 1080,
        sizeMB: optSourceMedia.sizeMB || 20,
      },
      imageOptParams
    );
  }, [optSourceMedia, imageOptParams]);

  // Actions for new sections
  function handleCreatePlaylist() {
    if (!newPlaylistName.trim()) return;
    const newP: Playlist = {
      id: "pl-" + Date.now(),
      name: newPlaylistName.trim(),
      itemIds: [],
      intervalSeconds: 300,
      shuffle: false,
      createdAt: new Date().toISOString(),
    };
    setPlaylists([...playlists, newP]);
    setNewPlaylistName("");
    toast.success(t(`Playlist « ${newP.name} » créée.`));
  }

  function handleCreateCollection() {
    try {
      const next = createLocalCollection(localCollections, newCollectionName);
      setLocalCollections(next);
      setTargetCollectionId(next[next.length - 1].id);
      setNewCollectionName("");
      toast.success(t("Collection enregistrée sur cet appareil."));
    } catch (reason) {
      toast.error(t(reason instanceof Error ? reason.message : "Impossible de créer la collection."));
    }
  }

  function handleSaveToCollection(item: Item, collectionId: string) {
    if (!collectionId) {
      toast.info(t("Choisis d’abord une collection dans Hub personnel."));
      return;
    }
    try {
      const next = addToLocalCollection(localCollections, collectionId, {
        id: item.id,
        title: item.title,
        source: item.source,
        sourceUrl: item.sourceUrl,
        thumbnail: item.thumbnail || "",
        category: item.category,
        tags: item.tags,
        resolution: item.resolution,
        type: item.type,
      });
      if (next === localCollections) {
        toast.info(t("Ce fond figure déjà dans cette collection."));
        return;
      }
      setLocalCollections(next);
      toast.success(t(`Ajouté à « ${next.find((collection) => collection.id === collectionId)?.name} ».`));
    } catch (reason) {
      toast.error(t(reason instanceof Error ? reason.message : "Impossible d’ajouter ce fond."));
    }
  }

  function handleDeleteCollection(collectionId: string) {
    const next = deleteLocalCollection(localCollections, collectionId);
    setLocalCollections(next);
    if (targetCollectionId === collectionId) setTargetCollectionId(next[0]?.id || "");
  }

  function handleRemoveCollectionItem(collectionId: string, itemId: string) {
    setLocalCollections((current) => removeFromLocalCollection(current, collectionId, itemId));
  }

  function handleApplyToMonitor(monitorName: string, wallpaperTitle: string, wallpaperPath: string) {
    setMonitors(monitors.map(m => m.name === monitorName ? { ...m, wallpaperTitle, wallpaperPath } : m));
    setHistory([{
      id: "h-" + Date.now(),
      title: wallpaperTitle,
      source: "Hub",
      timestamp: "À l'instant",
      output: monitorName
    }, ...history]);
    toast.success(t(`Fond appliqué sur ${monitorName} : ${wallpaperTitle}`));
  }

  function handleExecuteOptimization() {
    toast.success(t("Optimisation préparée avec succès ! L'original reste intact."));
    setOptConfirmLossyOpen(false);
  }

  async function startCatalogDownload(item: Item) {
    if (downloadAbortRef.current || item.downloadMode !== "direct") return;
    const controller = new AbortController();
    downloadAbortRef.current = controller;
    setDownloadState({ id: item.id, title: item.title, downloaded: 0, total: 0, canceling: false });
    try {
      const response = await fetch(`/api/download?id=${encodeURIComponent(item.id)}&stream=1`, {
        signal: controller.signal,
      });
      if (!response.ok) {
        const failure: any = await response.json().catch(() => ({}));
        throw new Error(failure?.error || `Téléchargement impossible (${response.status}).`);
      }
      if (!response.body) throw new Error("La source n’a pas fourni de flux téléchargeable.");

      const total = Number(response.headers.get("content-length")) || 0;
      const filename = response.headers.get("x-download-filename") || `${item.id}.bin`;
      const reader = response.body.getReader();
      const chunks: ArrayBuffer[] = [];
      let downloaded = 0;
      while (true) {
        const part = await reader.read();
        if (part.done) break;
        downloaded += part.value.byteLength;
        chunks.push(part.value.slice().buffer as ArrayBuffer);
        setDownloadState(current => current ? { ...current, downloaded, total } : current);
      }

      const blob = new Blob(chunks, { type: response.headers.get("content-type") || "application/octet-stream" });
      const objectUrl = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = objectUrl;
      anchor.download = filename;
      anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
      void load();
      toast.success(t("Téléchargement terminé."));
    } catch (error: any) {
      if (controller.signal.aborted) toast.info(t("Téléchargement annulé; les données reçues ont été supprimées."));
      else toast.error(t(error?.message || "Le téléchargement a échoué."));
    } finally {
      if (downloadAbortRef.current === controller) downloadAbortRef.current = null;
      setDownloadState(null);
    }
  }

  function cancelCatalogDownload() {
    if (!downloadAbortRef.current || !downloadState) return;
    setDownloadState(current => current ? { ...current, canceling: true } : current);
    downloadAbortRef.current.abort();
  }

  return (
    <div className="hub">
      <Toaster theme="dark" position="bottom-right" />
      {downloadState && (
        <div className="catalog-download-toast" role="status" aria-live="polite">
          <strong>{downloadState.title}</strong>
          <div className="catalog-download-track">
            <span
              className={downloadState.total ? "is-determinate" : ""}
              style={downloadState.total ? { width: `${Math.min(100, downloadState.downloaded / downloadState.total * 100)}%` } : undefined}
            />
          </div>
          <span>
            {downloadState.total
              ? `Téléchargement ${Math.min(100, Math.round(downloadState.downloaded / downloadState.total * 100))}% · ${(downloadState.downloaded / 1048576).toFixed(1)} / ${(downloadState.total / 1048576).toFixed(1)} Mio`
              : downloadState.downloaded
                ? `Téléchargement · ${(downloadState.downloaded / 1048576).toFixed(1)} Mio`
                : "Connexion à la source…"}
          </span>
          <button className="catalog-download-cancel" onClick={cancelCatalogDownload} disabled={downloadState.canceling}>
            <X size={14} /> {downloadState.canceling ? "Annulation…" : "Annuler"}
          </button>
        </div>
      )}
      <a className="skip-link" href="#main-content">{t("Aller au contenu principal")}</a>

      {/* Top Header */}
      <header className="topbar">
        <a className="brand" href="/" aria-label={t("MPVpaper Hub, accueil")}>
          <img className="brand-symbol brand-logo" src="/mpvpaper-engine.png" width={37} height={37} alt={t("")} />
          <span>{t("mpvpaper")}<span className="brand-hub">{t("hub")}</span></span>
        </a>
        <div className="header-right">
          {engineConnected === true ? (
            <span className="linux-label" style={{ color: "#67e8a9" }} title={`Connecté au démon MPVpaper Engine (PID ${engineInfo?.pid})`}>
              <CheckCircle2 size={15} /> {t("Engine actif")} (PID {engineInfo?.pid})</span>
          ) : engineConnected === false ? (
            <span className="linux-label" style={{ color: "#8ea2b6" }} title={t("MPVpaper Engine n'est pas actif localement")}>
              <Monitor size={15} /> {t("Engine hors ligne")}</span>
          ) : (
            <span className="linux-label">
              <Monitor size={15} /> {t("Hub Linux & Affichage Hyprland")}</span>
          )}
          {signedIn ? (
            <span className="account">
              <span className="avatar">{t("M")}</span> {t("Mon espace")}</span>
          ) : (
            <a className="login" href="/signin-with-chatgpt?return_to=%2F" target="_top">
              {t("Se connecter")}</a>
          )}
          <div className="language-switch" aria-label={t("Changer de langue")}>
            <button type="button" aria-pressed={language === "fr"} onClick={() => setLanguage("fr")}>{t("FR")}</button>
            <button type="button" aria-pressed={language === "en"} onClick={() => setLanguage("en")}>{t("EN")}</button>
          </div>
        </div>
      </header>

      {/* Main Container */}
      <main className="main" id="main-content">
        {/* Unified 9 Functional Areas Navigation Bar */}
        <div className="hub-subnav">
          <button
            className={`hub-tab-btn ${mainTab === "explore" ? "active" : ""}`}
            onClick={() => setMainTab("explore")}
          >
            <Compass size={16} /> {t("1. Découverte")}</button>
          <button
            className={`hub-tab-btn ${mainTab === "suggestions" ? "active" : ""}`}
            onClick={() => setMainTab("suggestions")}
          >
            <Sparkles size={16} /> {t("2. Pour vous")}</button>
          <button
            className={`hub-tab-btn ${mainTab === "personal" ? "active" : ""}`}
            onClick={() => setMainTab("personal")}
          >
            <Heart size={16} /> {t("3. Hub personnel")}</button>
          <button
            className={`hub-tab-btn ${mainTab === "web" ? "active" : ""}`}
            onClick={() => setMainTab("web")}
          >
            <Globe size={16} /> {t("4. Projets Web")}</button>
          <button
            className={`hub-tab-btn ${mainTab === "library" ? "active" : ""}`}
            onClick={() => setMainTab("library")}
          >
            <Layers size={16} /> {t("5. Bibliothèque")}</button>
          <button
            className={`hub-tab-btn ${mainTab === "optimize" ? "active" : ""}`}
            onClick={() => setMainTab("optimize")}
          >
            <Sliders size={16} /> {t("6. Optimisation")}</button>
          <button
            className={`hub-tab-btn ${mainTab === "lockscreen" ? "active" : ""}`}
            onClick={() => setMainTab("lockscreen")}
          >
            <Lock size={16} /> {t("7. Verrouillage")}</button>
          <button
            className={`hub-tab-btn ${mainTab === "screensaver" ? "active" : ""}`}
            onClick={() => setMainTab("screensaver")}
          >
            <Moon size={16} /> {t("8. Veille")}</button>
          <button
            className={`hub-tab-btn ${mainTab === "monitors" ? "active" : ""}`}
            onClick={() => setMainTab("monitors")}
          >
            <Monitor size={16} /> {t("9. Gestion des écrans")}</button>
          <button
            className={`hub-tab-btn ${mainTab === "sources" ? "active" : ""}`}
            onClick={() => setMainTab("sources")}
          >
            <Info size={16} /> {t("Sources")}</button>
        </div>

        {/* SECTION 1: DÉCOUVERTE (Catalog, Search, Filters, Sources) */}
        {mainTab === "explore" && (
          <section>
            <div className="catalog-heading">
              <div>
                <div className="eyebrow">{t("DÉCOUVERTE & CATALOGUE VÉRIFIÉ")}</div>
                <h1>{t("Trouve ton")} <span>{t("ambiance.")}</span></h1>
                <p className="intro">{t("Des fonds animés. Plusieurs sources. Une seule interface locale.")}</p>
              </div>
              <div className="catalog-summary">
                <strong>{items.length || "—"}</strong>
                <span>{t("fonds référencés")}</span>
                <div>{directCount} {t("téléchargements directs disponibles")}</div>
              </div>
            </div>

            <EngineConnection profile={engineProfile} onProfile={receiveProfile} language={language} />

            <div className="search-row">
              <label className="searchbox">
                <Search size={21} />
                <input
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder={t("Rechercher une ambiance, un personnage, un univers…")}
                  aria-label={t("Rechercher un fond")}
                />
                {query && (
                  <button aria-label={t("Effacer la recherche")} onClick={() => setQuery("")}>
                    <X size={17} />
                  </button>
                )}
              </label>
            </div>
            {query.trim().length >= 2 && (
              <div className="search-source-status" role="status" aria-live="polite">
                {remoteLoading && <span className="searching-label"><LoaderCircle size={14} /> {t("Recherche sur plusieurs sources…")}</span>}
                {!remoteLoading && searchSources.map((entry) => (
                  <span className={`source-health ${entry.status}`} key={entry.id}>
                    {entry.status === "available" ? <CheckCircle2 size={14} /> : <AlertTriangle size={14} />}
                    {entry.name}{t(":")} {entry.status === "available" ? `${entry.count} résultat${entry.count === 1 ? "" : "s"}` : entry.status === "rate_limited" ? "limite temporaire" : entry.status === "invalid_response" ? "réponse invalide" : "indisponible"}
                  </span>
                ))}
              </div>
            )}

            <div className="category-row">
              {CATEGORIES.map((c) => (
                <button
                  key={c}
                  className={category === c ? "category active" : "category"}
                  onClick={() => setCategory(c)}
                >
                  {t(c)}
                </button>
              ))}
            </div>

            <div className="filterbar">
              <div className="filters">
                <SlidersHorizontal size={17} />
                <Choice
                  label="Source"
                  value={source}
                  set={setSource}
                  translate={t} options={[
                    ["all", "Toutes les sources"],
                    ...Array.from(new Set([...items, ...remoteItems].map((w) => w.source))).map((s) => [s, s] as [string, string]),
                  ]}
                />
                <Choice
                  label="Résolution"
                  value={resolution}
                  set={setResolution}
                  translate={t} options={[
                    ["all", "Toutes les résolutions"],
                    ["4k", "4K"],
                    ["1080", "1080p"],
                    ["light", "PC modeste · ≤ 1080p"],
                  ]}
                />
                <Choice
                  label="Téléchargement"
                  value={mode}
                  set={setMode}
                  translate={t} options={[
                    ["all", "Tous les fonds"],
                    ["direct", "Téléchargement direct"],
                  ]}
                />
              </div>
              <Choice
                label="Classement"
                value={sort}
                set={setSort}
                translate={t} options={[
                  ["curated", engineProfile ? "Mes goûts + découverte" : "Sélection du Hub"],
                  ["score", "Score MPVpaper"],
                  ["trending", "Tendance · 7 jours"],
                  ["rated", "Mieux notés"],
                  ["downloads", "Plus téléchargés"],
                ]}
              />
            </div>

            <div className={`gallery-and-details ${selectedItem && !compactDetails ? "has-details" : ""}`}>
            <div className="gallery-results">
            <div className="resultsline" id="catalogue">
              <span>
                <strong>{filtered.length}</strong> {filtered.length > 1 ? "fonds" : "fond"}{" "}
                {query ? "pour « " + query + " »" : ""}
              </span>
              <span className="results-note">
                <Check size={15} /> {t("Provenance conservée · données selon les sources")}</span>
            </div>

            {engineProfile && sort === "curated" && !loading && filtered.length > 0 && (
              <p className="mix-note" role="status">
                {recommendationSummary(
                  recommendations.items.length,
                  recommendations.personalCount,
                  recommendations.target,
                  engineProfile.preferences.length > 0
                )}
              </p>
            )}

            {!stats && !loading && (
              <div role="status" className="notice">
                {t("Les statistiques sont momentanément indisponibles. Les fiches et téléchargements restent accessibles.")}</div>
            )}

            {error && (
              <Empty>
                <EmptyTitle>{t("Le catalogue est indisponible")}</EmptyTitle>
                <EmptyDescription>{error}</EmptyDescription>
                <button className="primary-button" onClick={() => void load()}>{t("Réessayer")}</button>
              </Empty>
            )}

            {loading ? (
              <div className="wall-grid">
                {Array.from({ length: 6 }, (_, i) => (
                  <Skeleton key={i} className="h-72" />
                ))}
              </div>
            ) : !error && filtered.length === 0 ? (
              <Empty>
                <EmptyTitle>{t("Aucun fond ne correspond")}</EmptyTitle>
                <EmptyDescription>{t("Essaie une autre recherche ou enlève un filtre.")}</EmptyDescription>
                <button className="secondary-button" onClick={resetFilters}>{t("Réinitialiser les filtres")}</button>
              </Empty>
            ) : (
              <div className="wall-grid">
                {recommendations.items.map((w) => (
                  <article className="wall-card" key={w.id}>
                    <div className="wall-image">
                      <button className="image-button" onClick={() => open(w)} aria-label={"Voir " + w.title}>
                        <Thumb item={w} />
                        <span className="hover-play">
                          <Play fill="currentColor" size={23} />
                        </span>
                      </button>
                      <span className="resolution-pill">
                        {w.resolution?.includes("3840") ? "4K" : w.resolution?.includes("1920") ? "1080p" : w.resolution || (w.type === "image" ? "Image" : "Vidéo")}
                      </span>
                      <button
                        className={"favorite-button " + (w.favorite ? "is-favorite" : "")}
                        disabled={busy || !!w.external}
                        onClick={() => void interact(w, "favorite", !w.favorite)}
                        aria-label={w.external ? "Favori indisponible pour cette fiche externe" : w.favorite ? "Retirer des favoris" : "Ajouter aux favoris"}
                        title={w.external ? "Favoris du Hub indisponibles pour cette source" : undefined}
                      >
                        <Heart size={18} fill={w.favorite ? "currentColor" : "none"} />
                      </button>
                    </div>
                    <div className="wall-body">
                      {recommendations.kinds.has(w.id) && (
                        <span className={"recommendation-label " + recommendations.kinds.get(w.id)}>
                          {recommendations.kinds.get(w.id) === "personal" ? "Pour toi · Engine" : "Découverte · Hub"}
                        </span>
                      )}
                      <div className="wall-source">
                        <span style={{ color: SOURCE_COLORS[w.source] || "#a8b8cb" }}>{w.source}</span>
                        <span>
                          {w.downloadMode === "direct" ? (
                            <><Download size={13} /> {t("Direct")}</>
                          ) : (
                            <><ExternalLink size={13} /> {t("Source")}</>
                          )}
                        </span>
                      </div>
                      <button className="wall-title" onClick={() => open(w)}>
                        {w.title}
                      </button>
                      <div className="wall-meta">
                        <span>{w.category}</span>
                        <span>{w.type === "image" ? "Image" : "Vidéo"}</span>
                        {w.duration && <span>{w.duration} {t("s")}</span>}
                        {w.sizeMB && <span>{w.sizeMB} {t("Mo")}</span>}
                      </div>
                      <div className="wall-stats">
                        {w.external ? (
                          <span><Info size={14} /> {t("Statistiques MPVpaper indisponibles")}</span>
                        ) : (
                          <>
                            <span><Star size={15} />{w.average ? Number(w.average).toFixed(1) : "Nouveau"}</span>
                            <span><Download size={14} />{w.downloads.toLocaleString("fr-FR")}</span>
                            <span className={"score " + (w.score === null ? "new" : "")}>
                              {w.score === null ? "Nouveau" : w.score + "/100"}
                            </span>
                          </>
                        )}
                      </div>
                    </div>
                  </article>
                ))}
              </div>
            )}
            </div>
            {selectedItem && !compactDetails && (
              <aside className="wallpaper-details" aria-label={t("Détails du fond sélectionné")}>
                <button className="details-close" aria-label={t("Fermer les détails")} onClick={() => { setSelected(null); setPlaying(false); }}>
                  <X size={17} />
                </button>
                <div className="wallpaper-detail-preview">
                  {playing && selectedItem.previewEmbedUrl ? (
                    <iframe src={selectedItem.previewEmbedUrl} title={`Aperçu YouTube : ${selectedItem.title}`} allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" referrerPolicy="strict-origin-when-cross-origin" allowFullScreen />
                  ) : playing && selectedItem.previewUrl ? (
                    <video src={selectedItem.previewUrl} poster={selectedItem.thumbnail} controls autoPlay muted loop playsInline onError={() => { setPlaying(false); toast.error(t("Aperçu indisponible. Consulte la fiche source.")); }} />
                  ) : (
                    <>
                      <Thumb item={selectedItem} />
                      {(selectedItem.previewUrl || selectedItem.previewEmbedUrl) && <button onClick={() => setPlaying(true)}><Play size={18} fill="currentColor" /> {t("Aperçu")}</button>}
                    </>
                  )}
                </div>
                <div className="wallpaper-detail-body">
                  <span className="wallpaper-detail-source" style={{ color: SOURCE_COLORS[selectedItem.source] || "#ff7180" }}>{selectedItem.source}</span>
                  <h2>{selectedItem.title}</h2>
                  <div className="detail-tags"><span>{selectedItem.category}</span><span>{selectedItem.type === "image" ? "Image" : "Vidéo"}</span></div>
                  <div className="wallpaper-detail-specs">
                    <div><span>{t("Résolution")}</span><strong>{selectedItem.resolution || "Indisponible"}</strong></div>
                    <div><span>{t("Taille")}</span><strong>{selectedItem.sizeMB ? `${selectedItem.sizeMB} Mo` : "Indisponible"}</strong></div>
                    <div><span>{t("Auteur")}</span><strong>{selectedItem.author || "Indisponible"}</strong></div>
                  </div>
                  <div className="detail-tags">
                    {selectedItem.tags.slice(0, 8).map((tag) => <span key={tag}>{t("#")}{tag}</span>)}
                  </div>
                  <div className="wallpaper-detail-actions">
                    {selectedItem.downloadMode === "direct" ? (
                    <button className="primary-button" disabled={!!downloadState} onClick={() => void startCatalogDownload(selectedItem)}>
                      <Download size={16} /> {downloadState?.id === selectedItem.id ? "Téléchargement…" : "Télécharger"}
                    </button>
                    ) : (
                      <a className="primary-button" href={selectedItem.sourceUrl} target="_blank" rel="noopener noreferrer"><ExternalLink size={16} /> {t("Voir sur la source")}</a>
                    )}
                    <button className="secondary-button" disabled={busy || !!selectedItem.external} onClick={() => void interact(selectedItem, "favorite", !selectedItem.favorite)} title={selectedItem.external ? "Favoris indisponibles pour cette source externe" : undefined}>
                      <Heart size={16} fill={selectedItem.favorite ? "currentColor" : "none"} /> {selectedItem.favorite ? "Favori" : "Enregistrer"}
                    </button>
                  </div>
                  <div className="collection-save-row">
                    <select aria-label={t("Choisir une collection locale")} value={targetCollectionId} onChange={(event) => setTargetCollectionId(event.target.value)} disabled={!collectionsStorageAvailable}>
                      <option value="">{t("Mes collections…")}</option>
                      {localCollections.map((collection) => <option key={collection.id} value={collection.id}>{collection.name}</option>)}
                    </select>
                    <button className="secondary-button" disabled={!targetCollectionId || !collectionsStorageAvailable} onClick={() => handleSaveToCollection(selectedItem, targetCollectionId)}>
                      <Layers size={15} /> {t("Ajouter")}</button>
                  </div>
                  <p className="wallpaper-detail-note">{selectedItem.external ? "Résultat externe : le Hub affiche un aperçu et renvoie vers la publication d’origine. Les notes et favoris MPVpaper ne sont pas disponibles pour cette fiche." : selectedItem.sourcePolicy}</p>
                  <a className="detail-origin-link" href={selectedItem.sourceUrl} target="_blank" rel="noopener noreferrer"><Globe size={15} /> {t("Ouvrir la publication d’origine")} <ExternalLink size={14} /></a>
                </div>
              </aside>
            )}
            </div>
          </section>
        )}

        {/* SECTION 2: RECOMMANDATIONS LOCALES */}
        {mainTab === "suggestions" && (
          <section>
            <div className="module-header">
              <h2>{t("Pour vous · recommandations locales")}</h2>
              <p>{t("Classement déterministe basé sur les thèmes réellement fournis par MPVpaper Engine. Aucun profil simulé ni score d’affinité inventé.")}</p>
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: "20px", marginBottom: "24px" }}>
              <div style={{ background: "#131b25", border: "1px solid #283647", borderRadius: "10px", padding: "20px" }}>
                <h3 style={{ fontSize: "16px", color: "#ff8da0", display: "flex", alignItems: "center", gap: "8px" }}>
                  <Sparkles size={18} /> {engineProfile?.preferences?.length ? "Profil Engine connecté" : "Aucun profil connecté"}
                </h3>
                <p style={{ fontSize: "13px", color: "#9cb0c5", marginTop: "8px" }}>
                  {engineProfile?.preferences?.length
                    ? `${engineProfile.preferences.length} thèmes détectés dans votre bibliothèque MPVpaper Engine.`
                    : "Connecte MPVpaper Engine pour classer les résultats selon les thèmes de ta bibliothèque. Sans profil, voici la sélection générale du Hub."}
                </p>
                <div style={{ display: "flex", gap: "6px", flexWrap: "wrap", marginTop: "12px" }}>
                  {(engineProfile?.preferences?.map(p => p.tag) || []).map(tag => (
                    <span key={tag} style={{ background: "#22161c", border: "1px solid #542b36", padding: "4px 10px", borderRadius: "6px", fontSize: "12px", color: "#ffadbb" }}>
                      {t("#")}{tag}
                    </span>
                  ))}
                </div>
              </div>
              <div style={{ background: "#131b25", border: "1px solid #283647", borderRadius: "10px", padding: "20px" }}>
                <h3 style={{ fontSize: "16px", color: "#67d8c8", display: "flex", alignItems: "center", gap: "8px" }}>
                  <RotateCw size={18} /> {t("Répartition calculée")}</h3>
                <p style={{ fontSize: "13px", color: "#9cb0c5", marginTop: "8px" }}>
                  {t("L’algorithme réserve jusqu’à la moitié des places aux fonds qui correspondent aux thèmes connectés. Les places sans correspondance restent des découvertes.")}</p>
                <div style={{ display: "flex", alignItems: "center", gap: "10px", marginTop: "14px" }}>
                  <div style={{ flex: 1, height: "8px", background: "#212f40", borderRadius: "4px", overflow: "hidden", display: "flex" }}>
                    <div style={{ width: `${personalSuggestions.items.length ? personalSuggestions.personalCount / personalSuggestions.items.length * 100 : 0}%`, background: "#ff5364" }} />
                    <div style={{ flex: 1, background: "#5cdbcb" }} />
                  </div>
                  <span style={{ fontSize: "12px", color: "#cbd8e6" }}>{personalSuggestions.personalCount} {t("pour toi ·")} {personalSuggestions.items.length - personalSuggestions.personalCount} {t("découvertes")}</span>
                </div>
              </div>
            </div>

            <div className="wall-grid">
              {personalSuggestions.items.slice(0, 6).map((w) => (
                <article className="wall-card" key={w.id}>
                  <div className="wall-image">
                    <button className="image-button" onClick={() => open(w)}>
                      <Thumb item={w} />
                      <span className="hover-play"><Play fill="currentColor" size={23} /></span>
                    </button>
                    <span className="resolution-pill">{w.resolution || "HD"}</span>
                  </div>
                  <div className="wall-body">
                    <span className={`recommendation-label ${personalSuggestions.kinds.get(w.id) || "discovery"}`}>
                      {personalSuggestions.kinds.get(w.id) === "personal" ? "Correspond à tes thèmes Engine" : personalSuggestions.kinds.get(w.id) === "discovery" ? "Découverte · Hub" : "Sélection générale · Hub"}
                    </span>
                    <button className="wall-title" onClick={() => open(w)}>{w.title}</button>
                    <div className="wall-meta">
                      <span>{w.category}</span>
                      <span>{w.source}</span>
                    </div>
                  </div>
                </article>
              ))}
            </div>
          </section>
        )}

        {/* SECTION 3: HUB PERSONNEL (Playlists, Historique, Goûts) */}
        {mainTab === "personal" && (
          <section>
            <div className="module-header">
              <h2>{t("Hub personnel · Playlists, Historique & Préférences")}</h2>
              <p>{t("Gérez vos listes de lecture cycliques, vos favoris et l'historique des fonds appliqués sur votre bureau.")}</p>
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "24px" }}>
              {/* Playlists */}
              <div style={{ background: "#131b25", border: "1px solid #283647", borderRadius: "12px", padding: "24px" }}>
                <h3 style={{ fontSize: "18px", display: "flex", alignItems: "center", gap: "10px", color: "#eef2f8" }}>
                  <ListMusic size={20} color="#ff5364" /> {t("Vos Playlists locales")}</h3>
                <p style={{ fontSize: "13px", color: "#9cb0c5", margin: "6px 0 16px" }}>
                  {t("Rotation automatique configurable entre plusieurs fonds vidéos ou images.")}</p>

                <div style={{ display: "flex", gap: "8px", marginBottom: "18px" }}>
                  <input
                    value={newPlaylistName}
                    onChange={(e) => setNewPlaylistName(e.target.value)}
                    placeholder={t("Nom de la nouvelle playlist...")}
                    style={{ flex: 1, background: "#1b2533", border: "1px solid #344558", borderRadius: "7px", padding: "8px 12px", color: "#fff", fontSize: "14px" }}
                  />
                  <button className="primary-button" style={{ padding: "8px 14px" }} onClick={handleCreatePlaylist}>
                    {t("Ajouter")}</button>
                </div>

                <div style={{ display: "flex", flexDirection: "column", gap: "12px" }}>
                  {playlists.map((pl) => (
                    <div key={pl.id} style={{ background: "#1b2533", border: "1px solid #344558", borderRadius: "8px", padding: "14px", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                      <div>
                        <strong style={{ fontSize: "15px", color: "#f0f4f9" }}>{pl.name}</strong>
                        <div style={{ fontSize: "12px", color: "#8ea2b8", marginTop: "4px" }}>
                          {pl.itemIds.length} {t("fonds · Cycle toutes les")} {pl.intervalSeconds / 60} {t("min ·")} {pl.shuffle ? "Aléatoire" : "Séquentiel"}
                        </div>
                      </div>
                      <button className="secondary-button" style={{ padding: "6px 12px", fontSize: "12px" }} onClick={() => toast.success(t(`Lancement de la playlist « ${pl.name} »`))}>
                        <Play size={14} /> {t("Lancer")}</button>
                    </div>
                  ))}
                </div>
              </div>

              {/* History */}
              <div style={{ background: "#131b25", border: "1px solid #283647", borderRadius: "12px", padding: "24px" }}>
                <h3 style={{ fontSize: "18px", display: "flex", alignItems: "center", gap: "10px", color: "#eef2f8" }}>
                  <History size={20} color="#5cdbcb" /> {t("Historique d'application")}</h3>
                <p style={{ fontSize: "13px", color: "#9cb0c5", margin: "6px 0 16px" }}>
                  {t("Derniers fonds projetés sur vos écrans par MPVpaper Engine.")}</p>

                <div style={{ display: "flex", flexDirection: "column", gap: "10px" }}>
                  {history.map((h) => (
                    <div key={h.id} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", borderBottom: "1px solid #243141", paddingBottom: "10px" }}>
                      <div>
                        <div style={{ fontSize: "14px", fontWeight: 600, color: "#e2ecf5" }}>{h.title}</div>
                        <div style={{ fontSize: "12px", color: "#8da0b4" }}>
                          {t("Écran :")} <span style={{ color: "#ff8ea0" }}>{h.output}</span> {t("· Source :")} {h.source}
                        </div>
                      </div>
                      <span style={{ fontSize: "12px", color: "#74869c" }}>{h.timestamp}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
            <section className="collections-panel" aria-labelledby="collections-heading">
              <div>
                <h3 id="collections-heading"><Layers size={19} /> {t("Mes collections locales")}</h3>
                <p>{t("Les fiches sont conservées sur cet appareil ; aucun média n’est copié. Elles restent disponibles hors ligne.")}</p>
              </div>
              {!collectionsStorageAvailable && <p className="collection-storage-error" role="status">{t("Le stockage local est indisponible ou a atteint sa limite.")}</p>}
              <form className="collection-create-form" onSubmit={(event) => { event.preventDefault(); handleCreateCollection(); }}>
                <input value={newCollectionName} onChange={(event) => setNewCollectionName(event.target.value)} maxLength={60} placeholder={t("Nom de la collection")} aria-label={t("Nom de la nouvelle collection")} />
                <button className="primary-button" type="submit" disabled={!collectionsReady || !collectionsStorageAvailable || !newCollectionName.trim()}>
                  <Layers size={15} /> {t("Créer")}</button>
              </form>
              {collectionsReady && localCollections.length === 0 ? (
                <p className="collections-empty">{t("Aucune collection. Crée-en une, puis ajoute des fiches depuis le panneau de détails.")}</p>
              ) : (
                <div className="local-collections-list">
                  {localCollections.map((collection) => (
                    <article className="local-collection-card" key={collection.id}>
                      <div className="local-collection-heading">
                        <div><h4>{collection.name}</h4><span>{collection.items.length} {t("fiche")}{collection.items.length === 1 ? "" : "s"}</span></div>
                        <button type="button" className="text-button" onClick={() => setCollectionToDelete(collection.id)} aria-label={`Supprimer la collection ${collection.name}`}><X size={16} /></button>
                      </div>
                      {collection.items.length > 0 ? (
                        <div className="local-collection-items">
                          {collection.items.map((item) => (
                            <div className="local-collection-item" key={item.id}>
                              {item.thumbnail ? <img src={item.thumbnail} alt={t("")} loading="lazy" referrerPolicy="no-referrer" /> : <Film size={20} />}
                              <a href={item.sourceUrl} target="_blank" rel="noopener noreferrer"><strong>{item.title}</strong><span>{item.source}</span></a>
                              <button className="text-button" onClick={() => handleRemoveCollectionItem(collection.id, item.id)} aria-label={`Retirer ${item.title} de ${collection.name}`}><X size={15} /></button>
                            </div>
                          ))}
                        </div>
                      ) : <p className="collections-empty">{t("Cette collection est vide.")}</p>}
                    </article>
                  ))}
                </div>
              )}
            </section>
          </section>
        )}

        {/* SECTION 4: PROJETS WEB */}
        {mainTab === "web" && (
          <section>
            <div className="module-header">
              <h2>{t("Catalogue & Gestion des Projets Web (HTML5 / WebGL)")}</h2>
              <p>{t("Catalogue de fonds Web interactifs avec contrôle de sécurité et politique d'isolation CEF.")}</p>
            </div>

            <div className="notice" style={{ background: "#2b1a1c", borderColor: "#6b2c37", color: "#ffb4bd" }}>
              <ShieldAlert size={22} style={{ flexShrink: 0 }} />
              <div>
                <strong>{t("Politique d'isolation de sécurité Linux :")}</strong>
                <p style={{ fontSize: "13px", marginTop: "4px" }}>
                  {t("Conformément aux directives de sécurité MPVpaper Engine, les projets Web non vérifiés ou sans conteneurisation CEF isolée ne sont pas exécutés en arrière-plan sans validation préalable.")}</p>
              </div>
            </div>

            <div className="wall-grid">
              {webProjects.map((p) => (
                <article className="wall-card" key={p.id}>
                  <div className="wall-image">
                    <img src={p.previewUrl} alt={p.title} style={{ width: "100%", height: "100%", objectFit: "cover" }} />
                    <span className="resolution-pill">{t("HTML5 Canvas")}</span>
                  </div>
                  <div className="wall-body">
                    <div style={{ marginBottom: "8px" }}>
                      <span className={`status-badge ${p.status}`}>{p.statusLabel}</span>
                    </div>
                    <div className="wall-title">{p.title}</div>
                    <p style={{ fontSize: "12px", color: "#9cb0c5", margin: "8px 0 12px", lineHeight: "1.5" }}>
                      {p.description}
                    </p>
                    <div style={{ display: "flex", gap: "8px" }}>
                      <button className="secondary-button" style={{ flex: 1, padding: "8px", fontSize: "12px" }} onClick={() => toast.info(t(`Aperçu isolé : ${p.title}`))}>
                        <Eye size={14} /> {t("Prévisualiser")}</button>
                    </div>
                  </div>
                </article>
              ))}
            </div>
          </section>
        )}

        {/* SECTION 5: BIBLIOTHÈQUE LOCALE */}
        {mainTab === "library" && (
          <section>
            <div className="module-header">
              <h2>{t("Bibliothèque locale · Médias & Téléchargements")}</h2>
              <p>{t("Gérez vos fichiers vidéos, images, scènes interactives et médias importés localement.")}</p>
            </div>

            <div style={{ display: "flex", gap: "10px", marginBottom: "20px" }}>
              {["all", "video", "image", "scene"].map((type) => (
                <button
                  key={type}
                  className={`category ${libraryFilter === type ? "active" : ""}`}
                  onClick={() => setLibraryFilter(type)}
                >
                  {type === "all" ? "Tous les médias" : type === "video" ? "Vidéos" : type === "image" ? "Images" : "Scènes"}
                </button>
              ))}
            </div>

            <div className="wall-grid">
              {localLibrary
                .filter((item) => libraryFilter === "all" || item.type === libraryFilter)
                .map((m) => (
                  <article className="wall-card" key={m.id}>
                    <div className="wall-image">
                      <Thumb item={m} />
                      <span className="resolution-pill">{m.resolution || "HD"}</span>
                    </div>
                    <div className="wall-body">
                      <div className="wall-source">
                        <span>{m.type.toUpperCase()}</span>
                        <span>{m.sizeMB} {t("Mo")}</span>
                      </div>
                      <div className="wall-title">{m.title}</div>
                      <div style={{ fontSize: "12px", color: "#798c9f", marginTop: "6px", fontFamily: "monospace" }}>
                        {m.path}
                      </div>
                      <div style={{ display: "flex", gap: "8px", marginTop: "14px" }}>
                        <button
                          className="primary-button"
                          style={{ flex: 1, padding: "8px 12px", fontSize: "12px" }}
                          onClick={() => handleApplyToMonitor("eDP-1", m.title, m.path)}
                        >
                          <Play size={14} /> {t("Appliquer")}</button>
                        <button
                          className="secondary-button"
                          style={{ padding: "8px 12px", fontSize: "12px" }}
                          onClick={() => {
                            setOptSourceMedia(m);
                            setOptMediaType(m.type === "image" ? "image" : "video");
                            setMainTab("optimize");
                            toast.info(t(`Média chargé dans l'Optimiseur : ${m.title}`));
                          }}
                        >
                          <Sliders size={14} /> {t("Optimiser")}</button>
                      </div>
                    </div>
                  </article>
                ))}
            </div>
          </section>
        )}

        {/* SECTION 6: OPTIMISATION (Section 4 specs: manual only, 720p/150MB initial profile) */}
        {mainTab === "optimize" && (
          <section>
            <div className="module-header">
              <h2>{t("Préparation & Optimisation manuelle des contenus")}</h2>
              <p>
                {t("Règle stricte :")} <strong>{t("aucune détection automatique du matériel")}</strong>{t(". Vous contrôlez manuellement tous les paramètres. Profil initial personnalisé :")}<strong>{t("720p et 150 Mo max")}</strong>{t(". Les originaux ne sont jamais écrasés.")}</p>
            </div>

            <div className="optimizer-layout">
              {/* Controls */}
              <div className="optimizer-form">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <div style={{ fontSize: "14px", color: "#9bb0c5" }}>
                    {t("Fichier source :")} <strong style={{ color: "#fff" }}>{optSourceMedia.title}</strong> {t("(")}{optSourceMedia.sizeMB} {t("Mo)")}</div>
                  <div style={{ display: "flex", gap: "8px" }}>
                    <button
                      className={`category ${optMediaType === "video" ? "active" : ""}`}
                      onClick={() => setOptMediaType("video")}
                    >
                      {t("Vidéo")}</button>
                    <button
                      className={`category ${optMediaType === "image" ? "active" : ""}`}
                      onClick={() => setOptMediaType("image")}
                    >
                      {t("Image")}</button>
                  </div>
                </div>

                {optMediaType === "video" ? (
                  <>
                    <div className="optimizer-field">
                      <label>{t("Résolution cible")}</label>
                      <Choice
                        label="Résolution"
                        value={videoOptParams.resolution}
                        set={(v) => setVideoOptParams({ ...videoOptParams, resolution: v as any })}
                        translate={t} options={[
                          ["original", "Résolution originale"],
                          ["4k", "4K (3840x2160)"],
                          ["1440p", "1440p (2560x1440)"],
                          ["1080p", "1080p (1920x1080)"],
                          ["720p", "720p (1280x720) · Profil par défaut"],
                        ]}
                      />
                      <span className="field-hint">{t("La réduction de résolution réduit les dimensions en pixels indépendamment de la compression.")}</span>
                    </div>

                    <div className="optimizer-field">
                      <label>{t("Cadence d'images (FPS)")}</label>
                      <Choice
                        label="FPS"
                        value={videoOptParams.fps}
                        set={(v) => setVideoOptParams({ ...videoOptParams, fps: v as any })}
                        translate={t} options={[
                          ["original", "FPS original"],
                          ["60", "60 FPS"],
                          ["30", "30 FPS"],
                          ["24", "24 FPS (Cinématique)"],
                        ]}
                      />
                    </div>

                    <div className="optimizer-field">
                      <label>{t("Codec vidéo")}</label>
                      <Choice
                        label="Codec"
                        value={videoOptParams.codec}
                        set={(v) => setVideoOptParams({ ...videoOptParams, codec: v as any })}
                        translate={t} options={[
                          ["h264", "H.264 (Compatibilité maximale)"],
                          ["hevc", "H.265 / HEVC (Haute efficacité si compatible)"],
                        ]}
                      />
                    </div>

                    <div className="optimizer-field">
                      <label>{t("Niveau de compression (CRF)")}</label>
                      <Choice
                        label="Compression"
                        value={videoOptParams.compression}
                        set={(v) => setVideoOptParams({ ...videoOptParams, compression: v as any })}
                        translate={t} options={[
                          ["weak", "Faible (Qualité maximale)"],
                          ["medium", "Moyenne (Équilibré)"],
                          ["strong", "Forte (Gain de poids maximal)"],
                        ]}
                      />
                    </div>

                    <div className="optimizer-field">
                      <label>{t("Taille cible maximale (Mo)")}</label>
                      <input
                        type="number"
                        min="10"
                        max="1000"
                        value={videoOptParams.targetMaxMB}
                        onChange={(e) => setVideoOptParams({ ...videoOptParams, targetMaxMB: Number(e.target.value) || 150 })}
                        style={{ background: "#1a2432", border: "1px solid #2e3d50", borderRadius: "8px", padding: "10px", color: "#fff" }}
                      />
                      <span className="field-hint">{t("Plafond fixé par le profil (défaut : 150 Mo).")}</span>
                    </div>
                  </>
                ) : (
                  <>
                    <div className="optimizer-field">
                      <label>{t("Résolution de l'image")}</label>
                      <Choice
                        label="Résolution"
                        value={imageOptParams.resolution}
                        set={(v) => setImageOptParams({ ...imageOptParams, resolution: v as any })}
                        translate={t} options={[
                          ["original", "Résolution originale"],
                          ["4k", "4K (3840x2160)"],
                          ["1440p", "1440p (2560x1440)"],
                          ["1080p", "1080p (1920x1080)"],
                          ["720p", "720p (1280x720) · Profil par défaut"],
                        ]}
                      />
                    </div>

                    <div className="optimizer-field">
                      <label>{t("Format de conversion")}</label>
                      <Choice
                        label="Format"
                        value={imageOptParams.format}
                        set={(v) => setImageOptParams({ ...imageOptParams, format: v as any })}
                        translate={t} options={[
                          ["webp", "WebP (Recommandé · Haute compression)"],
                          ["avif", "AVIF (Très haute efficacité)"],
                          ["png", "PNG (Sans perte)"],
                          ["jpeg", "JPEG"],
                        ]}
                      />
                    </div>

                    <div className="optimizer-field">
                      <label>{t("Compression & Qualité")}</label>
                      <Choice
                        label="Compression"
                        value={imageOptParams.compression}
                        set={(v) => setImageOptParams({ ...imageOptParams, compression: v as any })}
                        translate={t} options={[
                          ["weak", "Faible compression · 92% qualité"],
                          ["medium", "Moyenne · 80% qualité"],
                          ["strong", "Forte compression · 65% qualité"],
                        ]}
                      />
                    </div>

                    <div className="optimizer-field">
                      <label>{t("Taille cible maximale (Mo)")}</label>
                      <input
                        type="number"
                        min="1"
                        max="200"
                        value={imageOptParams.targetMaxMB}
                        onChange={(e) => setImageOptParams({ ...imageOptParams, targetMaxMB: Number(e.target.value) || 150 })}
                        style={{ background: "#1a2432", border: "1px solid #2e3d50", borderRadius: "8px", padding: "10px", color: "#fff" }}
                      />
                    </div>
                  </>
                )}
              </div>

              {/* Estimate and Confirmation Card */}
              <div className="optimizer-estimate-box">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <h3 style={{ fontSize: "16px", color: "#ff8ea0" }}>{t("Estimation du résultat")}</h3>
                  {engineEstimate && (
                    <span style={{ fontSize: "11px", background: "#1c322b", color: "#67e8a9", padding: "2px 6px", borderRadius: "4px" }}>
                      {t("Validé Engine")}</span>
                  )}
                </div>

                <button
                  className="secondary-button"
                  style={{ width: "100%", padding: "8px", fontSize: "13px" }}
                  onClick={fetchEngineEstimate}
                  disabled={engineEstimateLoading}
                >
                  {engineEstimateLoading ? <LoaderCircle size={15} className="animate-spin" /> : <Sparkles size={15} />}
                  {t("Demander l'estimation Engine (IPC)")}</button>

                <div className="estimate-stat">
                  <span>{t("Résolution originale :")}</span>
                  <strong>{optMediaType === "video" ? currentVideoEstimate.originalResolution : currentImageEstimate.originalResolution}</strong>
                </div>
                <div className="estimate-stat">
                  <span>{t("Résolution calculée :")}</span>
                  <strong style={{ color: "#67d8c8" }}>{optMediaType === "video" ? currentVideoEstimate.targetResolution : currentImageEstimate.targetResolution}</strong>
                </div>
                <div className="estimate-stat">
                  <span>{t("Poids original :")}</span>
                  <span>{optMediaType === "video" ? currentVideoEstimate.originalSizeMB : currentImageEstimate.originalSizeMB} {t("Mo")}</span>
                </div>
                <div className="estimate-stat">
                  <span>{t("Poids estimé après encodage :")}</span>
                  <strong style={{ color: "#ff5364" }}>
                    {t("~")}{engineEstimate?.estimated_size_mb || (optMediaType === "video" ? currentVideoEstimate.estimatedSizeMB : currentImageEstimate.estimatedSizeMB)} {t("Mo")}</strong>
                </div>

                <div className="lossy-warning">
                  <AlertTriangle size={16} style={{ display: "inline", marginRight: "6px", verticalAlign: "text-top" }} />
                  {t("La règle de non-écrasement s'applique : le fichier optimisé sera créé sous un nom distinct et l'original restera préservé.")}</div>

                {/* Real-time Task Progress Panel if a task is active */}
                {activeTask && (
                  <div style={{ background: "#131b25", border: "1px solid #2d3d52", borderRadius: "8px", padding: "14px", marginTop: "10px" }}>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "8px" }}>
                      <span style={{ fontSize: "12px", color: "#9bb1c8", fontFamily: "monospace" }}>{t("Tâche :")} {activeTask.id}</span>
                      <span
                        style={{
                          fontSize: "11px",
                          fontWeight: 600,
                          padding: "2px 7px",
                          borderRadius: "4px",
                          background:
                            activeTask.state === "completed"
                              ? "#17382b"
                              : activeTask.state === "running"
                              ? "#3d3215"
                              : activeTask.state === "failed"
                              ? "#3f1b23"
                              : "#1d2938",
                          color:
                            activeTask.state === "completed"
                              ? "#67e8a9"
                              : activeTask.state === "running"
                              ? "#f0c058"
                              : activeTask.state === "failed"
                              ? "#ff8ea0"
                              : "#a5b8cc",
                        }}
                      >
                        {activeTask.state.toUpperCase()}
                      </span>
                    </div>

                    <div style={{ width: "100%", height: "8px", background: "#212f40", borderRadius: "4px", overflow: "hidden", marginBottom: "6px" }}>
                      <div
                        style={{
                          width: `${Math.round(activeTask.progress * 100)}%`,
                          background: "#ff5364",
                          height: "100%",
                          transition: "width 0.3s ease",
                        }}
                      />
                    </div>
                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: "12px", color: "#8ea2b8" }}>
                      <span>{t("Progression réelle FFmpeg")}</span>
                      <strong style={{ color: "#fff" }}>{Math.round(activeTask.progress * 100)}{t("%")}</strong>
                    </div>

                    {activeTask.result && (
                      <div style={{ fontSize: "12px", color: "#67e8a9", marginTop: "8px", wordBreak: "break-all" }}>
                        {t("Fichier produit :")} <strong>{activeTask.result.output_path}</strong> {t("(")}{activeTask.result.final_size_mb} {t("Mo)")}</div>
                    )}

                    {activeTask.error && (
                      <div style={{ fontSize: "12px", color: "#ff8ea0", marginTop: "8px" }}>
                        {t("Erreur :")} {activeTask.error.message}
                      </div>
                    )}

                    {(activeTask.state === "running" || activeTask.state === "queued") && (
                      <button
                        className="secondary-button"
                        style={{ width: "100%", marginTop: "10px", padding: "6px", fontSize: "12px" }}
                        onClick={cancelEngineTask}
                      >
                        <X size={14} /> {t("Annuler la tâche FFmpeg")}</button>
                    )}
                  </div>
                )}

                <button
                  className="primary-button"
                  style={{ width: "100%", marginTop: "12px" }}
                  onClick={() => setOptConfirmLossyOpen(true)}
                  disabled={activeTask?.state === "running" || activeTask?.state === "queued"}
                >
                  {t("Valider les paramètres & Optimiser")}</button>
              </div>
            </div>

            {/* Confirmation Dialog before lossy conversion */}
            <Dialog open={optConfirmLossyOpen} onOpenChange={setOptConfirmLossyOpen}>
              <DialogContent className="score-dialog">
                <DialogTitle>{t("Confirmation de la conversion")}</DialogTitle>
                <DialogDescription>
                  {t("Vous avez demandé une optimisation manuelle. L'original restera préservé.")}</DialogDescription>
                <p style={{ marginTop: "12px", fontSize: "14px", color: "#cbd8e6" }}>
                  {optMediaType === "video" ? currentVideoEstimate.summary : currentImageEstimate.summary}
                </p>
                <div style={{ display: "flex", gap: "10px", marginTop: "24px", justifyContent: "flex-end" }}>
                  <button className="secondary-button" onClick={() => setOptConfirmLossyOpen(false)}>{t("Annuler")}</button>
                  {engineConnected ? (
                    <button className="primary-button" onClick={startEngineOptimization}>
                      {t("Lancer via MPVpaper Engine (Tâche de fond)")}</button>
                  ) : (
                    <button className="primary-button" onClick={handleExecuteOptimization}>
                      {t("Confirmer l'optimisation locale")}</button>
                  )}
                </div>
              </DialogContent>
            </Dialog>
          </section>
        )}

        {/* SECTION 7: ÉCRAN DE VERROUILLAGE (Modular Hyprland / GNOME / KDE) */}
        {mainTab === "lockscreen" && (
          <section>
            <div className="module-header">
              <h2>{t("Personnalisation de l'écran de verrouillage")}</h2>
              <p>{t("Adaptateurs modulaires pour Hyprland (hyprlock), GNOME et KDE Plasma avec fond distinct du bureau.")}</p>
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "24px" }}>
              <div style={{ background: "#131b25", border: "1px solid #283647", borderRadius: "12px", padding: "24px", display: "flex", flexDirection: "column", gap: "16px" }}>
                <div className="optimizer-field">
                  <label>{t("Environnement de session détecté")}</label>
                  <div style={{ display: "flex", alignItems: "center", gap: "8px", color: "#67d8c8", fontWeight: 600 }}>
                    <ShieldCheck size={18} /> {lockConfig.adapter} {t("(")}{lockConfig.toolName}{t(")")}</div>
                </div>

                <div className="optimizer-field">
                  <label>{t("Fond sélectionné pour le verrouillage")}</label>
                  <Choice
                    label="Fond d'écran"
                    value={lockConfig.wallpaperTitle}
                    set={(t) => setLockConfig({ ...lockConfig, wallpaperTitle: t })}
                    translate={t} options={localLibrary.map((m) => [m.title, m.title] as [string, string])}
                  />
                </div>

                <div className="optimizer-field">
                  <label>{t("Effet de flou (Passes :")} {lockConfig.blurPasses}{t(")")}</label>
                  <Choice
                    label="Flou"
                    value={String(lockConfig.blurPasses)}
                    set={(v) => setLockConfig({ ...lockConfig, blurPasses: parseInt(v) })}
                    translate={t} options={[
                      ["0", "Aucun flou (Image nette)"],
                      ["1", "Flou léger (1 passe)"],
                      ["3", "Flou moyen (3 passes)"],
                      ["5", "Flou intense (5 passes)"],
                    ]}
                  />
                </div>

                <div style={{ display: "flex", gap: "10px", marginTop: "14px" }}>
                  <button
                    className="secondary-button"
                    style={{ flex: 1 }}
                    onClick={() => setLockConfig({ ...lockConfig, previewActive: !lockConfig.previewActive })}
                  >
                    <Eye size={16} /> {lockConfig.previewActive ? "Désactiver l'aperçu" : "Aperçu en direct"}
                  </button>
                  <button
                    className="primary-button"
                    style={{ flex: 1 }}
                    onClick={() => toast.success(t(`Configuration enregistrée pour ${lockConfig.toolName}`))}
                  >
                    <Check size={16} /> {t("Appliquer au verrou")}</button>
                </div>
              </div>

              {/* Visual preview */}
              <div>
                <div className={`lock-preview-canvas ${lockConfig.blurPasses > 0 ? "blurred" : ""}`}>
                  <img
                    src="https://images.unsplash.com/photo-1531366936337-7c912a4589a7?w=800&auto=format&fit=crop&q=80"
                    alt={t("Aperçu écran de verrouillage")}
                  />
                  <div className="lock-preview-clock">
                    <div className="time">{t("12:06")}</div>
                    <div className="date">{t("Samedi 14 Novembre 2026")}</div>
                  </div>
                  <div className="lock-preview-input">
                    {t("Entrez votre mot de passe…")}</div>
                </div>
                <div style={{ fontSize: "12px", color: "#8395a8", marginTop: "8px", textAlign: "center" }}>
                  {t("Aperçu du rendu")} {lockConfig.toolName} {t("avec fond distinct")}</div>
              </div>
            </div>
          </section>
        )}

        {/* SECTION 8: ÉCRAN DE VEILLE */}
        {mainTab === "screensaver" && (
          <section>
            <div className="module-header">
              <h2>{t("Gestion de l'écran de veille & Inactivité")}</h2>
              <p>{t("Paramètres de mise en veille, temporisation idle et compatibilité multi-environnements.")}</p>
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "24px" }}>
              <div style={{ background: "#131b25", border: "1px solid #283647", borderRadius: "12px", padding: "24px", display: "flex", flexDirection: "column", gap: "16px" }}>
                <div className="optimizer-field">
                  <label>{t("Délai d'inactivité avant activation")}</label>
                  <Choice
                    label="Délai"
                    value={String(screensaverConfig.idleDelayMinutes)}
                    set={(v) => setScreensaverConfig({ ...screensaverConfig, idleDelayMinutes: parseInt(v) })}
                    translate={t} options={[
                      ["2", "2 minutes"],
                      ["5", "5 minutes (Recommandé)"],
                      ["10", "10 minutes"],
                      ["15", "15 minutes"],
                      ["30", "30 minutes"],
                    ]}
                  />
                </div>

                <div className="optimizer-field">
                  <label>{t("Action lors de la mise en veille")}</label>
                  <Choice
                    label="Action"
                    value={screensaverConfig.dpmsOff ? "dpms" : "video_loop"}
                    set={(v) => setScreensaverConfig({ ...screensaverConfig, dpmsOff: v === "dpms" })}
                    translate={t} options={[
                      ["dpms", "Extinction de l'affichage (DPMS Off / Économie d'énergie)"],
                      ["video_loop", "Lecture continue du fond animé en boucle douce"],
                    ]}
                  />
                </div>

                <button
                  className="primary-button"
                  style={{ marginTop: "14px" }}
                  onClick={() => toast.success(t(`Configuration de veille hypridle (${screensaverConfig.idleDelayMinutes} min) enregistrée`))}
                >
                  <Check size={16} /> {t("Enregistrer les paramètres de veille")}</button>
              </div>

              <div style={{ background: "#131b25", border: "1px solid #283647", borderRadius: "12px", padding: "24px" }}>
                <h3 style={{ fontSize: "16px", color: "#67d8c8", marginBottom: "12px" }}>{t("État de l'intégration session")}</h3>
                <div style={{ display: "flex", flexDirection: "column", gap: "12px", fontSize: "14px", color: "#cbd7e6" }}>
                  <div style={{ display: "flex", justifyContent: "space-between" }}>
                    <span>{t("Démon d'inactivité :")}</span>
                    <strong style={{ color: "#67e8a9" }}>{t("hypridle actif")}</strong>
                  </div>
                  <div style={{ display: "flex", justifyContent: "space-between" }}>
                    <span>{t("Gestionnaire de session :")}</span>
                    <strong>{t("systemd / logind")}</strong>
                  </div>
                  <div style={{ display: "flex", justifyContent: "space-between" }}>
                    <span>{t("Pause MPVpaper pendant la veille :")}</span>
                    <strong style={{ color: "#67e8a9" }}>{t("Automatique (Économie CPU/GPU)")}</strong>
                  </div>
                </div>
              </div>
            </div>
          </section>
        )}

        {/* SECTION 9: GESTION DES ÉCRANS (Multi-Monitor) */}
        {mainTab === "monitors" && (
          <section>
            <div className="module-header">
              <h2>{t("Gestion des écrans · Paramètres par moniteur")}</h2>
              <p>{t("Affectation indépendante des fonds, contrôle du volume, limitation FPS et aperçu des agencements.")}</p>
            </div>

            <div className="monitors-grid">
              {monitors.map((mon) => (
                <div key={mon.name} className={`monitor-card ${selectedMonitor === mon.name ? "focused" : ""}`}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <div>
                      <strong style={{ fontSize: "16px", color: "#f0f4f9" }}>{mon.name}</strong>
                      <div style={{ fontSize: "12px", color: "#8ea2b6" }}>{mon.model}</div>
                    </div>
                    {mon.focused && (
                      <span style={{ fontSize: "11px", background: "#3d1b25", color: "#ff8ea0", padding: "3px 8px", borderRadius: "4px" }}>
                        {t("Écran Principal")}</span>
                    )}
                  </div>

                  <div className="monitor-screen-preview">
                    {mon.wallpaperPath ? (
                      <img
                        src="https://images.unsplash.com/photo-1518709268805-4e9042af9f23?w=600&auto=format&fit=crop&q=80"
                        alt={mon.wallpaperTitle}
                      />
                    ) : (
                      <div style={{ color: "#76879b", fontSize: "13px" }}>{t("Aucun fond")}</div>
                    )}
                    <div className="monitor-screen-overlay">
                      {mon.width}{t("x")}{mon.height} {t("@")} {mon.refreshRate}{t("Hz · Échelle")} {mon.scale}{t("x")}</div>
                  </div>

                  <div style={{ fontSize: "13px", color: "#cbd8e6" }}>
                    {t("Fond assigné :")} <strong>{mon.wallpaperTitle || "Aucun"}</strong>
                  </div>

                  <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "10px" }}>
                    <div>
                      <label style={{ fontSize: "12px", color: "#8fa2b8" }}>{t("Mode d'ajustement")}</label>
                      <Choice
                        label="Fit"
                        value={mon.fitMode}
                        set={(f) => setMonitors(monitors.map(m => m.name === mon.name ? { ...m, fitMode: f as any } : m))}
                        translate={t} options={[
                          ["fill", "Remplir (Fill)"],
                          ["fit", "Ajuster (Fit)"],
                          ["stretch", "Étirer"],
                          ["center", "Centrer"],
                        ]}
                      />
                    </div>
                    <div>
                      <label style={{ fontSize: "12px", color: "#8fa2b8" }}>{t("Limite FPS")}</label>
                      <Choice
                        label="FPS"
                        value={String(mon.fpsLimit)}
                        set={(fps) => setMonitors(monitors.map(m => m.name === mon.name ? { ...m, fpsLimit: parseInt(fps) } : m))}
                        translate={t} options={[
                          ["30", "30 FPS"],
                          ["60", "60 FPS (Optimal)"],
                          ["120", "120 FPS"],
                          ["165", "165 FPS (Natif)"],
                        ]}
                      />
                    </div>
                  </div>

                  <button
                    className="primary-button"
                    style={{ padding: "8px 12px", fontSize: "13px", marginTop: "6px" }}
                    onClick={() => {
                      setSelectedMonitor(mon.name);
                      toast.success(t(`Écran sélectionné : ${mon.name}`));
                    }}
                  >
                    {t("Sélectionner pour l'application")}</button>
                </div>
              ))}
            </div>
          </section>
        )}

        {/* SOURCES MODAL / PAGE */}
        {mainTab === "sources" && (
          <section className="sources-page">
            <div className="eyebrow">{t("UNE PROVENANCE TRANSPARENTE")}</div>
            <h1>{t("Les sources du Hub")}</h1>
            <p className="intro">{t("Chaque fond garde sa fiche d’origine, son auteur lorsqu’il est identifié et ses conditions d’utilisation.")}</p>
            <div className="source-grid">
              {Object.entries(SOURCE_COLORS).map(([name, color]) => {
                const entries = items.filter((w) => w.source === name);
                const first = entries[0];
                const direct = entries.filter((w) => w.downloadMode === "direct").length;
                const liveSearch = name === "Wallhaven" || name === "NASA Images";
                const urls: Record<string, string> = {
                  "MotionBGS": "https://motionbgs.com/",
                  "LivelyWallpaper.app": "https://livelywallpaper.app/live-wallpapers/",
                  "MyLiveWallpapers": "https://mylivewallpapers.com/",
                  "MoeWalls": "https://moewalls.com/",
                  "Wallsflow": "https://wallsflow.com/",
                  "Backiee": "https://backiee.com/live-wallpapers",
                  "VSThemes": "https://vsthemes.org/en/wallpapers/",
                  "Steam Workshop": "https://steamcommunity.com/app/431960/workshop/",
                  "Wallhaven": "https://wallhaven.cc/",
                  "NASA Images": "https://images.nasa.gov/",
                };
                return (
                  <article className="source-card" key={name}>
                    <span className="source-monogram" style={{ color, background: color + "15" }}>
                      {name.slice(0, 2).toUpperCase()}
                    </span>
                    <h2>{name}</h2>
                    <span className="source-status">
                      {entries.length ? entries.length + " fonds référencés" : liveSearch ? "Recherche API active" : "À connecter"}
                    </span>
                    <p>
                      {liveSearch && name === "Wallhaven"
                        ? "Recherche SFW en direct via l’API officielle. Les fiches et images restent sur Wallhaven ; les détails et téléchargements suivent le lien source."
                        : liveSearch && name === "NASA Images"
                        ? "Recherche en direct dans la bibliothèque NASA. Les droits et crédits sont propres à chaque ressource ; consulte sa fiche d’origine."
                        : name === "Steam Workshop"
                        ? "Les fonds Steam passent par le client Steam local. Le Hub ne télécharge pas les fichiers Workshop."
                        : name === "LivelyWallpaper.app"
                        ? "Catalogue indépendant du projet officiel Lively Wallpaper."
                        : first?.sourcePolicy || "Cette source sera ajoutée après vérification de ses publications et des possibilités de téléchargement."}
                    </p>
                    <div className="source-bottom">
                      <span>
                        {liveSearch ? "Résultats à la demande" : direct ? direct + " liens directs vérifiés" : entries.length ? "Fiches et liens d’origine" : "Pas encore indexé"}
                      </span>
                      <a href={urls[name]} target="_blank" rel="noopener noreferrer" aria-label={"Voir " + name}>
                        <ExternalLink size={18} />
                      </a>
                    </div>
                  </article>
                );
              })}
            </div>
            <div className="notice">
              <Info size={20} />
              <p>{t("Le Hub référence les publications. Les fichiers restent servis par leurs sites d’origine. Un lien de téléchargement peut changer ; le lien de la fiche source reste disponible.")}</p>
            </div>
          </section>
        )}
      </main>

      {/* Footer */}
      <footer>
        <a className="brand small" href="/">{t("mpvpaper")}<span className="brand-hub">{t("hub")}</span></a>
        <span>{t("Les créations appartiennent à leurs auteurs.")}</span>
        <span>{t("Par Kolemm14 · Pour la communauté Linux")}</span>
      </footer>

      {/* Detail Sheet for Wallpapers */}
      <Sheet open={!!selectedItem && compactDetails} onOpenChange={(o) => { if (!o) { setSelected(null); setPlaying(false); } }}>
        <SheetContent className="detail-sheet" showCloseButton>
          <SheetTitle className="sr-only">{selectedItem?.title || "Fond d’écran"}</SheetTitle>
          <SheetDescription className="sr-only">{t("Aperçu, source d’origine et téléchargement du fond.")}</SheetDescription>
          {selectedItem && (
            <div>
              <div className="detail-preview">
                {playing && selectedItem.previewEmbedUrl ? (
                  <iframe src={selectedItem.previewEmbedUrl} title={`Aperçu YouTube : ${selectedItem.title}`} allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" referrerPolicy="strict-origin-when-cross-origin" allowFullScreen />
                ) : playing && selectedItem.previewUrl ? (
                  <video
                    key={selectedItem.id}
                    src={selectedItem.previewUrl}
                    poster={selectedItem.thumbnail}
                    controls
                    autoPlay
                    muted
                    loop
                    playsInline
                    onError={() => {
                      setPlaying(false);
                      toast.error(t("Cet aperçu n’est pas disponible. Consulte la fiche source."));
                    }}
                  />
                ) : (
                  <>
                    <Thumb item={selectedItem} />
                    {(selectedItem.previewUrl || selectedItem.previewEmbedUrl) && (
                      <button className="preview-play" onClick={() => setPlaying(true)}>
                        <Play size={22} fill="currentColor" />{t("Lire l’aperçu")}</button>
                    )}
                  </>
                )}
              </div>
              <div className="detail-body">
                <div className="detail-source" style={{ color: SOURCE_COLORS[selectedItem.source] }}>
                  {selectedItem.source}
                </div>
                <h2>{selectedItem.title}</h2>
                <p className="detail-compatibility">
                  <Monitor size={16} /> {selectedItem.type === "image" ? "Image" : "Vidéo"} {t("· Lisible avec MPVpaper")}</p>
                <div className="detail-actions">
                  {selectedItem.downloadMode === "direct" ? (
                    <button className="primary-button" disabled={!!downloadState} onClick={() => void startCatalogDownload(selectedItem)}>
                      <Download size={17} /> {downloadState?.id === selectedItem.id ? "Téléchargement…" : "Télécharger"}
                    </button>
                  ) : (
                    <a className="primary-button" href={selectedItem.sourceUrl} target="_blank" rel="noopener noreferrer">
                      <ExternalLink size={17} /> {t("Télécharger sur la source")}</a>
                  )}
                  <button
                    className={"secondary-button " + (selectedItem.favorite ? "is-favorite" : "")}
                    disabled={busy || !!selectedItem.external}
                    onClick={() => void interact(selectedItem, "favorite", !selectedItem.favorite)}
                  >
                    <Heart size={17} fill={selectedItem.favorite ? "currentColor" : "none"} />
                    {selectedItem.favorite ? "Enregistré" : selectedItem.external ? "Favori indisponible" : "Favori"}
                  </button>
                </div>
                <div className="collection-save-row">
                  <select aria-label={t("Choisir une collection locale")} value={targetCollectionId} onChange={(event) => setTargetCollectionId(event.target.value)} disabled={!collectionsStorageAvailable}>
                    <option value="">{t("Mes collections…")}</option>
                    {localCollections.map((collection) => <option key={collection.id} value={collection.id}>{collection.name}</option>)}
                  </select>
                  <button className="secondary-button" disabled={!targetCollectionId || !collectionsStorageAvailable} onClick={() => handleSaveToCollection(selectedItem, targetCollectionId)}>
                    <Layers size={15} /> {t("Ajouter à la collection")}</button>
                </div>
                <div className="detail-note">
                  {selectedItem.downloadMode === "direct"
                    ? "Le lien public proposé par la source est utilisé directement. Aucun fichier n’est réhébergé."
                    : "Le téléchargement depuis le Hub n’est pas vérifié pour cette fiche. Utilise le bouton vers la source."}
                </div>
                <div className="detail-specs">
                  {[
                    ["Résolution", selectedItem.resolution || "Non précisée"],
                    ["Taille", selectedItem.sizeMB ? selectedItem.sizeMB + " Mo" : "Non précisée"],
                    ["Durée", selectedItem.duration ? selectedItem.duration + " secondes" : "Non précisée"],
                    [
                      selectedItem.authorRole === "submitter"
                        ? "Soumis par"
                        : selectedItem.authorRole === "publisher"
                        ? "Publié par"
                        : "Auteur indiqué",
                      selectedItem.author || "Non identifié sur la source",
                    ],
                  ].map(([k, v]) => (
                    <div key={k}>
                      <span>{k}</span>
                      <strong>{v}</strong>
                    </div>
                  ))}
                </div>
                <a className="source-link" href={selectedItem.sourceUrl} target="_blank" rel="noopener noreferrer">
                  <Globe size={17} />
                  <span>{t("Fiche originale ·")} {selectedItem.source}</span>
                  <ExternalLink size={16} />
                </a>
                <div className="taglist">
                  {selectedItem.tags.map((tag) => (
                    <button
                      key={tag}
                      onClick={() => {
                        setQuery(tag);
                        setCategory("Tous");
                        setSource("all");
                        setResolution("all");
                        setMode("all");
                        setMainTab("explore");
                        setSelected(null);
                      }}
                    >
                      {t("#")}{tag}
                    </button>
                  ))}
                </div>
                <section className="rating-block">
                  <div>
                    <h3>{t("La communauté MPVpaper")}</h3>
                    <button className="text-button" onClick={() => setScoreInfo(true)}>
                      <Info size={16} />
                    </button>
                  </div>
                  {selectedItem.external ? (
                    <p>{t("Les statistiques et notes MPVpaper ne sont pas suivies pour cette fiche externe.")}</p>
                  ) : (
                    <>
                      <div className="rating-summary">
                        <strong>{selectedItem.average ? Number(selectedItem.average).toFixed(1) : "—"}<small>{t("/ 5")}</small></strong>
                        <span>{selectedItem.votes} {selectedItem.votes > 1 ? "notes" : "note"} {t("·")} {selectedItem.downloads} {t("téléchargements")}</span>
                      </div>
                      <p>{t("Ta note")}</p>
                    </>
                  )}
                  <div className="rating-stars">
                    {[1, 2, 3, 4, 5].map((n) => (
                      <button
                        key={n}
                        disabled={busy || !!selectedItem.external}
                        aria-label={"Noter " + n + " sur 5"}
                        onClick={() => void interact(selectedItem, "rating", n)}
                      >
                        <Star size={27} fill={(selectedItem.rating || 0) >= n ? "currentColor" : "none"} />
                      </button>
                    ))}
                  </div>
                </section>
                <section className="engine-block">
                  <Monitor size={22} />
                  <div>
                    <h3>{t("Pour MPVpaper Engine")}</h3>
                    <p>{t("Télécharge le fichier, puis importe-le dans ta bibliothèque. L’application garde le choix de l’écran et de l’application du fond.")}</p>
                    {!selectedItem.external && (
                      <a className="text-button" href={"/api/manifest?id=" + encodeURIComponent(selectedItem.id)}>
                        {t("Exporter la fiche .mpvp.json")}</a>
                    )}
                  </div>
                </section>
                <p className="policy-note">
                  {selectedItem.sourcePolicy}{" "}
                  <a href={selectedItem.sourcePolicyUrl} target="_blank" rel="noopener noreferrer">
                    {t("Conditions de la source")}</a>{" "}
                  {t("·")} {selectedItem.checkedAt ? `Lien vérifié le ${new Date(selectedItem.checkedAt).toLocaleDateString("fr-FR")}` : "Résultat fourni en direct par la source"}
                </p>
              </div>
            </div>
          )}
        </SheetContent>
      </Sheet>

      {/* Score Explanation Dialog */}
      <Dialog open={scoreInfo} onOpenChange={setScoreInfo}>
        <DialogContent className="score-dialog">
          <DialogTitle>{t("Un classement commun et transparent")}</DialogTitle>
          <DialogDescription>{t("Les statistiques sont celles du Hub, quelle que soit la source du fond.")}</DialogDescription>
          <div className="score-breakdown">
            {[
              ["50 %", "Notes de la communauté"],
              ["25 %", "Téléchargements lancés"],
              ["15 %", "Favoris"],
              ["10 %", "Téléchargements sur 7 jours"],
            ].map(([n, l]) => (
              <div key={n}>
                <strong>{n}</strong>
                <span>{l}</span>
              </div>
            ))}
          </div>
          <p>{t("Les notes sont lissées avec une base de 10 votes à 3/5 pour qu’un seul vote ne domine pas. Les téléchargements et favoris sont normalisés sur une échelle logarithmique.")}</p>
          <p>{t("Un téléchargement compte comme un lancement, pas comme un fichier reçu. Les vues et lancements sont dédupliqués par visiteur, fond et jour.")}</p>
        </DialogContent>
      </Dialog>
      <Dialog open={collectionToDelete !== null} onOpenChange={(open) => { if (!open) setCollectionToDelete(null); }}>
        <DialogContent className="score-dialog">
          <DialogTitle>{t("Supprimer cette collection ?")}</DialogTitle>
          <DialogDescription>
            {localCollections.find((collection) => collection.id === collectionToDelete)?.name || "Cette collection"} {t("et ses fiches enregistrées seront supprimées de cet appareil.")}</DialogDescription>
          <div className="dialog-actions">
            <button className="secondary-button" onClick={() => setCollectionToDelete(null)}>{t("Annuler")}</button>
            <button className="primary-button" onClick={() => {
              if (collectionToDelete) handleDeleteCollection(collectionToDelete);
              setCollectionToDelete(null);
            }}>{t("Supprimer la collection")}</button>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
