import { findWallpaper, identity, recordEvent, validDownload } from "@/lib/hub";

const MAX_DOWNLOAD_BYTES = 512 * 1024 * 1024;
const MAX_REDIRECTS = 5;

function errorResponse(message: string, status: number) {
  return Response.json({ error: message }, { status, headers: { "Cache-Control": "no-store" } });
}

function extensionFor(contentType: string) {
  const mediaType = contentType.split(";", 1)[0].trim().toLowerCase();
  const extensions: Record<string, string> = {
    "video/mp4": "mp4",
    "video/webm": "webm",
    "video/quicktime": "mov",
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "image/avif": "avif",
  };
  return extensions[mediaType] || "bin";
}

export async function GET(request: Request) {
  const url = new URL(request.url);
  const item = findWallpaper(url.searchParams.get("id") || "");
  if (!item) return errorResponse("Fond introuvable.", 404);
  if (item.downloadMode !== "direct" || !item.downloadUrl || !validDownload(item.downloadUrl)) {
    return Response.json(
      { error: "Le téléchargement direct n’est pas disponible pour cette source.", sourceUrl: item.sourceUrl },
      { status: 409, headers: { "Cache-Control": "no-store" } },
    );
  }

  // Preserve the old native browser download link for external clients.
  if (url.searchParams.get("stream") !== "1") {
    try { await recordEvent(identity(request).id, item.id, "download_start"); }
    catch (error) { console.error("Download counter unavailable", error); }
    return new Response(null, {
      status: 302,
      headers: { Location: item.downloadUrl, "Cache-Control": "no-store", "Referrer-Policy": "strict-origin-when-cross-origin" },
    });
  }

  const abortController = new AbortController();
  const abortUpstream = () => abortController.abort(request.signal.reason);
  if (request.signal.aborted) abortUpstream();
  else request.signal.addEventListener("abort", abortUpstream, { once: true });

  let target = new URL(item.downloadUrl);
  let upstream: Response | null = null;
  try {
    for (let redirect = 0; redirect <= MAX_REDIRECTS; redirect++) {
      if (!validDownload(target.toString())) return errorResponse("La redirection mène vers une source non autorisée.", 502);
      upstream = await fetch(target, {
        redirect: "manual",
        signal: abortController.signal,
        headers: { Accept: "video/*,image/*,application/octet-stream;q=0.9,*/*;q=0.5" },
      });
      if (upstream.status < 300 || upstream.status >= 400) break;
      const location = upstream.headers.get("location");
      await upstream.body?.cancel();
      if (!location || redirect === MAX_REDIRECTS) return errorResponse("Trop de redirections pendant le téléchargement.", 502);
      target = new URL(location, target);
    }

    if (!upstream || !upstream.ok || !upstream.body) {
      await upstream?.body?.cancel();
      return errorResponse(`La source a refusé le téléchargement (${upstream?.status || 502}).`, 502);
    }

    const contentType = upstream.headers.get("content-type") || "application/octet-stream";
    if (!/^(video\/|image\/|application\/octet-stream)/i.test(contentType)) {
      await upstream.body.cancel();
      return errorResponse("La source n’a pas renvoyé un fichier image ou vidéo.", 502);
    }
    const declaredLength = Number(upstream.headers.get("content-length"));
    if (Number.isFinite(declaredLength) && declaredLength > MAX_DOWNLOAD_BYTES) {
      await upstream.body.cancel();
      return errorResponse("Ce fichier dépasse la limite de téléchargement du Hub (512 Mio).", 413);
    }

    try { await recordEvent(identity(request).id, item.id, "download_start"); }
    catch (error) { console.error("Download counter unavailable", error); }

    const reader = upstream.body.getReader();
    let transferred = 0;
    const body = new ReadableStream<Uint8Array>({
      async pull(controller) {
        try {
          const chunk = await reader.read();
          if (chunk.done) {
            request.signal.removeEventListener("abort", abortUpstream);
            reader.releaseLock();
            controller.close();
            return;
          }
          transferred += chunk.value.byteLength;
          if (transferred > MAX_DOWNLOAD_BYTES) {
            await reader.cancel();
            request.signal.removeEventListener("abort", abortUpstream);
            controller.error(new Error("Download exceeded the Hub size limit"));
            return;
          }
          controller.enqueue(chunk.value);
        } catch (error) {
          request.signal.removeEventListener("abort", abortUpstream);
          await reader.cancel(error).catch(() => undefined);
          controller.error(error);
        }
      },
      async cancel(reason) {
        abortController.abort(reason);
        request.signal.removeEventListener("abort", abortUpstream);
        await reader.cancel(reason).catch(() => undefined);
      },
    });

    const safeId = item.id.replace(/[^a-zA-Z0-9_-]/g, "-").slice(0, 160) || "mpvpaper-wallpaper";
    const headers = new Headers({
      "Cache-Control": "no-store",
      "Content-Type": contentType,
      "Content-Disposition": `attachment; filename="${safeId}.${extensionFor(contentType)}"`,
      "X-Download-Filename": `${safeId}.${extensionFor(contentType)}`,
      "X-Content-Type-Options": "nosniff",
    });
    if (Number.isFinite(declaredLength) && declaredLength > 0) headers.set("Content-Length", String(declaredLength));
    return new Response(body, { status: 200, headers });
  } catch (error: any) {
    if (abortController.signal.aborted) return errorResponse("Téléchargement annulé.", 499);
    console.error("Wallpaper download proxy failed", error);
    return errorResponse("Impossible de récupérer ce fichier depuis sa source.", 502);
  } finally {
    if (!upstream?.body?.locked) request.signal.removeEventListener("abort", abortUpstream);
  }
}
