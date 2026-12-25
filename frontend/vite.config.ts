import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

import packageJson from "./package.json" with { type: "json" };
import { loadUsageRowsFromDatabase } from "./build/usage-database.ts";

const databaseFile = fileURLToPath(
  new URL("../usage-client.sqlite3", import.meta.url),
);
const usageDataModuleId = "virtual:usage-data";
const resolvedUsageDataModuleId = `\0${usageDataModuleId}`;

function usageDatabasePlugin(): Plugin {
  let command: "build" | "serve" = "serve";
  return {
    name: "usage-database",
    configResolved(config) {
      command = config.command;
    },
    resolveId(id) {
      if (id === usageDataModuleId) {
        return resolvedUsageDataModuleId;
      }
      return null;
    },
    async load(id) {
      if (id !== resolvedUsageDataModuleId) {
        return null;
      }
      const rows = await loadUsageRowsFromDatabase(databaseFile);
      return `export const usageRows = ${JSON.stringify(rows)};`;
    },
    configureServer(server) {
      server.watcher.add(databaseFile);
      const reload = (changedPath: string) => {
        if (resolve(changedPath) === resolve(databaseFile)) {
          const module = server.moduleGraph.getModuleById(
            resolvedUsageDataModuleId,
          );
          if (module) {
            server.moduleGraph.invalidateModule(module);
          }
          server.ws.send({ type: "full-reload", path: "*" });
        }
      };
      server.watcher.on("change", reload);
      server.watcher.on("add", reload);
    },
    buildStart() {
      if (command !== "build") {
        return;
      }
      this.addWatchFile(databaseFile);
    },
  };
}

export default defineConfig({
  base: "./",
  define: {
    __APP_VERSION__: JSON.stringify(packageJson.version),
  },
  plugins: [react(), tailwindcss(), usageDatabasePlugin()],
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  server: {
    host: "127.0.0.1",
  },
  build: {
    target: "es2022",
  },
});
