import React, { useCallback, useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Download, Printer, Thermometer } from 'lucide-react';
import { downloadEnvironmentCensusCsv, getEnvironmentCensus, getEnvironmentCensusSummary } from '../../lib/api';
import { saveFile } from '../../lib/download';
import { daysAgo, formatDay, localDate } from '../../lib/localDate';
import { EnvironmentTrend } from '../../components/EnvironmentTrend';
import { Paginator } from '../../components/ui/Paginator';
import { ProtectedView } from '../../components/security/ProtectedView';
import { EnvironmentCensusPrintPreview } from '../../components/EnvironmentCensusPrintPreview';

const MAX_RANGE_DAYS = 366;
const inputClass = 'rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#005596]';

const Stat: React.FC<{ label: string; value: React.ReactNode }> = ({ label, value }) => (
  <div className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-sm">
    <span className="block text-[10px] font-bold uppercase tracking-wider text-slate-400">{label}</span>
    <span className="mt-1 block text-lg font-extrabold text-slate-800">{value}</span>
  </div>
);

const range = (s: { min: number | null; max: number | null; average: number | null }, unit: string) =>
  s.average === null ? '—' : `${s.average} ${unit} (${s.min}–${s.max})`;

export const EnvironmentCensusReportPage: React.FC = () => {
  const [from, setFrom] = useState(daysAgo(29));
  const [to, setTo] = useState(localDate());
  const [page, setPage] = useState(1);
  const [limit, setLimit] = useState(50);
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState('');
  const [previewing, setPreviewing] = useState(false);
  const closePreview = useCallback(() => setPreviewing(false), []);

  const days = from && to ? Math.round((new Date(`${to}T00:00:00`).getTime() - new Date(`${from}T00:00:00`).getTime()) / 86400000) + 1 : 0;
  const rangeError = !from || !to ? 'Choose both dates.' : days < 1 ? 'The start date must be on or before the end date.'
    : days > MAX_RANGE_DAYS ? `Choose a range of at most ${MAX_RANGE_DAYS} days.` : '';

  useEffect(() => { setPage(1); }, [from, to]);

  const summary = useQuery({
    queryKey: ['environmentCensusReport', from, to],
    queryFn: async () => (await getEnvironmentCensusSummary({ date_from: from, date_to: to })).data,
    enabled: !rangeError,
  });
  const readings = useQuery({
    queryKey: ['environmentCensusReadings', from, to, page, limit],
    queryFn: async () => (await getEnvironmentCensus({ date_from: from, date_to: to, page, limit })).data,
    enabled: !rangeError,
  });

  const s = summary.data;
  const handleCsv = async () => {
    setDownloading(true);
    setError('');
    try {
      const res = await downloadEnvironmentCensusCsv({ date_from: from, date_to: to });
      await saveFile(new Blob([res.data], { type: 'text/csv' }), `environment_census_${from}_to_${to}.csv`);
    } catch {
      setError('The download failed. Please try again.');
    } finally {
      setDownloading(false);
    }
  };

  return (
    <ProtectedView allowPrint={true} className="mx-auto max-w-5xl space-y-6 pb-10">
      <div className="flex flex-col items-start justify-between gap-3 border-b border-slate-200 pb-4 sm:flex-row sm:items-center print:pb-2">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold text-[#005596]">
            <Thermometer className="h-6 w-6" /> Environment Census Report
          </h1>
          <p className="mt-1 text-xs text-slate-500">Room temperature and humidity, {from && to ? `${formatDay(from)} to ${formatDay(to)}` : ''}</p>
        </div>
        <div className="flex items-center gap-2 print:hidden">
          <button onClick={handleCsv} disabled={!!rangeError || downloading}
            className="flex items-center gap-2 rounded-lg bg-[#005596] px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-[#003A66] disabled:opacity-50">
            <Download className="h-4 w-4" /> {downloading ? 'Preparing…' : 'Download CSV'}
          </button>
          <button onClick={() => setPreviewing(true)} disabled={!!rangeError || !s}
            className="flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50">
            <Printer className="h-4 w-4" /> Print preview
          </button>
        </div>
      </div>

      <div className="flex flex-wrap items-end gap-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm print:hidden">
        <div>
          <label htmlFor="env-from" className="mb-1 block text-[10px] font-bold uppercase text-slate-400">From</label>
          <input id="env-from" type="date" value={from} max={to || undefined} onChange={(e) => setFrom(e.target.value)} className={inputClass} />
        </div>
        <div>
          <label htmlFor="env-to" className="mb-1 block text-[10px] font-bold uppercase text-slate-400">To</label>
          <input id="env-to" type="date" value={to} min={from || undefined} max={localDate()} onChange={(e) => setTo(e.target.value)} className={inputClass} />
        </div>
        <div className="flex gap-1">
          {[7, 30, 90].map((n) => (
            <button key={n} onClick={() => { setFrom(daysAgo(n - 1)); setTo(localDate()); }}
              className="rounded-md bg-slate-100 px-3 py-2 text-xs font-bold text-slate-600 hover:text-slate-900">Last {n} days</button>
          ))}
        </div>
        <Link to="/staff/environment-census" className="ml-auto text-sm font-semibold text-[#005596] hover:underline">Record a reading</Link>
      </div>

      {rangeError && <div role="alert" className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-700">{rangeError}</div>}
      {error && <div role="alert" className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>}
      {summary.isError && !rangeError && <div role="alert" className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-700">Could not load the report.</div>}

      {s && !rangeError && (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Stat label="Readings" value={s.total_readings} />
            <Stat label="Days with a reading" value={`${s.days_with_readings} of ${s.days_in_range}`} />
            <Stat label="Temperature avg (min–max)" value={range(s.temperature_c, '°C')} />
            <Stat label="Humidity avg (min–max)" value={range(s.humidity_pct, '%')} />
          </div>

          <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
            <EnvironmentTrend series={s.series} field="temperature" title="Room Temperature" unit="°C" color="#d97706" />
            <EnvironmentTrend series={s.series} field="humidity" title="Room Humidity" unit="%" color="#0284c7" />
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <h2 className="text-sm font-bold text-slate-800">Days without a reading ({s.missing_days_total})</h2>
            {s.missing_days_total === 0 ? (
              <p className="mt-1 text-xs text-slate-500">A reading was recorded on every day in this range.</p>
            ) : (
              <p className="mt-1 text-xs leading-relaxed text-slate-600">
                {s.missing_days.map(formatDay).join(' · ')}
                {s.missing_days_total > s.missing_days.length && ` · and ${s.missing_days_total - s.missing_days.length} more`}
              </p>
            )}
          </div>
        </>
      )}

      {!rangeError && (
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
          <div className="border-b border-slate-200 px-4 py-3 text-sm font-bold text-slate-800">All readings in this range</div>
          {readings.data && readings.data.items.length === 0 && <div className="px-4 py-6 text-sm text-slate-500">No readings in this range.</div>}
          {readings.data && readings.data.items.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="px-4 py-2">Date</th><th className="px-4 py-2">Room</th><th className="px-4 py-2">Temp (°C)</th>
                    <th className="px-4 py-2">Humidity (%)</th><th className="px-4 py-2">Initials</th>
                    <th className="px-4 py-2">Comments</th><th className="px-4 py-2">Entered by</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {readings.data.items.map((r: any) => (
                    <tr key={r.id}>
                      <td className="whitespace-nowrap px-4 py-2">{formatDay(r.date)}</td>
                      <td className="px-4 py-2">{r.room_number ?? ''}</td>
                      <td className="px-4 py-2 font-semibold">{r.temperature_c}</td>
                      <td className="px-4 py-2 font-semibold">{r.humidity_pct}</td>
                      <td className="px-4 py-2">{r.initials}</td>
                      <td className="px-4 py-2 text-slate-600">{r.comments || ''}</td>
                      <td className="px-4 py-2 text-slate-600">{r.recorded_by || ''}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {readings.data && (
            <div className="print:hidden">
              <Paginator page={page} totalPages={readings.data.total_pages} total={readings.data.total} limit={limit}
                onPageChange={setPage} onLimitChange={(n) => { setLimit(n); setPage(1); }} />
            </div>
          )}
        </div>
      )}
      {previewing && s && !rangeError && <EnvironmentCensusPrintPreview from={from} to={to} summary={s} onClose={closePreview} />}
    </ProtectedView>
  );
};
