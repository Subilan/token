import { ChartNoAxesCombinedIcon } from "lucide-react";
import {
  memo,
  useCallback,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
} from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import {
  Empty,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "@/components/ui/empty";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { createCubicBezierEasing } from "@/lib/animation";
import {
  formatCompactCount,
  formatCompactCurrency,
  formatInteger,
  formatRangeLabel,
  formatShortDate,
} from "@/lib/format";
import { cn } from "@/lib/utils";
import { usePrefersReducedMotion } from "@/lib/use-prefers-reduced-motion";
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
} as const;

const TOKEN_STACK_ORDER: readonly TokenMetric[] = Object.freeze([
  "output",
  "uncachedInput",
  "cachedInput",
]);
const DEFAULT_MAX_BAR_SIZE = 18;
const SPARSE_MAX_BAR_SIZE = 36;
const SPARSE_CHART_THRESHOLD = 7;
const CHART_HORIZONTAL_INSET = 4 + 12 + 56;
const BAR_ANIMATION_DURATION = 400;
const BAR_CORNER_RADIUS = 3;
const BAR_CHART_HEIGHT = 320;
const PLOT_LEFT = 60;
const PLOT_TOP = 0;
const PLOT_BOTTOM = 262;
const X_AXIS_TICK_GAP = 32;

type SeriesKey = TokenMetric | "cost";

interface BarRectGeometry {
  x: number;
  top: number;
  width: number;
  height: number;
}

interface BarSeriesGeometry {
  key: SeriesKey;
  rects: BarRectGeometry[];
}

interface BarGeometry {
  baseline: number;
  series: BarSeriesGeometry[];
}

type ChartScale = (
  value: unknown,
  options?: { position?: "start" | "middle" | "end" },
) => number | undefined;

function scaleToNumber(
  scale: ChartScale,
  value: unknown,
  options?: { position?: "start" | "middle" | "end" },
): number | null {
  const coordinate = scale(value, options);
  return typeof coordinate === "number" && Number.isFinite(coordinate)
    ? coordinate
    : null;
}

function buildBarGeometry(
  data: readonly DailyUsage[],
  seriesKeys: readonly SeriesKey[],
  stacked: boolean,
  barSize: number,
  xScale: ChartScale,
  yScale: ChartScale,
): BarGeometry {
  const baseline = scaleToNumber(yScale, 0) ?? 0;
  const series = seriesKeys.map<BarSeriesGeometry>((key) => ({
    key,
    rects: [],
  }));

  data.forEach((point) => {
    const bandStart = scaleToNumber(xScale, point.date, {
      position: "start",
    });
    const bandEnd = scaleToNumber(xScale, point.date, { position: "end" });
    if (bandStart === null || bandEnd === null) return;

    const x = bandStart + Math.floor((bandEnd - bandStart - barSize) / 2);
    let cumulative = 0;

    seriesKeys.forEach((key, index) => {
      const value = Number.isFinite(point[key]) ? Math.max(0, point[key]) : 0;
      const startValue = stacked ? cumulative : 0;
      const endValue = stacked ? cumulative + value : value;
      if (stacked) {
        cumulative = endValue;
      }
      if (value <= 0) return;

      const startY = scaleToNumber(yScale, startValue) ?? baseline;
      const endY = scaleToNumber(yScale, endValue) ?? baseline;
      const top = Math.min(startY, endY);
      const height = Math.abs(startY - endY);
      if (height > 0) {
        series[index].rects.push({ x, top, width: barSize, height });
      }
    });
  });

  return { baseline, series };
}

function roundCoordinate(value: number): number {
  const rounded = Math.round(value * 10_000) / 10_000;
  return Object.is(rounded, -0) ? 0 : rounded;
}

function buildRoundedTopRectPath(
  x: number,
  y: number,
  width: number,
  height: number,
  rounded: boolean,
): string {
  const left = roundCoordinate(x);
  const top = roundCoordinate(y);
  const right = roundCoordinate(x + width);
  const bottom = roundCoordinate(y + height);
  const radius = rounded
    ? roundCoordinate(
        Math.min(BAR_CORNER_RADIUS, Math.abs(width) / 2, Math.abs(height) / 2),
      )
    : 0;

  if (radius <= 0) {
    return `M${left},${top}L${right},${top}L${right},${bottom}L${left},${bottom}Z`;
  }

  return [
    `M${left},${roundCoordinate(y + radius)}`,
    `A${radius},${radius},0,0,1,${roundCoordinate(x + radius)},${top}`,
    `L${roundCoordinate(x + width - radius)},${top}`,
    `A${radius},${radius},0,0,1,${right},${roundCoordinate(y + radius)}`,
    `L${right},${bottom}`,
    `L${left},${bottom}Z`,
  ].join("");
}

function buildBarPath(
  geometry: BarSeriesGeometry,
  baseline: number,
  progress: number,
  rounded: boolean,
): string {
  let path = "";
  geometry.rects.forEach((rect) => {
    const height = rect.height * progress;
    if (height <= 0) return;
    const y = baseline + (rect.top - baseline) * progress;
    path += buildRoundedTopRectPath(
      rect.x,
      y,
      rect.width,
      height,
      rounded,
    );
  });
  return path;
}

// Matches Recharts' default "ease" easing for the bar animation.
const easeBarAnimation = createCubicBezierEasing(0.25, 0.1, 0.25, 1);

function getNiceTickValues(
  maximum: number,
  tickCount = 5,
): number[] {
  if (!Number.isFinite(maximum) || maximum <= 0) {
    return [0, 1, 2, 3, 4];
  }

  const roughStep = maximum / Math.max(1, tickCount - 1);
  const digitCount = Math.floor(Math.log10(roughStep)) + 1;
  const base = 10 ** digitCount;
  const scale = digitCount !== 1 ? 0.05 : 0.1;
  const corrected = Math.ceil(roughStep / base / scale - 1e-12);
  const step = Number(
    Math.max(Number.EPSILON, corrected * scale * base).toPrecision(12),
  );
  let intervalCount = Math.ceil(maximum / step);
  if (intervalCount + 1 < tickCount) {
    intervalCount += tickCount - (intervalCount + 1);
  }

  return Array.from({ length: intervalCount + 1 }, (_, index) =>
    Number((index * step).toPrecision(12)),
  );
}

interface AnimatedBarPathsProps {
  geometry: BarGeometry | null;
  stacked: boolean;
  animate: boolean;
}

function AnimatedBarPaths({
  geometry,
  stacked,
  animate,
}: AnimatedBarPathsProps) {
  const pathRefs = useRef(new Map<SeriesKey, SVGPathElement>());

  useLayoutEffect(() => {
    if (!geometry) return;

    const paint = (progress: number) => {
      geometry.series.forEach((series, index) => {
        const path = pathRefs.current.get(series.key);
        if (!path) return;
        path.setAttribute(
          "d",
          buildBarPath(
            series,
            geometry.baseline,
            progress,
            !stacked || index === geometry.series.length - 1,
          ),
        );
      });
    };

    if (!animate) {
      paint(1);
      return;
    }

    paint(0);
    let frameId = 0;
    let startTime: number | null = null;

    const tick = (now: number) => {
      if (startTime === null) {
        startTime = now;
      }
      const progress = Math.min(
        1,
        (now - startTime) / BAR_ANIMATION_DURATION,
      );
      paint(easeBarAnimation(progress));
      if (progress < 1) {
        frameId = requestAnimationFrame(tick);
      } else {
        paint(1);
      }
    };

    frameId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frameId);
  }, [animate, geometry, stacked]);

  if (!geometry) return null;

  return (
    <g className="recharts-layer recharts-bar">
      {geometry.series.map((series) => (
        <path
          key={series.key}
          ref={(node) => {
            if (node) {
              pathRefs.current.set(series.key, node);
            } else {
              pathRefs.current.delete(series.key);
            }
          }}
          fill={CHART_CONFIG[series.key].color}
        />
      ))}
    </g>
  );
}

interface BarHoverOverlayProps {
  data: readonly DailyUsage[];
  seriesKeys: readonly SeriesKey[];
  dimension: ChartDimension;
  plotArea: {
    x: number;
    y: number;
    width: number;
    height: number;
  };
  bandWidth: number;
}

function UsageChartTooltip({
  point,
  seriesKeys,
  dimension,
}: {
  point: DailyUsage;
  seriesKeys: readonly SeriesKey[];
  dimension: ChartDimension;
}) {
  const totalTokens = point.cachedInput + point.uncachedInput + point.output;

  return (
    <div className="pointer-events-none grid min-w-32 items-start gap-1.5 rounded-lg border border-border/50 bg-background px-2.5 py-1.5 text-xs shadow-xl">
      <div className="font-medium">
        {dimension === "token" ? (
          <span className="flex w-full items-center justify-between gap-4">
            <span>{point.date}</span>
            <span className="shrink-0 font-sans font-medium text-foreground">
              {formatInteger(totalTokens)}
            </span>
          </span>
        ) : (
          point.date
        )}
      </div>
      <div className="grid gap-1.5">
        {seriesKeys.map((key) => (
          <div key={key} className="flex w-full items-center gap-2">
            <span
              aria-hidden="true"
              className="size-2.5 shrink-0 rounded-[2px]"
              style={{ backgroundColor: CHART_CONFIG[key].color }}
            />
            <div className="flex flex-1 items-center justify-between gap-4 leading-none">
              <span className="text-muted-foreground">
                {CHART_CONFIG[key].label}
              </span>
              <span className="font-sans font-medium text-foreground tabular-nums">
                {point[key].toLocaleString()}
              </span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function BarHoverOverlay({
  data,
  seriesKeys,
  dimension,
  plotArea,
  bandWidth,
}: BarHoverOverlayProps) {
  const [hover, setHover] = useState<{
    index: number;
    x: number;
    y: number;
  } | null>(null);

  const handlePointerMove = useCallback(
    (event: ReactPointerEvent<SVGGElement>) => {
      const svg = event.currentTarget.ownerSVGElement;
      if (!svg || data.length === 0 || bandWidth <= 0) return;

      const bounds = svg.getBoundingClientRect();
      if (bounds.width <= 0 || bounds.height <= 0) return;
      const scaleX = svg.viewBox.baseVal.width / bounds.width || 1;
      const scaleY = svg.viewBox.baseVal.height / bounds.height || 1;
      const x = (event.clientX - bounds.left) * scaleX;
      const y = (event.clientY - bounds.top) * scaleY;

      if (
        x < plotArea.x ||
        x > plotArea.x + plotArea.width ||
        y < plotArea.y ||
        y > plotArea.y + plotArea.height
      ) {
        setHover(null);
        return;
      }

      const index = Math.max(
        0,
        Math.min(
          data.length - 1,
          Math.floor((x - plotArea.x) / bandWidth),
        ),
      );
      setHover({ index, x, y });
    },
    [bandWidth, data.length, plotArea],
  );

  const hoveredPoint = hover ? data[hover.index] : undefined;
  const tooltipLeft = hover
    ? Math.max(
        plotArea.x + 4,
        Math.min(
          hover.x + 12,
          plotArea.x + plotArea.width - 248,
        ),
      )
    : 0;
  const tooltipTop = hover
    ? Math.max(
        plotArea.y + 4,
        Math.min(
          hover.y - 16,
          plotArea.y + plotArea.height - 112,
        ),
      )
    : 0;

  return (
    <g
      onPointerMove={handlePointerMove}
      onPointerLeave={() => setHover(null)}
    >
      <rect
        x={plotArea.x}
        y={plotArea.y}
        width={plotArea.width}
        height={plotArea.height}
        fill="transparent"
        pointerEvents="all"
      />
      {hover && hoveredPoint && (
        <rect
          className="recharts-rectangle recharts-tooltip-cursor"
          x={plotArea.x + hover.index * bandWidth}
          y={plotArea.y}
          width={bandWidth}
          height={plotArea.height}
          fill="var(--muted)"
          opacity={0.4}
          pointerEvents="none"
        />
      )}
      {hover && hoveredPoint && (
        <foreignObject
          x={tooltipLeft}
          y={tooltipTop}
          width={248}
          height={112}
          style={{ overflow: "visible", pointerEvents: "none" }}
        >
          <UsageChartTooltip
            point={hoveredPoint}
            seriesKeys={seriesKeys}
            dimension={dimension}
          />
        </foreignObject>
      )}
    </g>
  );
}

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
  const maxBarSize =
    pointCount <= SPARSE_CHART_THRESHOLD
      ? SPARSE_MAX_BAR_SIZE
      : DEFAULT_MAX_BAR_SIZE;
  if (pointCount === 0) return maxBarSize;
  const plotWidth = Math.max(0, containerWidth - CHART_HORIZONTAL_INSET);
  const bandWidth = plotWidth > 0 ? plotWidth / pointCount : maxBarSize;
  return Math.max(1, Math.min(maxBarSize, Math.floor(bandWidth * 0.75)));
}

function getXAxisTickIndices(
  data: readonly DailyUsage[],
  bandWidth: number,
): number[] {
  if (data.length === 0 || bandWidth <= 0) return [];

  const indices = [data.length - 1];
  let lastIndex = data.length - 1;

  for (let index = lastIndex - 1; index >= 0; index--) {
    const labelWidth = formatShortDate(data[index].date).length * 6;
    const spacing = (lastIndex - index) * bandWidth;
    if (spacing >= labelWidth + X_AXIS_TICK_GAP) {
      indices.push(index);
      lastIndex = index;
    }
  }

  return indices.reverse();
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

const UsageChart = memo(function UsageChart({
  data,
  dimension,
  selectedMetrics,
  label,
}: UsageChartProps) {
  const prefersReducedMotion = usePrefersReducedMotion();
  const tokenSeriesKeys = useMemo(
    () =>
      TOKEN_STACK_ORDER.filter((key) => selectedMetrics.includes(key)),
    [selectedMetrics],
  );
  const seriesKeys = useMemo<readonly SeriesKey[]>(
    () => (dimension === "cost" ? ["cost"] : tokenSeriesKeys),
    [dimension, tokenSeriesKeys],
  );
  const [containerRef, containerWidth] = useElementWidth<HTMLDivElement>();
  const barSize = getLayeredBarSize(containerWidth, data.length);
  const yTicks = useMemo(() => {
    let maximum = 0;
    data.forEach((point) => {
      const value =
        dimension === "cost"
          ? point.cost
          : TOKEN_STACK_ORDER.reduce(
              (total, key) =>
                selectedMetrics.includes(key) ? total + point[key] : total,
              0,
            );
      if (value > maximum) {
        maximum = value;
      }
    });
    return getNiceTickValues(maximum);
  }, [data, dimension, selectedMetrics]);
  const yMaximum = yTicks[yTicks.length - 1] ?? 1;
  const plotWidth = Math.max(
    0,
    containerWidth - CHART_HORIZONTAL_INSET,
  );
  const bandWidth = data.length > 0 ? plotWidth / data.length : 0;
  const xScale = useMemo<ChartScale>(() => {
    const indexByDate = new Map(
      data.map((point, index) => [point.date, index]),
    );
    return (value, options) => {
      const index =
        typeof value === "string" ? indexByDate.get(value) : undefined;
      if (index === undefined) return undefined;
      const start = PLOT_LEFT + index * bandWidth;
      if (options?.position === "end") return start + bandWidth;
      if (options?.position === "middle") return start + bandWidth / 2;
      return start;
    };
  }, [bandWidth, data]);
  const yScale = useMemo<ChartScale>(
    () => (value) => {
      const numeric = Number(value);
      if (!Number.isFinite(numeric)) return undefined;
      return (
        PLOT_BOTTOM -
        (numeric / yMaximum) * (PLOT_BOTTOM - PLOT_TOP)
      );
    },
    [yMaximum],
  );
  const geometry = useMemo(
    () =>
      containerWidth > 0
        ? buildBarGeometry(
            data,
            seriesKeys,
            dimension === "token",
            barSize,
            xScale,
            yScale,
          )
        : null,
    [
      barSize,
      containerWidth,
      data,
      dimension,
      seriesKeys,
      xScale,
      yScale,
    ],
  );
  const xTickIndices = useMemo(
    () => getXAxisTickIndices(data, bandWidth),
    [bandWidth, data],
  );
  const plotArea = useMemo(
    () => ({
      x: PLOT_LEFT,
      y: PLOT_TOP,
      width: plotWidth,
      height: PLOT_BOTTOM - PLOT_TOP,
    }),
    [plotWidth],
  );
  const formatValue = useCallback(
    (value: number) =>
      dimension === "cost"
        ? formatCompactCurrency(value)
        : formatCompactCount(value),
    [dimension],
  );

  return (
    <div ref={containerRef} className="relative h-80 w-full">
      {containerWidth > 0 && (
        <svg
          role="application"
          tabIndex={0}
          aria-label={label}
          width={containerWidth}
          height={BAR_CHART_HEIGHT}
          viewBox={`0 0 ${containerWidth} ${BAR_CHART_HEIGHT}`}
          className="recharts-surface block h-full w-full outline-hidden"
        >
          <title>{label}</title>
          <g className="recharts-layer recharts-cartesian-grid">
            {yTicks.map((tick) => {
              const y = yScale(tick) ?? PLOT_BOTTOM;
              return (
                <line
                  key={tick}
                  className="recharts-cartesian-grid_line"
                  x1={PLOT_LEFT}
                  x2={PLOT_LEFT + plotWidth}
                  y1={y}
                  y2={y}
                  stroke="color-mix(in oklab, var(--border) 50%, transparent)"
                  fill="none"
                />
              );
            })}
          </g>
          <g className="recharts-layer recharts-xAxis xAxis">
            {xTickIndices.map((index) => {
              const x = PLOT_LEFT + (index + 0.5) * bandWidth;
              return (
                <g
                  key={data[index].date}
                  className="recharts-layer recharts-cartesian-axis-tick"
                >
                  <text
                    x={x}
                    y={PLOT_BOTTOM + 14}
                    textAnchor="middle"
                    fill="#666"
                    className="recharts-text recharts-cartesian-axis-tick-value"
                  >
                    <tspan x={x} dy="0.71em">
                      {formatShortDate(data[index].date)}
                    </tspan>
                  </text>
                </g>
              );
            })}
          </g>
          <g className="recharts-layer recharts-yAxis yAxis">
            {yTicks.map((tick) => {
              const y = yScale(tick) ?? PLOT_BOTTOM;
              const x = PLOT_LEFT - 14;
              return (
                <g
                  key={tick}
                  className="recharts-layer recharts-cartesian-axis-tick"
                >
                  <text
                    x={x}
                    y={Math.max(y, 9)}
                    textAnchor="end"
                    fill="#666"
                    className="recharts-text recharts-cartesian-axis-tick-value"
                  >
                    <tspan x={x} dy="0.355em">
                      {formatValue(tick)}
                    </tspan>
                  </text>
                </g>
              );
            })}
          </g>
          <AnimatedBarPaths
            geometry={geometry}
            stacked={dimension === "token"}
            animate={!prefersReducedMotion}
          />
          <BarHoverOverlay
            data={data}
            seriesKeys={seriesKeys}
            dimension={dimension}
            plotArea={plotArea}
            bandWidth={bandWidth}
          />
        </svg>
      )}
      <div className="pointer-events-none absolute right-3 bottom-0 left-1 flex h-7 items-center justify-center gap-4 pt-3 text-xs">
        {seriesKeys.map((key) => (
          <div key={key} className="flex items-center gap-1.5">
            <div
              aria-hidden="true"
              className="h-2 w-2 shrink-0 rounded-[2px]"
              style={{ backgroundColor: CHART_CONFIG[key].color }}
            />
            {CHART_CONFIG[key].label}
          </div>
        ))}
      </div>
    </div>
  );
});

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
  const showMetricControls =
    dimension === "token" || summary.unpricedRowCount > 0;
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
      <CardHeader className="flex flex-wrap items-center justify-between gap-3">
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
        {showMetricControls && (
          <div className="ml-auto flex flex-wrap items-center justify-end gap-2">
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
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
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
