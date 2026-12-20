import {
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
} from "react";

import { createCubicBezierEasing } from "@/lib/animation";

export interface DistributionDonutItem {
  configKey: string;
  label: string;
  value: number;
  ratio: number;
  color: string;
}

interface DistributionDonutProps {
  items: readonly DistributionDonutItem[];
  animate: boolean;
  ariaLabel: string;
  width?: number;
  height?: number;
}

interface Point {
  x: number;
  y: number;
}

interface SectorGeometry {
  item: DistributionDonutItem;
  cx: number;
  cy: number;
  innerRadius: number;
  outerRadius: number;
  startAngle: number;
  endAngle: number;
  paddingAngle: number;
}

interface DonutGeometry {
  sectors: SectorGeometry[];
  cx: number;
  cy: number;
  innerRadius: number;
  outerRadius: number;
}

const DONUT_DURATION = 900;
const DONUT_START_ANGLE = 90;
const DONUT_END_ANGLE = -270;
const DONUT_INNER_RATIO = 0.58;
const DONUT_OUTER_RATIO = 0.9;
const DONUT_PADDING_ANGLE = 1.5;
const DONUT_CORNER_RADIUS = 4;
const RADIAN = Math.PI / 180;

// Recharts maps "ease-out" to these cubic-bezier coordinates.
const easeDonutAnimation = createCubicBezierEasing(0.42, 0, 0.58, 1);

function polarToCartesian(
  cx: number,
  cy: number,
  radius: number,
  angle: number,
): Point {
  return {
    x: cx + Math.cos(-RADIAN * angle) * radius,
    y: cy + Math.sin(-RADIAN * angle) * radius,
  };
}

function roundCoordinate(value: number): number {
  const rounded = Math.round(value * 10_000) / 10_000;
  return Object.is(rounded, -0) ? 0 : rounded;
}

function getSectorPath(
  cx: number,
  cy: number,
  innerRadius: number,
  outerRadius: number,
  startAngle: number,
  endAngle: number,
): string {
  const sign = Math.sign(endAngle - startAngle);
  const angle = sign * Math.min(Math.abs(endAngle - startAngle), 359.999);
  const finalEndAngle = startAngle + angle;
  const outerStart = polarToCartesian(cx, cy, outerRadius, startAngle);
  const outerEnd = polarToCartesian(cx, cy, outerRadius, finalEndAngle);
  const innerStart = polarToCartesian(cx, cy, innerRadius, startAngle);
  const innerEnd = polarToCartesian(cx, cy, innerRadius, finalEndAngle);

  return [
    `M ${roundCoordinate(outerStart.x)},${roundCoordinate(outerStart.y)}`,
    `A ${outerRadius},${outerRadius},0,${Math.abs(angle) > 180 ? 1 : 0},${startAngle > finalEndAngle ? 1 : 0},${roundCoordinate(outerEnd.x)},${roundCoordinate(outerEnd.y)}`,
    `L ${roundCoordinate(innerEnd.x)},${roundCoordinate(innerEnd.y)}`,
    `A ${innerRadius},${innerRadius},0,${Math.abs(angle) > 180 ? 1 : 0},${startAngle <= finalEndAngle ? 1 : 0},${roundCoordinate(innerStart.x)},${roundCoordinate(innerStart.y)} Z`,
  ].join(" ");
}

function getTangentCircle({
  cx,
  cy,
  radius,
  angle,
  sign,
  isExternal,
  cornerRadius,
}: {
  cx: number;
  cy: number;
  radius: number;
  angle: number;
  sign: number;
  isExternal: boolean;
  cornerRadius: number;
}) {
  const centerRadius = cornerRadius * (isExternal ? 1 : -1) + radius;
  const theta = Math.asin(cornerRadius / centerRadius) / RADIAN;
  const centerAngle = angle + sign * theta;
  return {
    circleTangency: polarToCartesian(cx, cy, radius, centerAngle),
    lineTangency: polarToCartesian(
      cx,
      cy,
      centerRadius * Math.cos(theta * RADIAN),
      angle,
    ),
    theta,
  };
}

function getSectorWithCorners(
  cx: number,
  cy: number,
  innerRadius: number,
  outerRadius: number,
  cornerRadius: number,
  startAngle: number,
  endAngle: number,
): string {
  const sign = Math.sign(endAngle - startAngle);
  const {
    circleTangency: outerStartCircle,
    lineTangency: outerStartLine,
    theta: outerStartTheta,
  } = getTangentCircle({
    cx,
    cy,
    radius: outerRadius,
    angle: startAngle,
    sign,
    isExternal: false,
    cornerRadius,
  });
  const {
    circleTangency: outerEndCircle,
    lineTangency: outerEndLine,
    theta: outerEndTheta,
  } = getTangentCircle({
    cx,
    cy,
    radius: outerRadius,
    angle: endAngle,
    sign: -sign,
    isExternal: false,
    cornerRadius,
  });
  const outerArcAngle =
    Math.abs(startAngle - endAngle) - outerStartTheta - outerEndTheta;

  if (outerArcAngle < 0) {
    return getSectorPath(
      cx,
      cy,
      innerRadius,
      outerRadius,
      startAngle,
      endAngle,
    );
  }

  const sweep = sign < 0 ? 1 : 0;
  const path = [
    `M ${roundCoordinate(outerStartLine.x)},${roundCoordinate(outerStartLine.y)}`,
    `A${cornerRadius},${cornerRadius},0,0,${sweep},${roundCoordinate(outerStartCircle.x)},${roundCoordinate(outerStartCircle.y)}`,
    `A${outerRadius},${outerRadius},0,${outerArcAngle > 180 ? 1 : 0},${sweep},${roundCoordinate(outerEndCircle.x)},${roundCoordinate(outerEndCircle.y)}`,
    `A${cornerRadius},${cornerRadius},0,0,${sweep},${roundCoordinate(outerEndLine.x)},${roundCoordinate(outerEndLine.y)}`,
  ];

  const {
    circleTangency: innerStartCircle,
    lineTangency: innerStartLine,
    theta: innerStartTheta,
  } = getTangentCircle({
    cx,
    cy,
    radius: innerRadius,
    angle: startAngle,
    sign,
    isExternal: true,
    cornerRadius,
  });
  const {
    circleTangency: innerEndCircle,
    lineTangency: innerEndLine,
    theta: innerEndTheta,
  } = getTangentCircle({
    cx,
    cy,
    radius: innerRadius,
    angle: endAngle,
    sign: -sign,
    isExternal: true,
    cornerRadius,
  });
  const innerArcAngle =
    Math.abs(startAngle - endAngle) - innerStartTheta - innerEndTheta;

  path.push(
    `L${roundCoordinate(innerEndLine.x)},${roundCoordinate(innerEndLine.y)}`,
    `A${cornerRadius},${cornerRadius},0,0,${sweep},${roundCoordinate(innerEndCircle.x)},${roundCoordinate(innerEndCircle.y)}`,
    `A${innerRadius},${innerRadius},0,${innerArcAngle > 180 ? 1 : 0},${sign > 0 ? 1 : 0},${roundCoordinate(innerStartCircle.x)},${roundCoordinate(innerStartCircle.y)}`,
    `A${cornerRadius},${cornerRadius},0,0,${sweep},${roundCoordinate(innerStartLine.x)},${roundCoordinate(innerStartLine.y)} Z`,
  );

  return path.join(" ");
}

function buildSectorPath(
  geometry: DonutGeometry,
  startAngle: number,
  endAngle: number,
): string {
  if (startAngle === endAngle) return "";

  const cornerRadius = Math.min(
    DONUT_CORNER_RADIUS,
    (geometry.outerRadius - geometry.innerRadius) / 2,
  );
  if (cornerRadius > 0 && Math.abs(startAngle - endAngle) < 360) {
    return getSectorWithCorners(
      geometry.cx,
      geometry.cy,
      geometry.innerRadius,
      geometry.outerRadius,
      cornerRadius,
      startAngle,
      endAngle,
    );
  }
  return getSectorPath(
    geometry.cx,
    geometry.cy,
    geometry.innerRadius,
    geometry.outerRadius,
    startAngle,
    endAngle,
  );
}

function buildDonutGeometry(
  items: readonly DistributionDonutItem[],
  width: number,
  height: number,
): DonutGeometry {
  const cx = width / 2;
  const cy = height / 2;
  const maxRadius = Math.min(
    Math.abs(width - 10),
    Math.abs(height - 10),
  ) / 2;
  const innerRadius = maxRadius * DONUT_INNER_RATIO;
  const outerRadius = maxRadius * DONUT_OUTER_RATIO;
  const sum = items.reduce(
    (total, item) => total + (Number.isFinite(item.value) ? item.value : 0),
    0,
  );
  if (sum <= 0) {
    return { sectors: [], cx, cy, innerRadius, outerRadius };
  }

  const deltaAngle = Math.sign(DONUT_END_ANGLE - DONUT_START_ANGLE) * 360;
  const notZeroCount = items.filter((item) => item.value !== 0).length;
  const totalPadding =
    (Math.abs(deltaAngle) >= 360 ? notZeroCount : notZeroCount - 1) *
    DONUT_PADDING_ANGLE;
  const realTotalAngle = Math.abs(deltaAngle) - totalPadding;
  const sectors: SectorGeometry[] = [];
  let previousEndAngle: number | null = null;

  items.forEach((item, index) => {
    const value = Number.isFinite(item.value) ? Math.max(0, item.value) : 0;
    const percent = value / sum;
    const startAngle =
      index > 0 && previousEndAngle !== null
        ? previousEndAngle +
          Math.sign(deltaAngle) *
            DONUT_PADDING_ANGLE *
            (value !== 0 ? 1 : 0)
        : DONUT_START_ANGLE;
    const endAngle =
      startAngle +
      Math.sign(deltaAngle) * percent * realTotalAngle;
    sectors.push({
      item,
      cx,
      cy,
      innerRadius,
      outerRadius,
      startAngle,
      endAngle,
      paddingAngle:
        index > 0 ? Math.sign(deltaAngle) * DONUT_PADDING_ANGLE : 0,
    });
    previousEndAngle = endAngle;
  });

  return { sectors, cx, cy, innerRadius, outerRadius };
}

function getCursorAngle(cx: number, cy: number, x: number, y: number): number {
  const xOffset = x - cx;
  const yOffset = cy - y;
  const angle = Math.atan2(yOffset, xOffset) / RADIAN;
  const normalized = angle < 0 ? angle + 360 : angle;
  return normalized === 360 ? 0 : normalized;
}

function isAngleInsideSector(
  angle: number,
  startAngle: number,
  endAngle: number,
): boolean {
  const minimumTurns = Math.min(
    Math.floor(startAngle / 360),
    Math.floor(endAngle / 360),
  );
  const start = startAngle - minimumTurns * 360;
  const end = endAngle - minimumTurns * 360;
  let candidate = angle;

  if (start <= end) {
    while (candidate > end) candidate -= 360;
    while (candidate < start) candidate += 360;
    return candidate >= start && candidate <= end;
  }

  while (candidate > start) candidate -= 360;
  while (candidate < end) candidate += 360;
  return candidate >= end && candidate <= start;
}

export function DistributionDonut({
  items,
  animate,
  ariaLabel,
  width: initialWidth = 220,
  height: initialHeight = 208,
}: DistributionDonutProps) {
  const svgRef = useRef<SVGSVGElement>(null);
  const pathRefs = useRef(new Map<string, SVGPathElement>());
  const animatedSignatureRef = useRef<string | null>(null);
  const [size, setSize] = useState({
    width: initialWidth,
    height: initialHeight,
  });
  const [hover, setHover] = useState<{
    index: number;
    x: number;
    y: number;
  } | null>(null);
  const { width, height } = size;
  const geometry = useMemo(
    () => buildDonutGeometry(items, width, height),
    [height, items, width],
  );
  const signature = useMemo(
    () =>
      items
        .map((item) => `${item.configKey}:${item.value}`)
        .join("|"),
    [items],
  );

  useLayoutEffect(() => {
    const element = svgRef.current;
    if (!element) return;

    const updateSize = () => {
      const bounds = element.getBoundingClientRect();
      const nextWidth = Math.round(bounds.width);
      const nextHeight = Math.round(bounds.height);
      setSize((current) =>
        current.width === nextWidth && current.height === nextHeight
          ? current
          : { width: nextWidth, height: nextHeight },
      );
    };

    updateSize();
    const observer = new ResizeObserver(updateSize);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  useLayoutEffect(() => {
    if (geometry.sectors.length === 0) return;

    const paint = (progress: number) => {
      let cursor = geometry.sectors[0].startAngle;
      geometry.sectors.forEach((sector, index) => {
        const padding = index > 0 ? sector.paddingAngle : 0;
        const delta =
          (sector.endAngle - sector.startAngle) * progress;
        const startAngle = cursor + padding;
        const endAngle = cursor + delta + padding;
        cursor = endAngle;
        pathRefs.current
          .get(sector.item.configKey)
          ?.setAttribute(
            "d",
            buildSectorPath(geometry, startAngle, endAngle),
          );
      });
    };

    if (!animate || animatedSignatureRef.current === signature) {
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
      const progress = Math.min(1, (now - startTime) / DONUT_DURATION);
      paint(easeDonutAnimation(progress));
      if (progress < 1) {
        frameId = requestAnimationFrame(tick);
      } else {
        paint(1);
        animatedSignatureRef.current = signature;
      }
    };

    frameId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frameId);
  }, [animate, geometry, signature]);

  const handlePointerMove = (
    event: ReactPointerEvent<SVGSVGElement>,
  ) => {
    const bounds = event.currentTarget.getBoundingClientRect();
    if (bounds.width <= 0 || bounds.height <= 0) return;
    const x = ((event.clientX - bounds.left) / bounds.width) * width;
    const y = ((event.clientY - bounds.top) / bounds.height) * height;
    const distance = Math.hypot(x - geometry.cx, y - geometry.cy);

    if (
      distance < geometry.innerRadius ||
      distance > geometry.outerRadius
    ) {
      setHover(null);
      return;
    }

    const angle = getCursorAngle(geometry.cx, geometry.cy, x, y);
    const index = geometry.sectors.findIndex((sector) =>
      isAngleInsideSector(angle, sector.startAngle, sector.endAngle),
    );
    setHover(index >= 0 ? { index, x, y } : null);
  };

  const hoveredSector =
    hover !== null ? geometry.sectors[hover.index] : undefined;
  const tooltipLeft = hover
    ? Math.max(4, Math.min(hover.x + 12, width - 172))
    : 0;
  const tooltipTop = hover
    ? Math.max(4, Math.min(hover.y - 12, height - 64))
    : 0;

  return (
    <svg
      ref={svgRef}
      role="img"
      aria-label={ariaLabel}
      viewBox={`0 0 ${width} ${height}`}
      width={width}
      height={height}
      className="recharts-surface h-full w-full overflow-visible"
      onPointerMove={handlePointerMove}
      onPointerLeave={() => setHover(null)}
    >
      <rect width={width} height={height} fill="transparent" />
      {geometry.sectors.map((sector) => (
        <path
          key={sector.item.configKey}
          ref={(node) => {
            if (node) {
              pathRefs.current.set(sector.item.configKey, node);
            } else {
              pathRefs.current.delete(sector.item.configKey);
            }
          }}
          className="recharts-sector"
          fill={sector.item.color}
          stroke="var(--background)"
          strokeWidth={2}
          pointerEvents="none"
        />
      ))}
      {hover && hoveredSector && (
        <foreignObject
          x={tooltipLeft}
          y={tooltipTop}
          width={172}
          height={64}
          style={{ overflow: "visible", pointerEvents: "none" }}
        >
          <div className="pointer-events-none grid min-w-32 items-start gap-1.5 rounded-lg border border-border/50 bg-background px-2.5 py-1.5 text-xs shadow-xl">
            <div className="flex w-full items-center gap-2">
              <span
                aria-hidden="true"
                className="size-2.5 shrink-0 rounded-[2px]"
                style={{ backgroundColor: hoveredSector.item.color }}
              />
              <div className="flex flex-1 items-center justify-between gap-4 leading-none">
                <span className="text-muted-foreground">
                  {hoveredSector.item.label}
                </span>
                <span className="font-sans font-medium text-foreground tabular-nums">
                  {hoveredSector.item.value.toLocaleString()}
                </span>
              </div>
            </div>
          </div>
        </foreignObject>
      )}
    </svg>
  );
}
