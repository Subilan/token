import { ChartPieIcon } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Cell, Pie, PieChart } from "recharts";

import {
  Card,
  CardContent,
  CardDescription,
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
import { formatCompactTokens, formatPercent } from "@/lib/format";
import {
  buildHarnessTokenProportions,
  buildModelTokenProportions,
  getHarnessLabel,
  type UsageRow,
  type UsageSummary,
} from "@/lib/usage";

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

interface DistributionItem {
  configKey: string;
  label: string;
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
    <ul aria-label={label} className="grid min-w-0 gap-2.5">
      {items.map((item) => (
        <li
          key={item.configKey}
          className="grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-3"
        >
          <span
            aria-hidden="true"
            className="size-2.5 rounded-full"
            style={{ backgroundColor: item.color }}
          />
          <div className="min-w-0">
            <p
              className="truncate text-sm font-medium leading-5 text-foreground"
              title={item.label}
            >
              {item.label}
            </p>
            <p className="text-xs leading-4 text-muted-foreground tabular-nums">
              {formatCompactTokens(item.value)} Token
            </p>
          </div>
          <span className="text-sm font-semibold text-foreground tabular-nums">
            {formatPercent(item.ratio)}
          </span>
        </li>
      ))}
    </ul>
  );
}

interface DistributionPieCardProps {
  title: string;
  description: string;
  ariaLabel: string;
  legendLabel: string;
  items: DistributionItem[];
  animate: boolean;
}

function DistributionPieCard({
  title,
  description,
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
    <Card className="h-full overflow-hidden">
      <CardHeader className="gap-1">
        <CardTitle role="heading" aria-level={2}>
          {title}
        </CardTitle>
        <CardDescription className="tabular-nums">{description}</CardDescription>
      </CardHeader>
      <CardContent className="grid flex-1 gap-5 sm:grid-cols-[minmax(190px,220px)_minmax(0,1fr)] sm:items-center">
        <ChartContainer
          config={chartConfig}
          className="mx-auto aspect-square h-52 w-full max-w-[220px]"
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
              innerRadius="58%"
              outerRadius="90%"
              paddingAngle={1.5}
              cornerRadius={4}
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
  const modelProportions = useMemo(
    () => buildModelTokenProportions(rows),
    [rows],
  );
  const harnessProportions = useMemo(
    () => buildHarnessTokenProportions(rows),
    [rows],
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
  const harnessItems = useMemo<DistributionItem[]>(
    () =>
      harnessProportions.map((item, index) => ({
        configKey: `harness-${index}`,
        label: getHarnessLabel(item.harness),
        value: item.totalTokens,
        ratio: item.ratio,
        color: DISTRIBUTION_COLORS[index % DISTRIBUTION_COLORS.length],
      })),
    [harnessProportions],
  );
  const totalTokens =
    summary.totalCachedInput + summary.totalUncachedInput + summary.totalOutput;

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
      className="grid gap-4 lg:grid-cols-2"
    >
      <DistributionPieCard
        title="模型 Token 分布"
        description={`${formatCompactTokens(totalTokens)} Token · ${modelItems.length} 个模型`}
        ariaLabel="按模型划分的总 Token 比例环形图"
        legendLabel="模型 Token 占比明细"
        items={modelItems}
        animate={!prefersReducedMotion}
      />
      <DistributionPieCard
        title="Harness Token 分布"
        description={`${formatCompactTokens(totalTokens)} Token · ${harnessItems.length} 个 Harness`}
        ariaLabel="按 Harness 划分的总 Token 比例环形图"
        legendLabel="Harness Token 占比明细"
        items={harnessItems}
        animate={!prefersReducedMotion}
      />
    </section>
  );
}
