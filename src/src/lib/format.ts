const INTEGER_FORMATTER = new Intl.NumberFormat("zh-CN", {
  maximumFractionDigits: 0,
});

const CURRENCY_FORMATTER = new Intl.NumberFormat("zh-CN", {
  style: "currency",
  currency: "CNY",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const COMPACT_UNITS = [
  { threshold: 1_000_000_000_000, suffix: "T" },
  { threshold: 1_000_000_000, suffix: "B" },
  { threshold: 1_000_000, suffix: "M" },
  { threshold: 1_000, suffix: "K" },
] as const;

export function formatInteger(value: number): string {
  return INTEGER_FORMATTER.format(Math.round(value));
}

export function formatCompactTokens(value: number): string {
  const compact = formatCompactUnit(value, 2);
  if (compact !== null) {
    return compact;
  }
  return INTEGER_FORMATTER.format(value);
}

export function formatCompactCount(value: number): string {
  const compact = formatCompactUnit(value, 1);
  if (compact !== null) {
    return compact;
  }
  const absolute = Math.abs(value);
  return trimTrailingZeroes(value.toFixed(absolute < 10 ? 1 : 0));
}

export function formatCurrency(value: number): string {
  return CURRENCY_FORMATTER.format(value);
}

export function formatCompactCurrency(value: number): string {
  if (Math.abs(value) < 1_000) {
    return `¥${trimTrailingZeroes(value.toFixed(value < 10 ? 2 : 0))}`;
  }
  return `¥${formatCompactUnit(value, 1)}`;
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

function formatCompactUnit(
  value: number,
  maximumFractionDigits: number,
): string | null {
  const absolute = Math.abs(value);
  let unitIndex = COMPACT_UNITS.findIndex(
    ({ threshold }) => absolute >= threshold,
  );
  if (unitIndex === -1) {
    return null;
  }

  let unit = COMPACT_UNITS[unitIndex];
  let formatted = trimTrailingZeroes(
    (value / unit.threshold).toFixed(maximumFractionDigits),
  );
  while (unitIndex > 0 && Math.abs(Number(formatted)) >= 1_000) {
    unitIndex -= 1;
    unit = COMPACT_UNITS[unitIndex];
    formatted = trimTrailingZeroes(
      (value / unit.threshold).toFixed(maximumFractionDigits),
    );
  }
  return `${formatted}${unit.suffix}`;
}

function trimTrailingZeroes(value: string): string {
  return value.includes(".")
    ? value.replace(/\.?0+$/, "")
    : value;
}
