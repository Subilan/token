import { ChartNoAxesCombinedIcon } from "lucide-react";
import { useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  XAxis,
  YAxis,
} from "recharts";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  ChartContainer,
  ChartLegend,
  ChartLegendContent,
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
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  formatCompactCount,
  formatCompactCurrency,
  formatInteger,
  formatRangeLabel,
  formatShortDate,
} from "@/lib/format";
import { cn } from "@/lib/utils";
import {
  ALL_TOKEN_METRICS,
  TOKEN_METRIC_LABELS,
  type ChartDimension,
  type DailyUsage,
  type DateRange,
  type TokenMetric,
  type UsageSummary,
} from "@/lib/usage";

const CHART_CONFIG = {
  cachedInput: {
    label: TOKEN_METRIC_LABELS.cachedInput,
    color: "var(--chart-cached-input)",
  },
  uncachedInput: {
    label: TOKEN_METRIC_LABELS.uncachedInput,
    color: "var(--chart-uncached-input)",
  },
  output: {
    label: TOKEN_METRIC_LABELS.output,
    color: "var(--chart-output)",
  },
  cost: {
    label: "参考花费（元）",
    color: "var(--chart-cost)",
  },
} satisfies ChartConfig;

const TOKEN_STACK_ORDER: readonly TokenMetric[] = Object.freeze([
  "output",
  "uncachedInput",
  "cachedInput",
]);
const MAX_BAR_SIZE = 18;
const CHART_HORIZONTAL_INSET = 4 + 12 + 56;

function useElementWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(0);

  useLayoutEffect(() => {
    const element = ref.current;
    if (!element) return;

    const updateWidth = () => setWidth(element.getBoundingClientRect().width);
    updateWidth();

    const observer = new ResizeObserver(updateWidth);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  return [ref, width] as const;
}

function getLayeredBarSize(containerWidth: number, pointCount: number): number {
  if (pointCount === 0) return MAX_BAR_SIZE;
  const plotWidth = Math.max(0, containerWidth - CHART_HORIZONTAL_INSET);
  const bandWidth = plotWidth > 0 ? plotWidth / pointCount : MAX_BAR_SIZE;
  return Math.max(1, Math.min(MAX_BAR_SIZE, Math.floor(bandWidth * 0.75)));
}

interface ChartPanelProps {
  points: DailyUsage[];
  dimension: ChartDimension;
  selectedMetrics: TokenMetric[];
  range: DateRange;
  summary: UsageSummary;
  invalidRange: boolean;
  onDimensionChange: (value: ChartDimension) => void;
  onSelectedMetricsChange: (value: TokenMetric[]) => void;
}

interface UsageChartProps {
  data: DailyUsage[];
  dimension: ChartDimension;
  selectedMetrics: TokenMetric[];
  label: string;
}

function UsageChart({
  data,
  dimension,
  selectedMetrics,
  label,
}: UsageChartProps) {
  const tokenSeriesKeys = TOKEN_STACK_ORDER.filter((key) =>
    selectedMetrics.includes(key),
  );
  const seriesKeys =
    dimension === "cost" ? (["cost"] as const) : tokenSeriesKeys;
  const topTokenSeriesKey = tokenSeriesKeys[tokenSeriesKeys.length - 1];
  const [containerRef, containerWidth] = useElementWidth<HTMLDivElement>();
  const barSize = getLayeredBarSize(containerWidth, data.length);
  const formatValue = (value: number) =>
    dimension === "cost"
      ? formatCompactCurrency(value)
      : formatCompactCount(value);
  // Recharts keeps bar portals and animations keyed by graphical item state.
  // Remount on series/range changes so scale and stacking order stay stable.
  const barChartKey = `${seriesKeys.join("|")}:${label}`;

  return (
    <div ref={containerRef} className="h-80 w-full">
      <ChartContainer
        config={CHART_CONFIG}
        className="aspect-auto h-full w-full"
        aria-label={label}
      >
        <BarChart
          key={barChartKey}
          accessibilityLayer
          data={data}
          margin={{ left: 4, right: 12 }}
        >
          <CartesianGrid vertical={false} />
          <XAxis
            dataKey="date"
            tickLine={false}
            axisLine={false}
            tickMargin={8}
            minTickGap={32}
            tickFormatter={(value: string) => formatShortDate(value)}
          />
          <YAxis
            width={56}
            tickLine={false}
            axisLine={false}
            tickMargin={8}
            tickFormatter={formatValue}
          />
          <ChartTooltip
            content={
              <ChartTooltipContent
                indicator="dot"
                labelFormatter={
                  dimension === "token"
                    ? (value, payload) => {
                        const point = payload?.[0]?.payload as
                          | DailyUsage
                          | undefined;
                        const totalTokens = point
                          ? point.cachedInput +
                            point.uncachedInput +
                            point.output
                          : null;
                        return (
                          <span className="flex w-full items-center justify-between gap-4">
                            <span>{String(value)}</span>
                            {totalTokens !== null && (
                              <span className="shrink-0 font-mono font-medium text-foreground">
                                {formatInteger(totalTokens)}
                              </span>
                            )}
                          </span>
                        );
                      }
                    : undefined
                }
              />
            }
          />
          <ChartLegend content={<ChartLegendContent />} itemSorter={null} />
          {seriesKeys.map((key) => {
            const stacked = dimension === "token";
            const isTopSegment = stacked && key === topTokenSeriesKey;
            return (
              <Bar
                key={key}
                dataKey={key}
                name={key}
                stackId={stacked ? "token" : undefined}
                fill={`var(--color-${key})`}
                radius={!stacked || isTopSegment ? [3, 3, 0, 0] : 0}
                barSize={barSize}
              />
            );
          })}
        </BarChart>
      </ChartContainer>
    </div>
  );
}

export function UsageChartPanel({
  points,
  dimension,
  selectedMetrics,
  range,
  summary,
  invalidRange,
  onDimensionChange,
  onSelectedMetricsChange,
}: ChartPanelProps) {
  const chartData = useMemo(
    () =>
      dimension === "cost"
        ? points.map((point) => ({
            ...point,
            cost: Number(point.cost.toFixed(4)),
          }))
        : points,
    [points, dimension],
  );

  const noMetrics = dimension === "token" && selectedMetrics.length === 0;
  const noRows = !invalidRange && summary.rowCount === 0;
  const showEmpty = invalidRange || noMetrics || noRows;
  const dateRange = formatRangeLabel(range);
  const cardTitle = `${dateRange}的${
    dimension === "cost" ? "参考开销" : "token使用情况"
  }`;
  const chartLabel = `${formatRangeLabel(range)} ${
    dimension === "cost" ? "参考花费" : "Token 用量"
  }条形图`;
  const emptyTitle = invalidRange
    ? "日期范围无效"
    : noMetrics
      ? "至少选择一个指标"
      : "暂无用量数据";
  const emptyDescription = invalidRange
    ? "请选择有效的开始日期和结束日期"
    : noMetrics
      ? "开启至少一个 Token 指标以查看趋势"
      : "所选日期范围内没有可展示的数据";

  return (
    <Card>
      <CardHeader className="flex flex-wrap items-center gap-3">
        <CardTitle className="min-w-0">{cardTitle}</CardTitle>
        <div className="ml-auto">
          <Tabs
            value={dimension}
            onValueChange={(value) => {
              if (value === "token" || value === "cost") {
                onDimensionChange(value);
              }
            }}
            aria-label="统计维度"
          >
            <TabsList>
              <TabsTrigger value="token">Token</TabsTrigger>
              <TabsTrigger value="cost">开销</TabsTrigger>
            </TabsList>
          </Tabs>
        </div>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {(dimension === "token" || summary.unpricedRowCount > 0) && (
          <div className="flex flex-wrap items-center gap-2">
            {dimension === "token" && (
              <div
                className="flex flex-wrap items-center gap-2"
                role="group"
                aria-label="Token 指标"
              >
                {ALL_TOKEN_METRICS.map((metric) => {
                  const selected = selectedMetrics.includes(metric);
                  return (
                    <Button
                      key={metric}
                      type="button"
                      variant="outline"
                      size="sm"
                      aria-pressed={selected}
                      className={cn(
                        selected &&
                          "border-primary/45 bg-primary/15 text-primary shadow-xs hover:bg-primary/20 hover:text-primary",
                      )}
                      onClick={() => {
                        const next = selected
                          ? selectedMetrics.filter((item) => item !== metric)
                          : [...selectedMetrics, metric];
                        onSelectedMetricsChange(
                          ALL_TOKEN_METRICS.filter((item) =>
                            next.includes(item),
                          ),
                        );
                      }}
                    >
                      <span
                        className={cn(
                          "size-2 rounded-full transition-opacity",
                          !selected && "opacity-65",
                        )}
                        style={{
                          backgroundColor: CHART_CONFIG[metric].color,
                        }}
                      />
                      {TOKEN_METRIC_LABELS[metric]}
                    </Button>
                  );
                })}
              </div>
            )}
            {summary.unpricedRowCount > 0 && (
              <Badge variant="outline">
                {summary.unpricedRowCount} 行未定价
              </Badge>
            )}
          </div>
        )}

        {showEmpty ? (
          <Empty className="min-h-80 border border-dashed">
            <EmptyHeader>
              <EmptyMedia variant="icon">
                <ChartNoAxesCombinedIcon />
              </EmptyMedia>
              <EmptyTitle>{emptyTitle}</EmptyTitle>
              <EmptyDescription>{emptyDescription}</EmptyDescription>
            </EmptyHeader>
          </Empty>
        ) : (
          <UsageChart
            data={chartData}
            dimension={dimension}
            selectedMetrics={selectedMetrics}
            label={chartLabel}
          />
        )}
      </CardContent>
    </Card>
  );
}
