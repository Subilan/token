import { ChartNoAxesCombinedIcon } from "lucide-react";
import { useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  XAxis,
  YAxis,
} from "recharts";

import { Badge } from "@/components/ui/badge";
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
import {
  ToggleGroup,
  ToggleGroupItem,
} from "@/components/ui/toggle-group";
import {
  formatCompactCount,
  formatCompactCurrency,
  formatRangeLabel,
  formatShortDate,
} from "@/lib/format";
import {
  ALL_TOKEN_METRICS,
  TOKEN_METRIC_LABELS,
  type ChartDimension,
  type ChartType,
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

const BAR_Z_INDEX: Readonly<Record<TokenMetric | "cost", number>> =
  Object.freeze({
    cachedInput: 301,
    uncachedInput: 302,
    output: 303,
    cost: 301,
  });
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
  chartType: ChartType;
  dimension: ChartDimension;
  selectedMetrics: TokenMetric[];
  range: DateRange;
  summary: UsageSummary;
  invalidRange: boolean;
  onChartTypeChange: (value: ChartType) => void;
  onDimensionChange: (value: ChartDimension) => void;
  onSelectedMetricsChange: (value: TokenMetric[]) => void;
}

interface UsageChartProps {
  data: DailyUsage[];
  chartType: ChartType;
  dimension: ChartDimension;
  selectedMetrics: TokenMetric[];
  label: string;
}

function UsageChart({
  data,
  chartType,
  dimension,
  selectedMetrics,
  label,
}: UsageChartProps) {
  const seriesKeys =
    dimension === "cost" ? (["cost"] as const) : selectedMetrics;
  const showDots = data.length <= 14;
  const [containerRef, containerWidth] = useElementWidth<HTMLDivElement>();
  const barSize = getLayeredBarSize(containerWidth, data.length);
  const formatValue = (value: number) =>
    dimension === "cost"
      ? formatCompactCurrency(value)
      : formatCompactCount(value);

  return (
    <div ref={containerRef} className="h-80 w-full">
      <ChartContainer
        config={CHART_CONFIG}
        className="aspect-auto h-full w-full"
        aria-label={label}
      >
        {chartType === "line" ? (
          <LineChart accessibilityLayer data={data} margin={{ left: 4, right: 12 }}>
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
              content={<ChartTooltipContent indicator="line" />}
            />
            <ChartLegend content={<ChartLegendContent />} itemSorter={null} />
            {seriesKeys.map((key) => (
              <Line
                key={key}
                dataKey={key}
                name={key}
                stroke={`var(--color-${key})`}
                strokeWidth={2}
                dot={showDots ? { r: 2 } : false}
                activeDot={{ r: 4 }}
                isAnimationActive={false}
              />
            ))}
          </LineChart>
        ) : (
          <BarChart
            accessibilityLayer
            data={data}
            margin={{ left: 4, right: 12 }}
            barGap={-barSize}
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
              content={<ChartTooltipContent indicator="dot" />}
            />
            <ChartLegend content={<ChartLegendContent />} itemSorter={null} />
            {seriesKeys.map((key) => (
              <Bar
                key={key}
                dataKey={key}
                name={key}
                fill={`var(--color-${key})`}
                radius={[3, 3, 0, 0]}
                barSize={barSize}
                zIndex={BAR_Z_INDEX[key]}
              />
            ))}
          </BarChart>
        )}
      </ChartContainer>
    </div>
  );
}

export function UsageChartPanel({
  points,
  chartType,
  dimension,
  selectedMetrics,
  range,
  summary,
  invalidRange,
  onChartTypeChange,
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
  const dateRange =
    range.start === range.end ? range.start : `${range.start}—${range.end}`;
  const cardTitle = `${dateRange}的${
    dimension === "cost" ? "参考开销" : "token使用情况"
  }`;
  const chartLabel = `${formatRangeLabel(range)} ${
    dimension === "cost" ? "参考花费" : "Token 用量"
  }${chartType === "line" ? "折线图" : "条形图"}`;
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
      <CardHeader>
        <CardTitle>{cardTitle}</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-2">
          <ToggleGroup
            type="single"
            variant="outline"
            size="sm"
            spacing={1}
            value={dimension}
            onValueChange={(value) => {
              if (value === "token" || value === "cost") {
                onDimensionChange(value);
              }
            }}
            aria-label="统计维度"
          >
            <ToggleGroupItem value="token">Token</ToggleGroupItem>
            <ToggleGroupItem value="cost">开销</ToggleGroupItem>
          </ToggleGroup>

          <ToggleGroup
            type="single"
            variant="outline"
            size="sm"
            spacing={1}
            value={chartType}
            onValueChange={(value) => {
              if (value === "line" || value === "bar") {
                onChartTypeChange(value);
              }
            }}
            aria-label="图表类型"
          >
            <ToggleGroupItem value="line">折线</ToggleGroupItem>
            <ToggleGroupItem value="bar">条形</ToggleGroupItem>
          </ToggleGroup>
        </div>

        {(dimension === "token" || summary.unpricedRowCount > 0) && (
          <div className="flex flex-wrap items-center gap-2">
            {dimension === "token" && (
              <ToggleGroup
                type="multiple"
                variant="outline"
                size="sm"
                spacing={1}
                value={selectedMetrics}
                onValueChange={(values) => {
                  const ordered = ALL_TOKEN_METRICS.filter((metric) =>
                    values.includes(metric),
                  );
                  onSelectedMetricsChange(ordered);
                }}
                aria-label="Token 指标"
              >
                {ALL_TOKEN_METRICS.map((metric) => (
                  <ToggleGroupItem key={metric} value={metric}>
                    <span
                      className="size-2 rounded-full"
                      style={{
                        backgroundColor: CHART_CONFIG[metric].color,
                      }}
                    />
                    {TOKEN_METRIC_LABELS[metric]}
                  </ToggleGroupItem>
                ))}
              </ToggleGroup>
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
            chartType={chartType}
            dimension={dimension}
            selectedMetrics={selectedMetrics}
            label={chartLabel}
          />
        )}
      </CardContent>
    </Card>
  );
}
