import { describe, expect, it } from "vitest";

import { getModelPrice } from "../src/data/pricing";
import {
  addDays,
  buildDailyUsage,
  buildHarnessTokenProportions,
  buildModelTokenProportions,
  buildTokenProportions,
  DEEPSEEK_FLASH_MODEL_ID,
  DEEPSEEK_PRO_MODEL_ID,
  estimateRowCost,
  filterRowsByRange,
  getAvailableRange,
  getHarnessLabel,
  getModelDistributionId,
  isValidRange,
  summarizeRows,
  type UsageRow,
} from "../src/lib/usage";

const rows: UsageRow[] = [
  {
    harness: "codex",
    date: "2026-11-26",
    modelId: "deepseek/deepseek-v4.1-flash-1017",
    inputTokens: 1_000_000,
    outputTokens: 100_000,
    cachedTokens: 750_000,
  },
  {
    harness: "codex",
    date: "2026-11-26",
    modelId: "zhipu/glm-5.3",
    inputTokens: 500_000,
    outputTokens: 20_000,
    cachedTokens: 100_000,
  },
  {
    harness: "opencode",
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

  it("prices Command Code GPT rows using the documented USD-to-CNY conversion", () => {
    const sol = {
      ...rows[0],
      harness: "codex",
      modelId: "openai/gpt-5.6-sol",
      inputTokens: 45_995,
      outputTokens: 22,
      cachedTokens: 0,
    };
    const luna = {
      ...rows[0],
      harness: "claude-code",
      modelId: "openai/gpt-6-luna",
      inputTokens: 24_022,
      outputTokens: 76,
      cachedTokens: 0,
    };

    const solPrice = getModelPrice("openai/gpt-5.6-sol");
    const lunaPrice = getModelPrice("openai/gpt-6-luna");
    expect(solPrice?.inputPerMillion).toBeCloseTo(33.519, 12);
    expect(solPrice?.cachedInputPerMillion).toBeCloseTo(3.3519, 12);
    expect(solPrice?.outputPerMillion).toBeCloseTo(201.114, 12);
    expect(lunaPrice?.inputPerMillion).toBeCloseTo(0.67038, 12);
    expect(lunaPrice?.cachedInputPerMillion).toBeCloseTo(0.067038, 12);
    expect(lunaPrice?.outputPerMillion).toBeCloseTo(3.3519, 12);
    expect(estimateRowCost(sol)).toBeCloseTo(
      ((45_995 * 5 + 22 * 30) * 6.7038) / 1_000_000,
      12,
    );
    expect(estimateRowCost(luna)).toBeCloseTo(
      ((24_022 * 0.1 + 76 * 0.5) * 6.7038) / 1_000_000,
      12,
    );
    expect(summarizeRows([...rows, sol, luna]).unpricedRowCount).toBe(0);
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
    expect(summary.harnessCount).toBe(2);
  });

  it("builds proportions for the three token categories", () => {
    const proportions = buildTokenProportions(summarizeRows(rows));

    expect(proportions.map(({ key, value }) => ({ key, value }))).toEqual([
      { key: "cachedInput", value: 2_350_000 },
      { key: "uncachedInput", value: 1_150_000 },
      { key: "output", value: 320_000 },
    ]);
    expect(
      proportions.reduce((sum, proportion) => sum + proportion.ratio, 0),
    ).toBeCloseTo(1, 10);
    expect(proportions[0].ratio).toBeCloseTo(2_350_000 / 3_820_000, 10);
  });

  it("aggregates total tokens by model and sorts them from largest to smallest", () => {
    const proportions = buildModelTokenProportions([
      ...rows,
      {
        ...rows[0],
        date: "2026-11-29",
      },
      {
        ...rows[0],
        harness: "pi",
      },
    ]);

    expect(
      proportions.map(({ modelId, totalTokens }) => ({
        modelId,
        totalTokens,
      })),
    ).toEqual([
      {
        modelId: "deepseek/deepseek-v4.1-flash-1017",
        totalTokens: 3_300_000,
      },
      {
        modelId: "deepseek/deepseek-v4.1-flash",
        totalTokens: 2_200_000,
      },
      {
        modelId: "zhipu/glm-5.3",
        totalTokens: 520_000,
      },
    ]);
    expect(proportions[0].ratio).toBeCloseTo(3_300_000 / 6_020_000, 10);
    expect(buildModelTokenProportions([])).toEqual([]);
  });

  it("optionally merges DeepSeek flash and pro model variants", () => {
    const mergeRows: UsageRow[] = [
      ...rows,
      {
        ...rows[0],
        modelId: "deepseek/deepseek-v4-pro",
        inputTokens: 1_000_000,
        outputTokens: 0,
        cachedTokens: 0,
      },
      {
        ...rows[0],
        modelId: "deepseek/deepseek-v5-pro-preview",
        inputTokens: 300_000,
        outputTokens: 0,
        cachedTokens: 0,
      },
      {
        ...rows[0],
        modelId: "deepseek/deepseek-chat",
        inputTokens: 100_000,
        outputTokens: 0,
        cachedTokens: 0,
      },
      {
        ...rows[0],
        modelId: "zhipu/flash-pro",
        inputTokens: 50_000,
        outputTokens: 0,
        cachedTokens: 0,
      },
    ];

    expect(getModelDistributionId("deepseek/deepseek-v4.1-flash", false)).toBe(
      "deepseek/deepseek-v4.1-flash",
    );
    expect(getModelDistributionId("deepseek/deepseek-v4.1-flash", true)).toBe(
      DEEPSEEK_FLASH_MODEL_ID,
    );
    expect(getModelDistributionId("deepseek/deepseek-v4-pro", true)).toBe(
      DEEPSEEK_PRO_MODEL_ID,
    );
    expect(getModelDistributionId("zhipu/flash-pro", true)).toBe(
      "zhipu/flash-pro",
    );

    const proportions = buildModelTokenProportions(mergeRows, {
      mergeDeepSeekModels: true,
    });
    const total = 5_270_000;

    expect(
      proportions.map(({ modelId, totalTokens }) => ({
        modelId,
        totalTokens,
      })),
    ).toEqual([
      { modelId: DEEPSEEK_FLASH_MODEL_ID, totalTokens: 3_300_000 },
      { modelId: DEEPSEEK_PRO_MODEL_ID, totalTokens: 1_300_000 },
      { modelId: "zhipu/glm-5.3", totalTokens: 520_000 },
      { modelId: "deepseek/deepseek-chat", totalTokens: 100_000 },
      { modelId: "zhipu/flash-pro", totalTokens: 50_000 },
    ]);
    expect(proportions[0].ratio).toBeCloseTo(3_300_000 / total, 10);
    expect(proportions[1].ratio).toBeCloseTo(1_300_000 / total, 10);
    expect(
      proportions.reduce((sum, proportion) => sum + proportion.ratio, 0),
    ).toBeCloseTo(1, 10);
  });

  it("aggregates total tokens by harness and sorts them from largest to smallest", () => {
    const proportions = buildHarnessTokenProportions([
      ...rows,
      {
        ...rows[0],
        date: "2026-11-29",
      },
      {
        ...rows[0],
        harness: "pi",
      },
    ]);

    expect(
      proportions.map(({ harness, totalTokens }) => ({
        harness,
        totalTokens,
      })),
    ).toEqual([
      { harness: "codex", totalTokens: 2_720_000 },
      { harness: "opencode", totalTokens: 2_200_000 },
      { harness: "pi", totalTokens: 1_100_000 },
    ]);
    expect(proportions[0].ratio).toBeCloseTo(2_720_000 / 6_020_000, 10);
    expect(proportions[1].ratio).toBeCloseTo(2_200_000 / 6_020_000, 10);
    expect(buildHarnessTokenProportions([])).toEqual([]);
  });

  it("reports an unpriced model count instead of silently hiding missing prices", () => {
    const summary = summarizeRows([
      ...rows,
      { ...rows[0], modelId: "deepseek/unpriced-model" },
    ]);

    expect(summary.unpricedRowCount).toBe(1);
    expect(summary.unpricedModels).toEqual(["deepseek/unpriced-model"]);
  });

  it("translates known harness identifiers and preserves unknown ones", () => {
    expect(getHarnessLabel("codex")).toBe("Codex");
    expect(getHarnessLabel("claude-code")).toBe("Claude Code");
    expect(getHarnessLabel("pi")).toBe("Pi");
    expect(getHarnessLabel("oh-my-pi")).toBe("omp");
    expect(getHarnessLabel("opencode")).toBe("OpenCode");
    expect(getHarnessLabel("custom-harness")).toBe("custom-harness");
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
