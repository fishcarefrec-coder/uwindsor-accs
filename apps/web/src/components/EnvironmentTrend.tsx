import React from 'react';

export interface EnvironmentDay {
  date: string;
  readings: number;
  temperature_min: number;
  temperature_max: number;
  temperature_average: number;
  humidity_min: number;
  humidity_max: number;
  humidity_average: number;
}

interface Props {
  series: EnvironmentDay[];
  field: 'temperature' | 'humidity';
  title: string;
  unit: string;
  color: string;
}

const W = 600;
const H = 170;
const PAD = { left: 48, right: 16, top: 16, bottom: 30 };

/** Daily average as a line, with the lowest and highest reading of each day shaded behind it. */
export const EnvironmentTrend: React.FC<Props> = ({ series, field, title, unit, color }) => {
  if (series.length === 0) {
    return (
      <div className="rounded-xl border border-slate-200 bg-slate-50 p-6 text-center text-xs italic text-slate-400">
        No {title.toLowerCase()} readings in this period.
      </div>
    );
  }

  const avg = (d: EnvironmentDay) => d[`${field}_average`];
  const lo = (d: EnvironmentDay) => d[`${field}_min`];
  const hi = (d: EnvironmentDay) => d[`${field}_max`];

  const low = Math.min(...series.map(lo));
  const high = Math.max(...series.map(hi));
  const pad = Math.max((high - low) * 0.15, 1);
  const yMin = Math.floor(low - pad);
  const yMax = Math.ceil(high + pad);
  const range = yMax - yMin || 1;

  const x = (i: number) => PAD.left + (series.length === 1 ? (W - PAD.left - PAD.right) / 2 : (i / (series.length - 1)) * (W - PAD.left - PAD.right));
  const y = (v: number) => H - PAD.bottom - ((v - yMin) / range) * (H - PAD.top - PAD.bottom);

  const line = series.map((d, i) => `${i === 0 ? 'M' : 'L'}${x(i).toFixed(1)},${y(avg(d)).toFixed(1)}`).join(' ');
  const band = series.length > 1
    ? `${series.map((d, i) => `${i === 0 ? 'M' : 'L'}${x(i).toFixed(1)},${y(hi(d)).toFixed(1)}`).join(' ')} ` +
      `${[...series].reverse().map((d, i) => `L${x(series.length - 1 - i).toFixed(1)},${y(lo(d)).toFixed(1)}`).join(' ')} Z`
    : '';
  const latest = series[series.length - 1];

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="mb-2 flex items-baseline justify-between">
        <h3 className="text-sm font-bold text-slate-800">{title}</h3>
        <span className="text-xs text-slate-500">
          Latest day: <strong className="text-slate-800">{avg(latest)} {unit}</strong>
        </span>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${title}, daily average ${yMin} to ${yMax} ${unit}`} className="w-full">
        {[yMin, (yMin + yMax) / 2, yMax].map((v) => (
          <g key={v}>
            <line x1={PAD.left} x2={W - PAD.right} y1={y(v)} y2={y(v)} stroke="#e2e8f0" strokeDasharray="3 3" />
            <text x={PAD.left - 6} y={y(v) + 3} textAnchor="end" fontSize="10" fill="#64748b">{Number.isInteger(v) ? v : v.toFixed(1)}</text>
          </g>
        ))}
        {band && <path d={band} fill={color} opacity="0.15" />}
        {series.length > 1 && <path d={line} fill="none" stroke={color} strokeWidth="2" />}
        {series.map((d, i) => (
          <circle key={d.date} cx={x(i)} cy={y(avg(d))} r="3" fill={color}>
            <title>{`${d.date}: average ${avg(d)} ${unit} (${lo(d)}–${hi(d)}), ${d.readings} reading${d.readings === 1 ? '' : 's'}`}</title>
          </circle>
        ))}
        <text x={PAD.left} y={H - 8} fontSize="10" fill="#64748b">{series[0].date}</text>
        {series.length > 1 && <text x={W - PAD.right} y={H - 8} textAnchor="end" fontSize="10" fill="#64748b">{latest.date}</text>}
      </svg>
      <p className="mt-1 text-[11px] text-slate-400">Line: daily average. Shaded: lowest to highest reading that day.</p>
    </div>
  );
};
