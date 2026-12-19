import { describe, expect, it } from "vitest";

import {
  addDays,
  buildDailyUsage,
  estimateRowCost,
  filterRowsByRange,
  getAvailableRange,
  isValidRange,
  summarizeRows,
  type UsageRow,
} from "../src/lib/usage";

const rows: UsageRow[] = [
  {
    platform: "qianfan",
    date: "2026-11-26",
    modelId: "deepseek/deepseek-v4.1-flash-1017",
    inputTokens: 1_000_000,
    outputTokens: 100_000,
    cachedTokens: 750_000,
  },
  {
    platform: "qianfan",
    date: "2026-11-26",
    modelId: "zhipu/glm-5.3",
    inputTokens: 500_000,
    outputTokens: 20_000,
    cachedTokens: 100_000,
  },
  {
    platform: "opencode",
    date: "2026-11-28",
    modelId: "deepseek/deepseek-v4.1-flash",
    inputTokens: 2_000_000,
    outputTokens: 200_000,
    cachedTokens: 1_500_000,
  },
];

describe("usage calculations", () => {
  it("uses uncached input, cached input, and output prices without double counting", () => {
    const deepseekCost = estimateRowCost(rows[0]);
    expect(deepseekCost).toBeCloseTo(1.33, 8);

    const glmCost = estimateRowCost(rows[1]);
    expect(glmCost).toBeCloseTo(3.96, 8);
  });

  it("returns null for unknown models so unpriced usage stays visible", () => {
    expect(
      estimateRowCost({
        ...rows[0],
        modelId: "unknown",
      }),
    ).toBeNull();
  });

  it("summarizes input, output, cache hit rate, and estimated cost", () => {
    const summary = summarizeRows(rows);

    expect(summary.totalCachedInput).toBe(2_350_000);
    expect(summary.totalUncachedInput).toBe(1_150_000);
    expect(summary.totalOutput).toBe(320_000);
    expect(summary.cacheHitRate).toBeCloseTo(2_350_000 / 3_500_000, 10);
    expect(summary.estimatedCost).toBeCloseTo(1.33 + 3.96 + 2.66, 8);
    expect(summary.unpricedRowCount).toBe(0);
    expect(summary.modelCount).toBe(3);
    expect(summary.platformCount).toBe(2);
  });

  it("reports an unpriced model count instead of silently hiding missing prices", () => {
    const summary = summarizeRows([
      ...rows,
      { ...rows[0], modelId: "deepseek/unpriced-model" },
    ]);

    expect(summary.unpricedRowCount).toBe(1);
    expect(summary.unpricedModels).toEqual(["deepseek/unpriced-model"]);
  });

  it("filters and expands a date range into continuous daily points", () => {
    const range = { start: "2026-11-26", end: "2026-11-28" };
    const filtered = filterRowsByRange(rows, range);
    const daily = buildDailyUsage(filtered, range);

    expect(daily.map((point) => point.date)).toEqual([
      "2026-11-26",
      "2026-11-27",
      "2026-11-28",
    ]);
    expect(daily[0].cachedInput).toBe(850_000);
    expect(daily[0].uncachedInput).toBe(650_000);
    expect(daily[0].cachedInput + daily[0].uncachedInput).toBe(1_500_000);
    expect(daily[0].cost).toBeCloseTo(1.33 + 3.96, 8);
    expect(daily[1]).toMatchObject({
      cachedInput: 0,
      uncachedInput: 0,
      output: 0,
      cost: 0,
    });
    expect(daily[2].cachedInput).toBe(1_500_000);
    expect(daily[2].uncachedInput).toBe(500_000);
  });

  it("validates ranges and handles calendar boundaries", () => {
    expect(isValidRange({ start: "2026-12-01", end: "2026-12-01" })).toBe(true);
    expect(isValidRange({ start: "2026-12-02", end: "2026-12-01" })).toBe(false);
    expect(isValidRange({ start: "2026-02-30", end: "2026-03-01" })).toBe(false);
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(addDays("2026-03-01", -1)).toBe("2026-02-28");
    expect(getAvailableRange(rows)).toEqual({
      start: "2026-11-26",
      end: "2026-11-28",
    });
  });
});
