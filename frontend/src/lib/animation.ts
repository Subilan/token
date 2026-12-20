export function createCubicBezierEasing(
  x1: number,
  y1: number,
  x2: number,
  y2: number,
): (value: number) => number {
  const curveX = (t: number) =>
    3 * (1 - t) ** 2 * t * x1 + 3 * (1 - t) * t ** 2 * x2 + t ** 3;
  const curveY = (t: number) =>
    3 * (1 - t) ** 2 * t * y1 + 3 * (1 - t) * t ** 2 * y2 + t ** 3;
  const derivativeX = (t: number) =>
    3 * (1 - t) ** 2 * x1 +
    6 * (1 - t) * t * (x2 - x1) +
    3 * t ** 2 * (1 - x2);

  return (value) => {
    const target = Math.min(1, value);
    let t = target;
    for (let i = 0; i < 8; i++) {
      const currentX = curveX(t) - target;
      const derivative = derivativeX(t);
      if (Math.abs(currentX) < 1e-4 || derivative < 1e-4) {
        return curveY(t);
      }
      t = Math.max(0, Math.min(1, t - currentX / derivative));
    }
    return curveY(t);
  };
}
