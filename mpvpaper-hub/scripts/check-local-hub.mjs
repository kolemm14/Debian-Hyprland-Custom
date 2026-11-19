import assert from 'node:assert/strict';
import { readFile, mkdir, writeFile } from 'node:fs/promises';
import ts from 'typescript';

await mkdir('.sites-runtime', { recursive: true });
const localHubTs = await readFile('lib/local-hub.ts', 'utf8');
const transpiled = ts.transpileModule(localHubTs, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 }
}).outputText;
await writeFile('.sites-runtime/check-local-hub-transpiled.mjs', transpiled);
const collectionsSource = await readFile('lib/local-collections.ts', 'utf8');
const collectionsModule = ts.transpileModule(collectionsSource, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 }
}).outputText;
await writeFile('.sites-runtime/check-local-collections.mjs', collectionsModule);

const {
  INITIAL_OPTIMIZER_VIDEO,
  INITIAL_OPTIMIZER_IMAGE,
  estimateVideoOptimization,
  estimateImageOptimization,
  DEFAULT_MONITORS,
  DEFAULT_LOCAL_LIBRARY,
  DEFAULT_WEB_PROJECTS,
} = await import('../.sites-runtime/check-local-hub-transpiled.mjs');
const {
  addToLocalCollection,
  createLocalCollection,
  deleteLocalCollection,
  parseLocalCollections,
  removeFromLocalCollection,
  serializeLocalCollections,
} = await import('../.sites-runtime/check-local-collections.mjs');

// 1. Initial optimizer profile specifications (Section 4 of prompt: 720p & 150MB max, preserve original)
assert.equal(INITIAL_OPTIMIZER_VIDEO.resolution, '720p');
assert.equal(INITIAL_OPTIMIZER_VIDEO.targetMaxMB, 150);
assert.equal(INITIAL_OPTIMIZER_VIDEO.preserveOriginal, true);

assert.equal(INITIAL_OPTIMIZER_IMAGE.resolution, '720p');
assert.equal(INITIAL_OPTIMIZER_IMAGE.targetMaxMB, 150);
assert.equal(INITIAL_OPTIMIZER_IMAGE.preserveOriginal, true);

// 2. Video estimation
const videoEst = estimateVideoOptimization(
  { width: 3840, height: 2160, sizeMB: 400, fps: 60 },
  INITIAL_OPTIMIZER_VIDEO
);
assert.equal(videoEst.originalResolution, '3840x2160');
assert.equal(videoEst.targetResolution, '1280x720');
assert.equal(videoEst.codecOrFormat, 'H264');
assert(videoEst.estimatedSizeMB <= 150, 'Estimated size must be capped at target max MB (150MB)');
assert.equal(videoEst.requiresLossyConfirmation, true);

// 3. Image estimation
const imgEst = estimateImageOptimization(
  { width: 3840, height: 2160, sizeMB: 25 },
  INITIAL_OPTIMIZER_IMAGE
);
assert.equal(imgEst.targetResolution, '1280x720');
assert.equal(imgEst.codecOrFormat, 'WEBP');
assert(imgEst.estimatedSizeMB <= 150);

// 4. Default monitors
assert.equal(DEFAULT_MONITORS.length, 2);
assert(DEFAULT_MONITORS.some(m => m.name === 'eDP-1'));
assert(DEFAULT_MONITORS.some(m => m.name === 'HDMI-A-1'));

// 5. Web projects security sandbox status
assert(DEFAULT_WEB_PROJECTS.length >= 3);
assert(DEFAULT_WEB_PROJECTS.some(p => p.status === 'blocked_policy'));

// 6. Local library
assert(DEFAULT_LOCAL_LIBRARY.length >= 4);
assert(DEFAULT_LOCAL_LIBRARY.some(m => m.type === 'video'));
assert(DEFAULT_LOCAL_LIBRARY.some(m => m.type === 'image'));

// 7. Local collections keep only validated source references and metadata.
const collectionItem = {
  id: 'wallhaven:ab12CD', title: 'ab12CD', source: 'Wallhaven',
  sourceUrl: 'https://wallhaven.cc/w/ab12CD', thumbnail: 'https://th.wallhaven.cc/lg/ab/ab12CD.jpg',
  category: 'Autre', tags: ['space'], resolution: '3840×2160', type: 'image',
};
let collections = createLocalCollection([], '  Espace   favoris  ', '2026-11-14T00:00:00.000Z', 'fixture-01');
assert.equal(collections[0].name, 'Espace favoris');
assert.throws(() => createLocalCollection(collections, 'espace favoris'));
collections = addToLocalCollection(collections, collections[0].id, collectionItem, '2026-11-14T00:01:00.000Z');
assert.equal(collections[0].items.length, 1);
assert.equal(addToLocalCollection(collections, collections[0].id, collectionItem), collections, 'duplicate item insert is idempotent');
const serializedCollections = serializeLocalCollections(collections);
assert.equal(parseLocalCollections(serializedCollections)[0].items[0].sourceUrl, collectionItem.sourceUrl);
const unsafeCollections = JSON.parse(serializedCollections);
unsafeCollections[0].items[0].sourceUrl = 'https://127.0.0.1/private';
assert.equal(parseLocalCollections(JSON.stringify(unsafeCollections))[0].items.length, 0, 'unsafe stored source links are discarded');
collections = removeFromLocalCollection(collections, collections[0].id, collectionItem.id);
assert.equal(collections[0].items.length, 0);
assert.deepEqual(deleteLocalCollection(collections, collections[0].id), []);
const localCatalogue = JSON.parse(await readFile('data/catalog.json', 'utf8'));
let catalogCollection = createLocalCollection([], 'Catalogue', '2026-11-14T00:00:00.000Z', 'catalog-fixture');
for (const wallpaper of localCatalogue) {
  catalogCollection = addToLocalCollection(catalogCollection, catalogCollection[0].id, {
    id: wallpaper.id,
    title: wallpaper.title,
    source: wallpaper.source,
    sourceUrl: wallpaper.sourceUrl,
    thumbnail: wallpaper.thumbnail || '',
    category: wallpaper.category,
    tags: wallpaper.tags,
    resolution: wallpaper.resolution,
    type: wallpaper.type,
  }, '2026-11-14T00:01:00.000Z');
}
assert.equal(catalogCollection[0].items.length, localCatalogue.length, 'every verified catalog source can be saved locally');
const youtubeEntry = localCatalogue.find(wallpaper => wallpaper.id === 'youtube:42dBHBv1scA');
assert(youtubeEntry, 'the YouTube video is present in the Hub catalog');
assert.throws(() => addToLocalCollection(catalogCollection, catalogCollection[0].id, { ...youtubeEntry, sourceUrl: 'https://youtube.com.evil.test/watch?v=42dBHBv1scA' }), /ne peut pas être enregistrée/, 'YouTube source URLs stay host-restricted');

console.log('Vérifications Hub local réussies : profil 720p/150Mo, estimation manuelle, écrans, sécurité, collections locales et toutes les fiches catalogue.');
