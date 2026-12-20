/// <reference types="vite/client" />

declare module "virtual:usage-data" {
  export const usageRows: import("./lib/usage").UsageRow[];
}
