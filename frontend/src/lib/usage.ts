import { getModelPrice } from "../data/pricing";

export interface UsageRow {
  platform: string;
  provider: string;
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
  platformCount: number;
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

export interface ProviderTokenProportion {
  provider: string;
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
  const platforms = new Set<string>();

  for (const row of rows) {
    const { cachedInput, uncachedInput } = splitInputTokens(row);
    totalCachedInput += cachedInput;
    totalUncachedInput += uncachedInput;
    totalOutput += row.outputTokens;
    models.add(row.modelId);
    platforms.add(row.platform);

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
    platformCount: platforms.size,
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
): ModelTokenProportion[] {
  const totalsByModel = new Map<string, number>();

  for (const row of rows) {
    const { cachedInput, uncachedInput } = splitInputTokens(row);
    const totalTokens = cachedInput + uncachedInput + row.outputTokens;
    totalsByModel.set(
      row.modelId,
      (totalsByModel.get(row.modelId) ?? 0) + totalTokens,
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

export function buildProviderTokenProportions(
  rows: readonly UsageRow[],
): ProviderTokenProportion[] {
  const totalsByProvider = new Map<string, number>();

  for (const row of rows) {
    const { cachedInput, uncachedInput } = splitInputTokens(row);
    const totalTokens = cachedInput + uncachedInput + row.outputTokens;
    const provider = getProviderGroup(row.provider);
    totalsByProvider.set(
      provider,
      (totalsByProvider.get(provider) ?? 0) + totalTokens,
    );
  }

  const total = [...totalsByProvider.values()].reduce(
    (sum, totalTokens) => sum + totalTokens,
    0,
  );
  return [...totalsByProvider.entries()]
    .map(([provider, totalTokens]) => ({
      provider,
      totalTokens,
      ratio: total > 0 ? totalTokens / total : 0,
    }))
    .sort(
      (left, right) =>
        right.totalTokens - left.totalTokens ||
        left.provider.localeCompare(right.provider),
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

export type ProviderBillingType = "postpaid" | "plan";

export interface ProviderMetadata {
  label: string;
  billingType: ProviderBillingType;
}

export const PROVIDER_METADATA: Readonly<Record<string, ProviderMetadata>> =
  Object.freeze({
    "opencode-go": Object.freeze({
      label: "OpenCode Go",
      billingType: "plan",
    }),
    deepseek: Object.freeze({
      label: "DeepSeek",
      billingType: "postpaid",
    }),
    commandcode: Object.freeze({
      label: "Command Code",
      billingType: "plan",
    }),
    qianwen: Object.freeze({
      label: "千问AI平台",
      billingType: "plan",
    }),
    "baidu-qianfan": Object.freeze({
      label: "百度千帆",
      billingType: "plan",
    }),
  });

export const PROVIDER_BILLING_LABELS: Readonly<
  Record<ProviderBillingType, string>
> = Object.freeze({
  postpaid: "按量计费",
  plan: "Plan",
});

export const PROVIDER_LABELS: Readonly<Record<string, string>> = Object.freeze(
  Object.fromEntries(
    Object.entries(PROVIDER_METADATA).map(([provider, metadata]) => [
      provider,
      metadata.label,
    ]),
  ),
);

export function getProviderMetadata(provider: string): ProviderMetadata | null {
  return (
    PROVIDER_METADATA[provider] ??
    PROVIDER_METADATA[getProviderGroup(provider)] ??
    null
  );
}

export function getProviderGroup(provider: string): string {
  const separator = provider.indexOf("/");
  return separator === -1 ? provider : provider.slice(0, separator);
}

export function getProviderLabel(provider: string): string {
  return getProviderMetadata(provider)?.label ?? provider;
}

export function getProviderBillingType(
  provider: string,
): ProviderBillingType | null {
  return getProviderMetadata(provider)?.billingType ?? null;
}
