import { getModelPrice } from "../data/pricing";

export interface UsageRow {
  harness: string;
  date: string;
  modelId: string;
  inputTokens: number;
  outputTokens: number;
  cachedTokens: number;
}

export interface DateRange {
  start: string;
  end: string;
}

export type TokenMetric = "cachedInput" | "uncachedInput" | "output";
export type ChartDimension = "token" | "cost";

export interface UsageSummary {
  totalCachedInput: number;
  totalUncachedInput: number;
  totalOutput: number;
  cacheHitRate: number | null;
  estimatedCost: number;
  pricedCost: number;
  unpricedRowCount: number;
  unpricedModels: string[];
  rowCount: number;
  modelCount: number;
  harnessCount: number;
}

export interface TokenProportion {
  key: TokenMetric;
  value: number;
  ratio: number;
}

export interface ModelTokenProportion {
  modelId: string;
  totalTokens: number;
  ratio: number;
}

export interface BuildModelTokenProportionsOptions {
  mergeDeepSeekModels?: boolean;
}

export interface HarnessTokenProportion {
  harness: string;
  totalTokens: number;
  ratio: number;
}

export interface DailyUsage {
  date: string;
  cachedInput: number;
  uncachedInput: number;
  output: number;
  cost: number;
  unpricedRowCount: number;
}

export const ALL_TOKEN_METRICS: readonly TokenMetric[] = Object.freeze([
  "cachedInput",
  "uncachedInput",
  "output",
]);

export const DEEPSEEK_FLASH_MODEL_ID = "deepseek/deepseek-flash";
export const DEEPSEEK_PRO_MODEL_ID = "deepseek/deepseek-pro";

export function getModelDistributionId(
  modelId: string,
  mergeDeepSeekModels: boolean,
): string {
  if (!mergeDeepSeekModels) {
    return modelId;
  }
  if (/^deepseek\/.*flash/.test(modelId)) {
    return DEEPSEEK_FLASH_MODEL_ID;
  }
  if (/^deepseek\/.*pro/.test(modelId)) {
    return DEEPSEEK_PRO_MODEL_ID;
  }
  return modelId;
}

export function isValidIsoDate(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    return false;
  }
  const [year, month, day] = value.split("-").map(Number);
  const parsed = new Date(Date.UTC(year, month - 1, day));
  return (
    parsed.getUTCFullYear() === year &&
    parsed.getUTCMonth() === month - 1 &&
    parsed.getUTCDate() === day
  );
}

export function isValidRange(range: DateRange): boolean {
  return (
    isValidIsoDate(range.start) &&
    isValidIsoDate(range.end) &&
    range.start <= range.end
  );
}

export function filterRowsByRange(
  rows: readonly UsageRow[],
  range: DateRange,
): UsageRow[] {
  if (!isValidRange(range)) {
    return [];
  }
  return rows.filter((row) => row.date >= range.start && row.date <= range.end);
}

export function estimateRowCost(row: UsageRow): number | null {
  const price = getModelPrice(row.modelId);
  if (!price) {
    return null;
  }
  const { cachedInput, uncachedInput } = splitInputTokens(row);
  return (
    (uncachedInput * price.inputPerMillion +
      cachedInput * price.cachedInputPerMillion +
      row.outputTokens * price.outputPerMillion) /
    1_000_000
  );
}

function splitInputTokens(row: UsageRow): {
  cachedInput: number;
  uncachedInput: number;
} {
  const cachedInput = Math.min(row.cachedTokens, row.inputTokens);
  return {
    cachedInput,
    uncachedInput: row.inputTokens - cachedInput,
  };
}

export function summarizeRows(rows: readonly UsageRow[]): UsageSummary {
  let totalCachedInput = 0;
  let totalUncachedInput = 0;
  let totalOutput = 0;
  let pricedCost = 0;
  let unpricedRowCount = 0;
  const unpricedModels = new Set<string>();
  const models = new Set<string>();
  const harnesses = new Set<string>();

  for (const row of rows) {
    const { cachedInput, uncachedInput } = splitInputTokens(row);
    totalCachedInput += cachedInput;
    totalUncachedInput += uncachedInput;
    totalOutput += row.outputTokens;
    models.add(row.modelId);
    harnesses.add(row.harness);

    const cost = estimateRowCost(row);
    if (cost === null) {
      unpricedRowCount += 1;
      unpricedModels.add(row.modelId);
    } else {
      pricedCost += cost;
    }
  }

  const totalInput = totalCachedInput + totalUncachedInput;
  return {
    totalCachedInput,
    totalUncachedInput,
    totalOutput,
    cacheHitRate: totalInput > 0 ? totalCachedInput / totalInput : null,
    estimatedCost: pricedCost,
    pricedCost,
    unpricedRowCount,
    unpricedModels: [...unpricedModels].sort(),
    rowCount: rows.length,
    modelCount: models.size,
    harnessCount: harnesses.size,
  };
}

export function buildTokenProportions(
  summary: Pick<
    UsageSummary,
    "totalCachedInput" | "totalUncachedInput" | "totalOutput"
  >,
): TokenProportion[] {
  const entries: [TokenMetric, number][] = [
    ["cachedInput", summary.totalCachedInput],
    ["uncachedInput", summary.totalUncachedInput],
    ["output", summary.totalOutput],
  ];
  const total = entries.reduce((sum, [, value]) => sum + value, 0);
  return entries.map(([key, value]) => ({
    key,
    value,
    ratio: total > 0 ? value / total : 0,
  }));
}

export function buildModelTokenProportions(
  rows: readonly UsageRow[],
  options: BuildModelTokenProportionsOptions = {},
): ModelTokenProportion[] {
  const { mergeDeepSeekModels = false } = options;
  const totalsByModel = new Map<string, number>();

  for (const row of rows) {
    const { cachedInput, uncachedInput } = splitInputTokens(row);
    const totalTokens = cachedInput + uncachedInput + row.outputTokens;
    const modelId = getModelDistributionId(
      row.modelId,
      mergeDeepSeekModels,
    );
    totalsByModel.set(
      modelId,
      (totalsByModel.get(modelId) ?? 0) + totalTokens,
    );
  }

  const total = [...totalsByModel.values()].reduce(
    (sum, totalTokens) => sum + totalTokens,
    0,
  );
  return [...totalsByModel.entries()]
    .map(([modelId, totalTokens]) => ({
      modelId,
      totalTokens,
      ratio: total > 0 ? totalTokens / total : 0,
    }))
    .sort(
      (left, right) =>
        right.totalTokens - left.totalTokens ||
        left.modelId.localeCompare(right.modelId),
    );
}

export function buildHarnessTokenProportions(
  rows: readonly UsageRow[],
): HarnessTokenProportion[] {
  const totalsByHarness = new Map<string, number>();

  for (const row of rows) {
    const { cachedInput, uncachedInput } = splitInputTokens(row);
    const totalTokens = cachedInput + uncachedInput + row.outputTokens;
    totalsByHarness.set(
      row.harness,
      (totalsByHarness.get(row.harness) ?? 0) + totalTokens,
    );
  }

  const total = [...totalsByHarness.values()].reduce(
    (sum, totalTokens) => sum + totalTokens,
    0,
  );
  return [...totalsByHarness.entries()]
    .map(([harness, totalTokens]) => ({
      harness,
      totalTokens,
      ratio: total > 0 ? totalTokens / total : 0,
    }))
    .sort(
      (left, right) =>
        right.totalTokens - left.totalTokens ||
        left.harness.localeCompare(right.harness),
    );
}

export function addDays(isoDate: string, amount: number): string {
  const [year, month, day] = isoDate.split("-").map(Number);
  const date = new Date(Date.UTC(year, month - 1, day + amount));
  return date.toISOString().slice(0, 10);
}

export function datesInRange(range: DateRange): string[] {
  if (!isValidRange(range)) {
    return [];
  }
  const dates: string[] = [];
  let current = range.start;
  while (current <= range.end) {
    dates.push(current);
    current = addDays(current, 1);
  }
  return dates;
}

export function getAvailableRange(rows: readonly UsageRow[]): DateRange | null {
  if (rows.length === 0) {
    return null;
  }
  let start = rows[0].date;
  let end = rows[0].date;
  for (const row of rows) {
    if (row.date < start) start = row.date;
    if (row.date > end) end = row.date;
  }
  return { start, end };
}

export function buildDailyUsage(
  rows: readonly UsageRow[],
  range: DateRange,
): DailyUsage[] {
  const byDate = new Map<string, DailyUsage>();
  for (const date of datesInRange(range)) {
    byDate.set(date, {
      date,
      cachedInput: 0,
      uncachedInput: 0,
      output: 0,
      cost: 0,
      unpricedRowCount: 0,
    });
  }

  for (const row of rows) {
    const point = byDate.get(row.date);
    if (!point) continue;
    const { cachedInput, uncachedInput } = splitInputTokens(row);
    point.cachedInput += cachedInput;
    point.uncachedInput += uncachedInput;
    point.output += row.outputTokens;
    const cost = estimateRowCost(row);
    if (cost === null) {
      point.unpricedRowCount += 1;
    } else {
      point.cost += cost;
    }
  }

  return [...byDate.values()];
}

export function getTokenMetricValue(
  point: DailyUsage,
  metric: TokenMetric,
): number {
  switch (metric) {
    case "cachedInput":
      return point.cachedInput;
    case "uncachedInput":
      return point.uncachedInput;
    case "output":
      return point.output;
  }
}

export const TOKEN_METRIC_LABELS: Readonly<Record<TokenMetric, string>> =
  Object.freeze({
    cachedInput: "命中缓存的输入",
    uncachedInput: "未命中缓存的输入",
    output: "输出",
  });

export interface HarnessMetadata {
  label: string;
}

export const HARNESS_METADATA: Readonly<Record<string, HarnessMetadata>> =
  Object.freeze({
    codex: Object.freeze({
      label: "Codex",
    }),
    "claude-code": Object.freeze({
      label: "Claude Code",
    }),
    pi: Object.freeze({
      label: "Pi",
    }),
    "oh-my-pi": Object.freeze({
      label: "omp",
    }),
    opencode: Object.freeze({
      label: "OpenCode",
    }),
  });

export function getHarnessLabel(harness: string): string {
  return HARNESS_METADATA[harness]?.label ?? harness;
}
