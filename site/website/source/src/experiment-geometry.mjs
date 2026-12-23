// Coordinate quantities are in centimetres. The planning mask is a display-only feasibility screen.
export const mapBounds = Object.freeze({ x_cm: [-27, 27], y_cm: [-27, 30] });
export const planning = Object.freeze({
  halfExtent: 23,
  baseX: -61.5,
  minimumRadius: 49.5,
  maximumRadius: Math.hypot(73.5, 20),
  targetClearance: 6.5,
});

export function planningPoint(x, y, target) {
  const radius = Math.hypot(x - planning.baseX, y);
  return Math.abs(x) <= planning.halfExtent && Math.abs(y) <= planning.halfExtent
    && radius >= planning.minimumRadius && radius <= planning.maximumRadius
    && Math.hypot(x - target[0], y - target[1]) >= planning.targetClearance;
}

export function placementCheck(bounds, coordinates, target, clearance) {
  if (coordinates.length !== 2 || coordinates.some(value => value === '' || !Number.isFinite(Number(value)))) {
    return { code: 'missing', message: 'Enter finite X and Y coordinates.' };
  }
  const [x, y] = coordinates.map(Number);
  const inside = (value, limit) => value >= limit[0] && value <= limit[1];
  const distance = Math.hypot(x - target[0], y - target[1]);
  if (!inside(x, bounds.x_cm) || !inside(y, bounds.y_cm)) {
    return { code: 'bounds', distance, message: 'Outside the current workspace. Use X ' +
      bounds.x_cm.join(' to ') + ' cm and Y ' + bounds.y_cm.join(' to ') + ' cm.' };
  }
  if (distance < clearance) {
    return { code: 'clearance', distance, message: 'Source–target centre distance is ' +
      distance.toFixed(2) + ' cm. Keep at least ' + clearance + ' cm.' };
  }
  return { code: 'valid', distance, message: '' };
}
