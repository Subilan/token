import { ChartPieIcon } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Cell, Pie, PieChart } from "recharts";

import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart";
import {
  Empty,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "@/components/ui/empty";
import {
  formatCompactTokens,
  formatPercent,
} from "@/lib/format";
import {
  PROVIDER_BILLING_LABELS,
  TOKEN_METRIC_LABELS,
  buildModelTokenProportions,
  buildProviderTokenProportions,
  buildTokenProportions,
  getProviderMetadata,
  type ProviderBillingType,
  type TokenMetric,
  type UsageRow,
  type UsageSummary,
} from "@/lib/usage";
import { cn } from "@/lib/utils";

const TOKEN_COLORS: Readonly<Record<TokenMetric, string>> = Object.freeze({
  cachedInput: "var(--chart-cached-input)",
  uncachedInput: "var(--chart-uncached-input)",
  output: "var(--chart-output)",
});

const DISTRIBUTION_COLORS = [
  "var(--chart-model-1)",
  "var(--chart-model-2)",
  "var(--chart-model-3)",
  "var(--chart-model-4)",
  "var(--chart-model-5)",
  "var(--chart-model-6)",
  "var(--chart-model-7)",
  "var(--chart-model-8)",
  "var(--chart-model-9)",
  "var(--chart-model-10)",
] as const;

interface DistributionChip {
  label: string;
  billingType: ProviderBillingType;
}

interface DistributionItem {
  configKey: string;
  label: string;
  chip?: DistributionChip;
  value: number;
  ratio: number;
  color: string;
}

interface DistributionLegendProps {
  items: DistributionItem[];
  label: string;
}

function usePrefersReducedMotion(): boolean {
  const [prefersReducedMotion, setPrefersReducedMotion] = useState(() =>
    typeof window === "undefined"
      ? false
      : window.matchMedia("(prefers-reduced-motion: reduce)").matches,
  );

  useEffect(() => {
    const mediaQuery = window.matchMedia(
      "(prefers-reduced-motion: reduce)",
    );
    const handleChange = () =>
      setPrefersReducedMotion(mediaQuery.matches);
    mediaQuery.addEventListener("change", handleChange);
    return () => mediaQuery.removeEventListener("change", handleChange);
  }, []);

  return prefersReducedMotion;
}

function DistributionLegend({ items, label }: DistributionLegendProps) {
  return (
    <ul aria-label={label} className="grid gap-2">
      {items.map((item) => (
        <li key={item.configKey} className="flex items-center gap-3">
          <span
            aria-hidden="true"
            className="size-2.5 shrink-0 rounded-[3px]"
            style={{ backgroundColor: item.color }}
          />
          <div className="min-w-0 flex-1">
            <div className="flex min-w-0 items-center gap-2">
              <p
                className="min-w-0 truncate text-sm font-medium text-foreground"
                title={item.label}
              >
                {item.label}
              </p>
              {item.chip && (
                <Badge
                  variant="outline"
                  className={cn(
                    "h-5 shrink-0 px-2 text-[11px]",
                    item.chip.billingType === "plan"
                      ? "border-primary/30 bg-primary/10 text-primary"
                      : "border-border bg-muted/50 text-muted-foreground",
                  )}
                >
                  {item.chip.label}
                </Badge>
              )}
            </div>
            <p className="text-xs text-muted-foreground tabular-nums">
              {formatCompactTokens(item.value)} Token
            </p>
          </div>
          <span className="shrink-0 text-sm font-medium text-foreground tabular-nums">
            {formatPercent(item.ratio)}
          </span>
        </li>
      ))}
    </ul>
  );
}

interface DistributionPieCardProps {
  title: string;
  ariaLabel: string;
  legendLabel: string;
  items: DistributionItem[];
  animate: boolean;
}

function DistributionPieCard({
  title,
  ariaLabel,
  legendLabel,
  items,
  animate,
}: DistributionPieCardProps) {
  const chartConfig = useMemo<ChartConfig>(
    () =>
      Object.fromEntries(
        items.map((item) => [
          item.configKey,
          { label: item.label, color: item.color },
        ]),
      ),
    [items],
  );
  const pieData = useMemo(
    () =>
      items.map((item) => ({
        configKey: item.configKey,
        value: item.value,
        fill: item.color,
      })),
    [items],
  );

  return (
    <Card className="h-full">
      <CardHeader>
        <CardTitle role="heading" aria-level={2}>
          {title}
        </CardTitle>
      </CardHeader>
      <CardContent className="flex flex-1 flex-col gap-4">
        <ChartContainer
          config={chartConfig}
          className="mx-auto aspect-auto h-56 w-full max-w-[300px]"
          aria-label={ariaLabel}
        >
          <PieChart accessibilityLayer>
            <ChartTooltip
              content={
                <ChartTooltipContent indicator="dot" nameKey="configKey" />
              }
            />
            <Pie
              data={pieData}
              dataKey="value"
              nameKey="configKey"
              startAngle={90}
              endAngle={-270}
              outerRadius="88%"
              stroke="var(--background)"
              strokeWidth={2}
              isAnimationActive={animate}
              animationBegin={0}
              animationDuration={900}
              animationEasing="ease-out"
            >
              {pieData.map((entry) => (
                <Cell key={entry.configKey} fill={entry.fill} />
              ))}
            </Pie>
          </PieChart>
        </ChartContainer>
        <DistributionLegend items={items} label={legendLabel} />
      </CardContent>
    </Card>
  );
}

interface OverallUsageChartsProps {
  rows: UsageRow[];
  summary: UsageSummary;
}

export function OverallUsageCharts({
  rows,
  summary,
}: OverallUsageChartsProps) {
  const prefersReducedMotion = usePrefersReducedMotion();
  const tokenProportions = useMemo(
    () => buildTokenProportions(summary),
    [summary],
  );
  const modelProportions = useMemo(
    () => buildModelTokenProportions(rows),
    [rows],
  );
  const providerProportions = useMemo(
    () => buildProviderTokenProportions(rows),
    [rows],
  );
  const tokenItems = useMemo<DistributionItem[]>(
    () =>
      tokenProportions.map((item) => ({
        configKey: item.key,
        label: TOKEN_METRIC_LABELS[item.key],
        value: item.value,
        ratio: item.ratio,
        color: TOKEN_COLORS[item.key],
      })),
    [tokenProportions],
  );
  const modelItems = useMemo<DistributionItem[]>(
    () =>
      modelProportions.map((item, index) => ({
        configKey: `model-${index}`,
        label: item.modelId,
        value: item.totalTokens,
        ratio: item.ratio,
        color: DISTRIBUTION_COLORS[index % DISTRIBUTION_COLORS.length],
      })),
    [modelProportions],
  );
  const providerItems = useMemo<DistributionItem[]>(
    () =>
      providerProportions.map((item, index) => {
        const metadata = getProviderMetadata(item.provider);
        return {
          configKey: `provider-${index}`,
          label: metadata?.label ?? item.provider,
          chip: metadata
            ? {
                label: PROVIDER_BILLING_LABELS[metadata.billingType],
                billingType: metadata.billingType,
              }
            : undefined,
          value: item.totalTokens,
          ratio: item.ratio,
          color: DISTRIBUTION_COLORS[index % DISTRIBUTION_COLORS.length],
        };
      }),
    [providerProportions],
  );
  const totalTokens = tokenProportions.reduce(
    (sum, item) => sum + item.value,
    0,
  );

  if (rows.length === 0 || totalTokens <= 0) {
    return (
      <Card>
        <CardContent>
          <Empty className="min-h-80 border border-dashed">
            <EmptyHeader>
              <EmptyMedia variant="icon">
                <ChartPieIcon />
              </EmptyMedia>
              <EmptyTitle>暂无用量数据</EmptyTitle>
              <EmptyDescription>
                当前范围内没有可展示的 Token 用量
              </EmptyDescription>
            </EmptyHeader>
          </Empty>
        </CardContent>
      </Card>
    );
  }

  return (
    <section
      aria-label="整体用量分布"
      className="grid gap-4 lg:grid-cols-3"
    >
      <DistributionPieCard
        title="Token 比例"
        ariaLabel="三种 Token 比例饼图"
        legendLabel="Token 类型占比明细"
        items={tokenItems}
        animate={!prefersReducedMotion}
      />
      <DistributionPieCard
        title="模型 Token 比例"
        ariaLabel="按模型划分的总 Token 比例饼图"
        legendLabel="模型 Token 占比明细"
        items={modelItems}
        animate={!prefersReducedMotion}
      />
      <DistributionPieCard
        title="Provider Token 比例"
        ariaLabel="按 Provider 划分的总 Token 比例饼图"
        legendLabel="Provider Token 占比明细"
        items={providerItems}
        animate={!prefersReducedMotion}
      />
    </section>
  );
}
