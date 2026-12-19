import initSqlJs, {
  type Database,
  type SqlJsStatic,
  type SqlValue,
} from "sql.js";
import wasmUrl from "sql.js/dist/sql-wasm.wasm?url";

import type { UsageRow } from "./usage";

let sqlPromise: Promise<SqlJsStatic> | null = null;

async function getSqlConstructor() {
  if (!sqlPromise) {
    sqlPromise = initSqlJs({
      locateFile: () => wasmUrl,
    });
  }
  return (await sqlPromise).Database;
}

function databaseUrl(): string {
  return new URL("usage.sqlite3", document.baseURI).toString();
}

function asNonNegativeInteger(value: SqlValue, field: string): number {
  if (typeof value !== "number" || !Number.isFinite(value) || value < 0) {
    throw new Error(`usage.sqlite3 字段 ${field} 不是有效的非负整数`);
  }
  return value;
}

function asString(value: SqlValue, field: string): string {
  if (typeof value !== "string" || value.length === 0) {
    throw new Error(`usage.sqlite3 字段 ${field} 不是有效文本`);
  }
  return value;
}

function readRows(database: Database): UsageRow[] {
  const tableInfo = database.exec("PRAGMA table_info(usage_records)");
  const columns = tableInfo[0]?.values.map((row) => String(row[1])) ?? [];
  if (columns.length === 0) {
    throw new Error("usage.sqlite3 中不存在 usage_records 表");
  }
  const modelColumn = columns.includes("model_id")
    ? "model_id"
    : "'unknown' AS model_id";
  const providerColumn = columns.includes("provider")
    ? "provider"
    : "platform AS provider";
  const statement = database.prepare(`
    SELECT
      platform,
      ${providerColumn},
      date,
      ${modelColumn},
      input_tokens,
      output_tokens,
      cached_tokens
    FROM usage_records
    ORDER BY date ASC, platform ASC, model_id ASC
  `);

  const rows: UsageRow[] = [];
  try {
    while (statement.step()) {
      const raw = statement.getAsObject();
      const inputTokens = asNonNegativeInteger(raw.input_tokens, "input_tokens");
      const cachedTokens = asNonNegativeInteger(raw.cached_tokens, "cached_tokens");
      if (cachedTokens > inputTokens) {
        throw new Error("usage.sqlite3 中存在 cached_tokens 大于 input_tokens 的记录");
      }
      rows.push({
        platform: asString(raw.platform, "platform"),
        provider: asString(raw.provider, "provider"),
        date: asString(raw.date, "date"),
        modelId: asString(raw.model_id, "model_id"),
        inputTokens,
        outputTokens: asNonNegativeInteger(raw.output_tokens, "output_tokens"),
        cachedTokens,
      });
    }
  } finally {
    statement.free();
  }
  return rows;
}

export async function loadUsageRows(signal?: AbortSignal): Promise<UsageRow[]> {
  const [DatabaseConstructor, response] = await Promise.all([
    getSqlConstructor(),
    fetch(databaseUrl(), { cache: "no-store", signal }),
  ]);
  if (!response.ok) {
    throw new Error(`读取 usage.sqlite3 失败（HTTP ${response.status}）`);
  }
  const bytes = new Uint8Array(await response.arrayBuffer());
  let database: Database | null = null;
  try {
    database = new DatabaseConstructor(bytes);
    return readRows(database);
  } catch (error) {
    if (error instanceof Error) {
      throw error;
    }
    throw new Error("无法解析 usage.sqlite3");
  } finally {
    database?.close();
  }
}
