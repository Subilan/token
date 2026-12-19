const INTEGER_FORMATTER = new Intl.NumberFormat("zh-CN", {
  maximumFractionDigits: 0,
});

const CURRENCY_FORMATTER = new Intl.NumberFormat("zh-CN", {
  style: "currency",
  currency: "CNY",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const COMPACT_CURRENCY_FORMATTER = new Intl.NumberFormat("zh-CN", {
  style: "currency",
  currency: "CNY",
  notation: "compact",
  maximumFractionDigits: 1,
});

export function formatInteger(value: number): string {
  return INTEGER_FORMATTER.format(Math.round(value));
}

export function formatCompactTokens(value: number): string {
  const absolute = Math.abs(value);
  if (absolute >= 100_000_000) {
    return `${trimTrailingZeroes((value / 100_000_000).toFixed(2))} 亿`;
  }
  if (absolute >= 10_000) {
    return `${trimTrailingZeroes((value / 10_000).toFixed(2))} 万`;
  }
  return INTEGER_FORMATTER.format(value);
}

export function formatCompactCount(value: number): string {
  const absolute = Math.abs(value);
  if (absolute >= 100_000_000) {
    return `${trimTrailingZeroes((value / 100_000_000).toFixed(1))}亿`;
  }
  if (absolute >= 10_000) {
    return `${trimTrailingZeroes((value / 10_000).toFixed(1))}万`;
  }
  return trimTrailingZeroes(value.toFixed(absolute < 10 ? 1 : 0));
}

export function formatCurrency(value: number): string {
  return CURRENCY_FORMATTER.format(value);
}

export function formatCompactCurrency(value: number): string {
  if (Math.abs(value) < 1_000) {
    return `¥${trimTrailingZeroes(value.toFixed(value < 10 ? 2 : 0))}`;
  }
  return COMPACT_CURRENCY_FORMATTER.format(value);
}

export function formatPercent(rate: number | null): string {
  if (rate === null || !Number.isFinite(rate)) {
    return "—";
  }
  return `${(rate * 100).toFixed(2)}%`;
}

export function formatShortDate(isoDate: string): string {
  return isoDate.slice(5);
}

export function formatRangeLabel(range: { start: string; end: string }): string {
  if (range.start === range.end) {
    return range.start;
  }
  return `${range.start} — ${range.end}`;
}

function trimTrailingZeroes(value: string): string {
  return value.includes(".")
    ? value.replace(/\.?0+$/, "")
    : value;
}
