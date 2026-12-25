/// <reference types="vite/client" />

declare const __APP_VERSION__: string;

declare module "virtual:usage-data" {
  export const usageRows: import("./lib/usage").UsageRow[];
}
