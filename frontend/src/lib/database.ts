import { usageRows } from "virtual:usage-data";

import type { UsageRow } from "./usage";

export async function loadUsageRows(signal?: AbortSignal): Promise<UsageRow[]> {
  if (signal?.aborted) {
    throw new DOMException("加载用量数据已取消", "AbortError");
  }
  return usageRows;
}
