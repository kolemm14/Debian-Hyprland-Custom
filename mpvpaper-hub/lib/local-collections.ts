export type CollectionWallpaper = {
  id: string;
  title: string;
  source: string;
  sourceUrl: string;
  thumbnail: string;
  category: string;
  tags: string[];
  resolution: string | null;
  type: "image" | "video" | "scene" | "web";
  addedAt: string;
};

export type LocalCollection = {
  id: string;
  name: string;
  createdAt: string;
  items: CollectionWallpaper[];
};

export const COLLECTION_STORAGE_KEY = "mpvpaper-hub:collections:v1";
export const MAX_COLLECTIONS = 20;
export const MAX_COLLECTION_ITEMS = 50;
export const MAX_COLLECTION_STORAGE_BYTES = 1_000_000;

const sourceHosts: Record<string, string[]> = {
  "YouTube": ["www.youtube.com"],
  "MotionBGS": ["motionbgs.com"],
  "LivelyWallpaper.app": ["livelywallpaper.app"],
  "MyLiveWallpapers": ["mylivewallpapers.com"],
  "MoeWalls": ["moewalls.com"],
  "Wallsflow": ["wallsflow.com"],
  "Backiee": ["backiee.com"],
  "Wallhaven": ["wallhaven.cc"],
  "NASA Images": ["images.nasa.gov"],
};
const thumbnailHosts: Record<string, string[]> = {
  "YouTube": ["i.ytimg.com"],
  "MotionBGS": ["motionbgs.com"],
  "LivelyWallpaper.app": ["cdn.livelywallpaper.app"],
  "MyLiveWallpapers": ["mylivewallpapers.com"],
  "MoeWalls": [],
  "Wallsflow": ["cloud.wallsflow.com"],
  "Backiee": ["backiee.com"],
  "Wallhaven": ["th.wallhaven.cc"],
  "NASA Images": ["images-assets.nasa.gov"],
};
const idPatterns: Record<string, RegExp> = {
  "YouTube": /^youtube:[A-Za-z0-9_-]{11}$/,
  "Wallhaven": /^wallhaven:[A-Za-z0-9]{6}$/,
  "NASA Images": /^nasa:[A-Za-z0-9_-]{1,100}$/,
};

function safeUrl(value: unknown, hosts: string[]): value is string {
  if (typeof value !== "string" || value.length > 512) return false;
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password && !url.port && hosts.includes(url.hostname);
  } catch {
    return false;
  }
}

function validWallpaper(value: unknown): value is CollectionWallpaper {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  const item = value as Record<string, unknown>;
  if (
    typeof item.id !== "string" || item.id.length > 200 ||
    typeof item.title !== "string" || !item.title.trim() || item.title.length > 240 ||
    typeof item.source !== "string" || !sourceHosts[item.source] ||
    !safeUrl(item.sourceUrl, sourceHosts[item.source]) ||
    typeof item.thumbnail !== "string" || !safeUrl(item.thumbnail, thumbnailHosts[item.source]) && item.thumbnail !== "" ||
    typeof item.category !== "string" || item.category.length > 80 ||
    !Array.isArray(item.tags) || item.tags.length > 12 || !item.tags.every((tag) => typeof tag === "string" && tag.length <= 80) ||
    !(item.resolution === null || typeof item.resolution === "string" && item.resolution.length <= 40) ||
    !["image", "video", "scene", "web"].includes(String(item.type)) ||
    typeof item.addedAt !== "string" || !Number.isFinite(Date.parse(item.addedAt))
  ) return false;
  const idRule = idPatterns[item.source];
  if (idRule && !idRule.test(item.id)) return false;
  if (item.source === "Wallhaven" && !new URL(item.sourceUrl as string).pathname.startsWith(`/w/${item.id.toString().slice(10)}`)) return false;
  if (item.source === "NASA Images" && !new URL(item.sourceUrl as string).pathname.startsWith(`/details/${item.id.toString().slice(5)}`)) return false;
  return true;
}

export function parseLocalCollections(raw: string | null): LocalCollection[] {
  if (!raw || new TextEncoder().encode(raw).byteLength > MAX_COLLECTION_STORAGE_BYTES) return [];
  let parsed: unknown;
  try { parsed = JSON.parse(raw); } catch { return []; }
  if (!Array.isArray(parsed)) return [];
  const result: LocalCollection[] = [];
  const seenIds = new Set<string>();
  for (const value of parsed.slice(0, MAX_COLLECTIONS)) {
    if (!value || typeof value !== "object" || Array.isArray(value)) continue;
    const collection = value as Record<string, unknown>;
    if (
      typeof collection.id !== "string" || !/^collection-[a-zA-Z0-9-]{1,80}$/.test(collection.id) || seenIds.has(collection.id) ||
      typeof collection.name !== "string" || !collection.name.trim() || collection.name.length > 60 ||
      typeof collection.createdAt !== "string" || !Number.isFinite(Date.parse(collection.createdAt)) ||
      !Array.isArray(collection.items) || collection.items.length > MAX_COLLECTION_ITEMS
    ) continue;
    const items = collection.items.filter(validWallpaper) as CollectionWallpaper[];
    const uniqueItems = [...new Map(items.map((item) => [item.id, item])).values()];
    seenIds.add(collection.id);
    result.push({ id: collection.id, name: collection.name.trim(), createdAt: collection.createdAt, items: uniqueItems });
  }
  return result;
}

export function serializeLocalCollections(collections: LocalCollection[]): string {
  const serialized = JSON.stringify(collections.slice(0, MAX_COLLECTIONS));
  if (new TextEncoder().encode(serialized).byteLength > MAX_COLLECTION_STORAGE_BYTES) {
    throw new Error("Les collections locales dépassent la limite de stockage de 1 Mo.");
  }
  return serialized;
}

export function createLocalCollection(
  collections: LocalCollection[],
  name: string,
  now = new Date().toISOString(),
  id = globalThis.crypto.randomUUID(),
): LocalCollection[] {
  const cleanName = name.trim().replace(/\s+/g, " ");
  if (!cleanName || cleanName.length > 60) throw new Error("Le nom doit contenir entre 1 et 60 caractères.");
  if (collections.length >= MAX_COLLECTIONS) throw new Error("La limite de 20 collections est atteinte.");
  if (collections.some((collection) => collection.name.toLocaleLowerCase("fr") === cleanName.toLocaleLowerCase("fr"))) {
    throw new Error("Une collection porte déjà ce nom.");
  }
  return [...collections, { id: `collection-${id}`, name: cleanName, createdAt: now, items: [] }];
}

export function addToLocalCollection(
  collections: LocalCollection[],
  collectionId: string,
  item: Omit<CollectionWallpaper, "addedAt">,
  now = new Date().toISOString(),
): LocalCollection[] {
  const collection = collections.find((entry) => entry.id === collectionId);
  if (!collection) throw new Error("Collection introuvable.");
  const snapshot = { ...item, tags: item.tags.slice(0, 12), addedAt: now };
  if (!validWallpaper(snapshot)) throw new Error("Cette fiche ne peut pas être enregistrée dans une collection locale.");
  if (collection.items.some((entry) => entry.id === item.id)) return collections;
  if (collection.items.length >= MAX_COLLECTION_ITEMS) throw new Error("La collection contient déjà 50 fiches.");
  return collections.map((entry) => entry.id === collectionId ? { ...entry, items: [...entry.items, snapshot] } : entry);
}

export function removeFromLocalCollection(collections: LocalCollection[], collectionId: string, itemId: string) {
  return collections.map((entry) => entry.id === collectionId ? { ...entry, items: entry.items.filter((item) => item.id !== itemId) } : entry);
}

export function deleteLocalCollection(collections: LocalCollection[], collectionId: string) {
  return collections.filter((entry) => entry.id !== collectionId);
}
