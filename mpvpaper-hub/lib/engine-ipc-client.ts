/**
 * MPVpaper Hub ↔ MPVpaper Engine IPC Client (TypeScript / Node.js)
 *
 * Lightweight, secure Unix Domain Socket client communicating with the local
 * MPVpaper Engine daemon via JSON Lines protocol.
 */

import net from "node:net";
import os from "node:os";
import path from "node:path";
import fs from "node:fs";

export interface IpcError {
  code: string;
  message: string;
}

export interface IpcResponse<T = any> {
  id: number;
  ok: boolean;
  result?: T;
  error?: IpcError;
}

export const ALLOWED_IPC_METHODS = new Set([
  "engine.status",
  "engine.capabilities",
  "media.estimate",
  "media.optimize",
  "task.status",
  "task.cancel",
  "task.list",
  "ping",
]);

export function getEngineSocketPath(): string {
  const runtimeDir =
    process.env.XDG_RUNTIME_DIR ||
    `/tmp/mpvpaper-engine-${process.getuid ? process.getuid() : 1000}`;
  return path.join(runtimeDir, "mpvpaper-engine", "engine.sock");
}

export class EngineIpcClient {
  private socketPath: string;
  private timeoutMs: number;
  private nextId = 1;

  constructor(socketPath?: string, timeoutMs: number = 3000) {
    this.socketPath = socketPath || getEngineSocketPath();
    this.timeoutMs = timeoutMs;
  }

  public isSocketAvailable(): boolean {
    try {
      if (!fs.existsSync(this.socketPath)) return false;
      const stat = fs.statSync(this.socketPath);
      return stat.isSocket();
    } catch {
      return false;
    }
  }

  public async request<T = any>(method: string, params: Record<string, any> = {}): Promise<T> {
    if (!ALLOWED_IPC_METHODS.has(method)) {
      throw { code: "forbidden_method", message: `Méthode IPC non autorisée : ${method}` };
    }

    const requestId = this.nextId++;
    const payload = JSON.stringify({ id: requestId, method, params }) + "\n";

    return new Promise((resolve, reject) => {
      let resolved = false;
      let buffer = "";

      const socket = net.createConnection({ path: this.socketPath });
      socket.setTimeout(this.timeoutMs);

      const cleanup = () => {
        socket.removeAllListeners();
        socket.destroy();
      };

      socket.on("connect", () => {
        socket.write(payload, "utf-8");
      });

      socket.on("data", (chunk) => {
        buffer += chunk.toString("utf-8");
        const newlineIndex = buffer.indexOf("\n");
        if (newlineIndex !== -1) {
          const line = buffer.slice(0, newlineIndex).trim();
          cleanup();
          resolved = true;
          try {
            const res: IpcResponse<T> = JSON.parse(line);
            if (!res.ok) {
              reject(res.error || { code: "request_failed", message: "Échec de la requête Engine" });
            } else {
              resolve(res.result as T);
            }
          } catch (parseErr) {
            reject({ code: "invalid_json_response", message: "Réponse Engine invalide" });
          }
        }
      });

      socket.on("timeout", () => {
        if (!resolved) {
          cleanup();
          reject({ code: "timeout", message: "Délai d'attente dépassé avec MPVpaper Engine" });
        }
      });

      socket.on("error", (err: any) => {
        if (!resolved) {
          cleanup();
          if (err.code === "ENOENT" || err.code === "ECONNREFUSED") {
            reject({ code: "engine_unavailable", message: "MPVpaper Engine n'est pas actif." });
          } else {
            reject({ code: "connection_error", message: err.message || "Erreur de connexion socket" });
          }
        }
      });
    });
  }

  public engineStatus(): Promise<any> {
    return this.request("engine.status");
  }

  public engineCapabilities(): Promise<any> {
    return this.request("engine.capabilities");
  }

  public mediaEstimate(params: Record<string, any>): Promise<any> {
    return this.request("media.estimate", params);
  }

  public mediaOptimize(params: Record<string, any>): Promise<any> {
    return this.request("media.optimize", params);
  }

  public taskStatus(taskId: string): Promise<any> {
    return this.request("task.status", { task_id: taskId });
  }

  public taskCancel(taskId: string): Promise<any> {
    return this.request("task.cancel", { task_id: taskId });
  }

  public taskList(limit = 20): Promise<any[]> {
    return this.request("task.list", { limit });
  }
}
