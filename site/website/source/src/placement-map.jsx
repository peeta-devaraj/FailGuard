import { mapBounds } from './experiment-geometry.mjs';

const zoom = 8;
const left = 70;
const top = 36;
const x = value => left + (value - mapBounds.x_cm[0]) * zoom;
const y = value => top + (mapBounds.y_cm[1] - value) * zoom;
const xEdges = mapBounds.x_cm.map(x);
const yEdges = mapBounds.y_cm.map(y).reverse();
const ticks = [-20, -10, 0, 10, 20];
const square = 4 * zoom;

export const outsideMap = point => [mapBounds.x_cm, mapBounds.y_cm].some(([low, high], axis) => point[axis] < low || point[axis] > high);

// Top-down projection of one recorded frame.
export default function PlacementMap({ sample }) {
  const [source, target, tcp] = [sample.source, sample.target, sample.tcp].map(point => point.map(value => value * 100));
  return <svg className="placement-map" viewBox="0 0 570 535" role="img"
    aria-label="Recorded top-down projection of both cubes and the gripper position">
    <rect className="map-limit" x={xEdges[0]} y={yEdges[0]} width={xEdges[1] - xEdges[0]} height={yEdges[1] - yEdges[0]} />
    {ticks.map(value => <g key={value} className="map-grid">
      <line x1={x(value)} x2={x(value)} y1={yEdges[0]} y2={yEdges[1]} />
      <line y1={y(value)} y2={y(value)} x1={xEdges[0]} x2={xEdges[1]} />
      <text x={x(value)} y="515" textAnchor="middle">{value}</text>
      <text x="56" y={y(value) + 4} textAnchor="end">{value}</text>
    </g>)}
    <text x="522" y="515">X cm</text>
    <text x="45" y="24">Y cm</text>
    <rect className="map-target" x={x(target[0]) - square / 2} y={y(target[1]) - square / 2} width={square} height={square} />
    <rect className="map-source" x={x(source[0]) - square / 2} y={y(source[1]) - square / 2} width={square} height={square} />
    <g className="map-tcp" transform={`translate(${x(tcp[0])},${y(tcp[1])})`}><path d="M-8 0h16M0-8v16" /><circle r="14" /></g>
  </svg>;
}
