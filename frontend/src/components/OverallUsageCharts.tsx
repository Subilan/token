import { ChartPieIcon } from "lucide-react";
import { memo, useMemo, type ReactNode } from "react";

import { DistributionDonut } from "@/components/DistributionDonut";
import {
  Card,
  CardAction,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Empty,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "@/components/ui/empty";
import { Label } from "@/components/ui/label";
import { formatCompactTokens, formatPercent } from "@/lib/format";
import { usePrefersReducedMotion } from "@/lib/use-prefers-reduced-motion";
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
  ariaLabel: string;
  legendLabel: string;
  items: DistributionItem[];
  animate: boolean;
  headerAction?: ReactNode;
}

const DistributionPieCard = memo(function DistributionPieCard({
  title,
  ariaLabel,
  legendLabel,
  items,
  animate,
  headerAction,
}: DistributionPieCardProps) {
  return (
    <Card className="h-full overflow-hidden">
      <CardHeader className="gap-1">
        <CardTitle role="heading" aria-level={2}>
          {title}
        </CardTitle>
        {headerAction && <CardAction>{headerAction}</CardAction>}
      </CardHeader>
      <CardContent className="flex flex-1 flex-col gap-5">
        <div
          className="mx-auto aspect-square h-52 w-full max-w-[220px]"
          aria-label={ariaLabel}
        >
          <DistributionDonut
            items={items}
            animate={animate}
            ariaLabel={ariaLabel}
          />
        </div>
        <DistributionLegend items={items} label={legendLabel} />
      </CardContent>
    </Card>
  );
});

interface OverallUsageChartsProps {
  rows: UsageRow[];
  summary: UsageSummary;
  mergeDeepSeekModels: boolean;
  onMergeDeepSeekModelsChange: (checked: boolean) => void;
}

export const OverallUsageCharts = memo(function OverallUsageCharts({
  rows,
  summary,
  mergeDeepSeekModels,
  onMergeDeepSeekModelsChange,
}: OverallUsageChartsProps) {
  const prefersReducedMotion = usePrefersReducedMotion();
  const modelProportions = useMemo(
    () => buildModelTokenProportions(rows, { mergeDeepSeekModels }),
    [rows, mergeDeepSeekModels],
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
        ariaLabel="按模型划分的总 Token 比例环形图"
        legendLabel="模型 Token 占比明细"
        items={modelItems}
        animate={!prefersReducedMotion}
        headerAction={
          <div className="flex items-center gap-2">
            <Checkbox
              id="merge-deepseek-models"
              checked={mergeDeepSeekModels}
              onCheckedChange={(checked) =>
                onMergeDeepSeekModelsChange(checked === true)
              }
            />
            <Label
              htmlFor="merge-deepseek-models"
              className="cursor-pointer text-sm font-normal text-muted-foreground"
            >
              合并DeepSeek系列模型
            </Label>
          </div>
        }
      />
      <DistributionPieCard
        title="Harness Token 分布"
        ariaLabel="按 Harness 划分的总 Token 比例环形图"
        legendLabel="Harness Token 占比明细"
        items={harnessItems}
        animate={!prefersReducedMotion}
      />
    </section>
  );
});
