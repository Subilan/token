import { describe, expect, it } from "vitest";

import {
  formatCompactCount,
  formatCompactCurrency,
  formatCompactTokens,
} from "../src/lib/format";

describe("compact number formatting", () => {
  it("formats token counts with English K/M/B/T units", () => {
    expect(formatCompactTokens(999)).toBe("999");
    expect(formatCompactTokens(1_500)).toBe("1.5K");
    expect(formatCompactTokens(2_345_678)).toBe("2.35M");
    expect(formatCompactTokens(9_195_000_000)).toBe("9.2B");
    expect(formatCompactTokens(1_250_000_000_000)).toBe("1.25T");
  });

  it("promotes values that round up to the next unit", () => {
    expect(formatCompactTokens(999_999)).toBe("1M");
    expect(formatCompactCount(999_950)).toBe("1M");
  });

  it("formats chart counts and currency with compact English suffixes", () => {
    expect(formatCompactCount(1_500_000)).toBe("1.5M");
    expect(formatCompactCount(450_000_000)).toBe("450M");
    expect(formatCompactCurrency(1_234)).toBe("¥1.2K");
    expect(formatCompactCurrency(12_345_678)).toBe("¥12.3M");
    expect(formatCompactCurrency(1_234_567_890)).toBe("¥1.2B");
    expect(formatCompactCurrency(1_234_567_890_123)).toBe("¥1.2T");
  });
});
