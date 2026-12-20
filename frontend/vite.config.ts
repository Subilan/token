import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

const databaseFile = fileURLToPath(
  new URL("../usage-client.sqlite3", import.meta.url),
);

function usageDatabasePlugin(): Plugin {
  let command: "build" | "serve" = "serve";
  return {
    name: "usage-database",
    configResolved(config) {
      command = config.command;
    },
    configureServer(server) {
      server.watcher.add(databaseFile);
      const reload = (changedPath: string) => {
        if (resolve(changedPath) === resolve(databaseFile)) {
          server.ws.send({ type: "full-reload", path: "*" });
        }
      };
      server.watcher.on("change", reload);
      server.watcher.on("add", reload);

      server.middlewares.use((request, response, next) => {
        const pathname = new URL(
          request.url ?? "/",
          "http://localhost",
        ).pathname;
        if (!pathname.endsWith("/usage-client.sqlite3")) {
          next();
          return;
        }
        try {
          const contents = readFileSync(databaseFile);
          response.statusCode = 200;
          response.setHeader("Content-Type", "application/vnd.sqlite3");
          response.setHeader("Cache-Control", "no-store, max-age=0");
          response.end(contents);
        } catch (error) {
          next(error);
        }
      });
    },
    buildStart() {
      if (command !== "build") {
        return;
      }
      this.addWatchFile(databaseFile);
      this.emitFile({
        type: "asset",
        fileName: "usage-client.sqlite3",
        source: readFileSync(databaseFile),
      });
    },
  };
}

export default defineConfig({
  base: "./",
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
