import {
  Card,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  formatCompactTokens,
  formatCurrency,
  formatPercent,
} from "@/lib/format";
import type { UsageSummary } from "@/lib/usage";

interface MetricSectionProps {
  summary: UsageSummary;
  loading?: boolean;
  invalidRange?: boolean;
}

interface MetricCardProps {
  label: string;
  value: string;
}

function MetricCard({ label, value }: MetricCardProps) {
  return (
    <Card>
      <CardHeader>
        <CardDescription>{label}</CardDescription>
        <CardTitle className="text-2xl leading-none font-semibold">
          {value}
        </CardTitle>
      </CardHeader>
    </Card>
  );
}

export function MetricSection({
  summary,
  loading = false,
  invalidRange = false,
}: MetricSectionProps) {
  const unavailable = loading || invalidRange;

  return (
    <section
      aria-label="用量概览指标"
      className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5"
    >
      <MetricCard
        label="命中缓存的输入"
        value={
          unavailable ? "—" : formatCompactTokens(summary.totalCachedInput)
        }
      />
      <MetricCard
        label="未命中缓存的输入"
        value={
          unavailable ? "—" : formatCompactTokens(summary.totalUncachedInput)
        }
      />
      <MetricCard
        label="缓存命中率"
        value={unavailable ? "—" : formatPercent(summary.cacheHitRate)}
      />
      <MetricCard
        label="总输出"
        value={
          unavailable ? "—" : formatCompactTokens(summary.totalOutput)
        }
      />
      <MetricCard
        label="参考花费"
        value={
          unavailable ? "—" : formatCurrency(summary.estimatedCost)
        }
      />
    </section>
  );
}
