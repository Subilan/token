import { useEffect, useMemo, useState } from "react";
import { CircleAlertIcon } from "lucide-react";

import { AboutDialog } from "@/components/about-dialog";
import { MetricSection } from "@/components/MetricSection";
import { ModeToggle } from "@/components/mode-toggle";
import { OverallUsageCharts } from "@/components/OverallUsageCharts";
import { UsageChartPanel } from "@/components/UsageChart";
import {
  Alert,
  AlertAction,
  AlertDescription,
  AlertTitle,
} from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { loadUsageRows } from "@/lib/database";
import { formatRangeLabel } from "@/lib/format";
import {
  ALL_TOKEN_METRICS,
  addDays,
  buildDailyUsage,
  filterRowsByRange,
  getAvailableRange,
  isValidRange,
  summarizeRows,
  type ChartDimension,
  type DateRange,
  type TokenMetric,
  type UsageRow,
} from "@/lib/usage";

const EMPTY_RANGE: DateRange = { start: "", end: "" };
const RANGE_TABS = ["全部", "90天", "30天", "7天"] as const;

type RangeTab = (typeof RANGE_TABS)[number];
const DEFAULT_RANGE_TAB: RangeTab = "7天";

interface RangePreset {
  label: RangeTab;
  range: DateRange | null;
}

function buildRangePresets(availableRange: DateRange | null): RangePreset[] {
  if (!availableRange) {
    return [];
  }
  const latest = availableRange.end;
  const clampStart = (candidate: string) =>
    candidate < availableRange.start ? availableRange.start : candidate;
  return [
    {
      label: "全部",
      range: null,
    },
    {
      label: "90天",
      range: { start: clampStart(addDays(latest, -89)), end: latest },
    },
    {
      label: "30天",
      range: { start: clampStart(addDays(latest, -29)), end: latest },
    },
    {
      label: "7天",
      range: { start: clampStart(addDays(latest, -6)), end: latest },
    },
  ];
}

export default function App() {
  const [rows, setRows] = useState<UsageRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState(0);
  const [selectedRangeTab, setSelectedRangeTab] =
    useState<RangeTab>(DEFAULT_RANGE_TAB);
  const [dimension, setDimension] = useState<ChartDimension>("token");
  const [selectedMetrics, setSelectedMetrics] = useState<TokenMetric[]>([
    ...ALL_TOKEN_METRICS,
  ]);
  const [mergeDeepSeekModels, setMergeDeepSeekModels] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    loadUsageRows(controller.signal)
      .then((loadedRows) => {
        setRows(loadedRows);
      })
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        setError(
          reason instanceof Error
            ? reason.message
            : "读取用量数据失败",
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, [reloadToken]);

  const availableRange = useMemo(() => getAvailableRange(rows), [rows]);
  const rangePresets = useMemo(
    () => buildRangePresets(availableRange),
    [availableRange],
  );
  const selectedPreset =
    rangePresets.find((preset) => preset.label === selectedRangeTab) ?? null;
  const range = selectedPreset?.range ?? EMPTY_RANGE;
  const isAllRange = selectedPreset !== null && selectedPreset.range === null;
  const invalidRange =
    range.start !== "" && range.end !== "" && !isValidRange(range);
  const filteredRows = useMemo(
    () =>
      isAllRange
        ? rows
        : invalidRange
          ? []
          : filterRowsByRange(rows, range),
    [rows, range, invalidRange, isAllRange],
  );
  const summary = useMemo(() => summarizeRows(filteredRows), [filteredRows]);
  const dailyUsage = useMemo(
    () =>
      isAllRange || invalidRange
        ? []
        : buildDailyUsage(filteredRows, range),
    [filteredRows, range, invalidRange, isAllRange],
  );
  const hasTokenUsage =
    summary.totalCachedInput + summary.totalUncachedInput + summary.totalOutput >
    0;

  return (
    <div className="min-h-screen bg-background">
      <div className="mx-auto w-full max-w-[1280px] px-4 py-5 sm:px-6 sm:py-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <h1 className="min-h-7 text-2xl font-semibold tracking-tight text-foreground tabular-nums">
            {isAllRange ? "全部" : formatRangeLabel(range)}
          </h1>
          <div className="flex items-center gap-2">
            <AboutDialog />
            <ModeToggle />
            <Tabs
              value={availableRange ? selectedRangeTab : ""}
              onValueChange={(value) => {
                const preset = rangePresets.find(
                  (item) => item.label === value,
                );
                if (preset) {
                  setSelectedRangeTab(preset.label);
                }
              }}
              aria-label="时间范围"
            >
              <TabsList>
                {RANGE_TABS.map((label) => (
                  <TabsTrigger
                    key={label}
                    value={label}
                    disabled={loading || error !== null || !availableRange}
                  >
                    {label}
                  </TabsTrigger>
                ))}
              </TabsList>
            </Tabs>
          </div>
        </div>

        <main className="mt-6 flex flex-col gap-4">
          {error ? (
            <Alert variant="destructive">
              <CircleAlertIcon />
              <AlertTitle>读取失败</AlertTitle>
              <AlertDescription>{error}</AlertDescription>
              <AlertAction>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setReloadToken((value) => value + 1)}
                >
                  重试
                </Button>
              </AlertAction>
            </Alert>
          ) : (
            <>
              <MetricSection
                summary={summary}
                loading={loading}
                invalidRange={invalidRange}
              />
              {loading ? (
                <Card
                  aria-label={
                    isAllRange ? "正在加载整体用量分布" : "正在加载用量趋势"
                  }
                >
                  <CardHeader className="flex flex-wrap items-center justify-between gap-3">
                    <Skeleton className="h-8 w-28" />
                    <div className="ml-auto flex flex-wrap items-center justify-end gap-2">
                      <Skeleton className="h-8 w-28" />
                      <Skeleton className="h-8 w-36" />
                      <Skeleton className="h-8 w-20" />
                    </div>
                  </CardHeader>
                  <CardContent>
                    <Skeleton className="h-80 w-full" />
                  </CardContent>
                </Card>
              ) : isAllRange ? (
                <OverallUsageCharts
                  rows={filteredRows}
                  summary={summary}
                  mergeDeepSeekModels={mergeDeepSeekModels}
                  onMergeDeepSeekModelsChange={setMergeDeepSeekModels}
                />
              ) : (
                <>
                  <UsageChartPanel
                    points={dailyUsage}
                    dimension={dimension}
                    selectedMetrics={selectedMetrics}
                    range={range}
                    summary={summary}
                    invalidRange={invalidRange}
                    onDimensionChange={setDimension}
                    onSelectedMetricsChange={setSelectedMetrics}
                  />
                  {hasTokenUsage && (
                    <OverallUsageCharts
                      rows={filteredRows}
                      summary={summary}
                      mergeDeepSeekModels={mergeDeepSeekModels}
                      onMergeDeepSeekModelsChange={setMergeDeepSeekModels}
                    />
                  )}
                </>
              )}
            </>
          )}
        </main>
      </div>
    </div>
  );
}
