import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Thermometer } from 'lucide-react';
import { getEnvironmentCensusSummary } from '../lib/api';
import { daysAgo, formatDay, localDate } from '../lib/localDate';
import { EnvironmentTrend } from './EnvironmentTrend';

const Tile: React.FC<{ label: string; value: React.ReactNode; hint?: string }> = ({ label, value, hint }) => (
  <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5">
    <span className="block text-[10px] font-bold uppercase tracking-wider text-slate-400">{label}</span>
    <span className="mt-1 block text-xl font-extrabold text-slate-800">{value}</span>
    {hint && <span className="mt-0.5 block text-[11px] text-slate-500">{hint}</span>}
  </div>
);

/** Room temperature and humidity from the Environment Census, for the dashboard. */
export const EnvironmentCensusPanel: React.FC = () => {
  const [days, setDays] = useState(30);
  const { data, isLoading, isError } = useQuery({
    queryKey: ['environmentCensusSummary', days],
    queryFn: async () => (await getEnvironmentCensusSummary({ date_from: daysAgo(days - 1), date_to: localDate() })).data,
  });

  const latest = data?.latest;
  return (
    <div className="space-y-5 rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="flex flex-col items-start justify-between gap-4 border-b border-slate-100 pb-4 sm:flex-row sm:items-center">
        <div>
          <h2 className="flex items-center gap-2 text-lg font-bold text-[#005596]">
            <Thermometer className="h-5 w-5 text-[#005596]" />
            Environment Census: Room Temperature &amp; Humidity
          </h2>
          <p className="mt-0.5 text-xs text-slate-500">Readings recorded by staff for the room the tanks are in.</p>
        </div>
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-1 rounded-lg bg-slate-100 p-1">
            {[7, 14, 30].map((d) => (
              <button key={d} onClick={() => setDays(d)}
                className={`rounded-md px-3 py-1 text-xs font-bold transition-colors ${days === d ? 'bg-[#005596] text-white shadow-sm' : 'text-slate-600 hover:text-slate-900'}`}>
                {d}D
              </button>
            ))}
          </div>
          <Link to="/admin/environment-census/report" className="text-xs font-bold text-[#005596] hover:underline">Full report</Link>
        </div>
      </div>

      {isLoading && <div className="p-6 text-center text-xs text-slate-400">Loading environment readings…</div>}
      {isError && <div className="p-6 text-center text-xs text-red-600">Could not load the environment readings.</div>}

      {data && (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Tile label="Latest temperature" value={latest ? `${latest.temperature_c} °C` : '—'}
              hint={latest ? `${formatDay(latest.date)} · ${latest.initials}` : 'No readings yet'} />
            <Tile label="Latest humidity" value={latest ? `${latest.humidity_pct} %` : '—'}
              hint={latest ? `${formatDay(latest.date)} · ${latest.initials}` : undefined} />
            <Tile label="Readings today" value={data.readings_today}
              hint={data.readings_today === 0 ? 'None recorded yet today' : undefined} />
            <Tile label={`Days with a reading (${days}D)`} value={`${data.days_with_readings} of ${data.days_in_range}`}
              hint={data.missing_days_total > 0 ? `${data.missing_days_total} without` : 'Every day covered'} />
          </div>
          <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
            <EnvironmentTrend series={data.series} field="temperature" title="Room Temperature" unit="°C" color="#d97706" />
            <EnvironmentTrend series={data.series} field="humidity" title="Room Humidity" unit="%" color="#0284c7" />
          </div>
        </>
      )}
    </div>
  );
};
