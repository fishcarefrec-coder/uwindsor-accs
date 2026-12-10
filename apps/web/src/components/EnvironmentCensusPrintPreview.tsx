import React, { useEffect } from 'react';
import { createPortal } from 'react-dom';
import { useQuery } from '@tanstack/react-query';
import { Printer, X } from 'lucide-react';
import { getEnvironmentCensus } from '../lib/api';
import { formatDay } from '../lib/localDate';
import { useAuth } from '../context/AuthContext';
import { triggerAuthorizedPrint } from './security/ProtectedView';

interface Stats { min: number | null; max: number | null; average: number | null }

interface Props {
  from: string;
  to: string;
  summary: {
    total_readings: number;
    days_in_range: number;
    days_with_readings: number;
    temperature_c: Stats;
    humidity_pct: Stats;
    missing_days: string[];
    missing_days_total: number;
  };
  onClose: () => void;
}

const PAGE_SIZE = 100; // the largest page the API serves

/** Every reading in the range, oldest first, however many pages that takes. */
const fetchAll = async (from: string, to: string) => {
  const items: any[] = [];
  for (let page = 1; ; page += 1) {
    const { data } = await getEnvironmentCensus({ date_from: from, date_to: to, page, limit: PAGE_SIZE });
    items.push(...data.items);
    if (page >= data.total_pages || data.items.length === 0) break;
  }
  return items.reverse();
};

const range = (s: Stats, unit: string) => (s.average === null ? '—' : `${s.average} ${unit} (${s.min} to ${s.max})`);

const cell = 'border border-slate-400 px-2 py-1 align-top';

export const EnvironmentCensusPrintPreview: React.FC<Props> = ({ from, to, summary, onClose }) => {
  const { user } = useAuth();
  const readings = useQuery({
    queryKey: ['environmentCensusPrint', from, to],
    queryFn: () => fetchAll(from, to),
    gcTime: 0, // a printed record must never come from a stale cache
  });

  useEffect(() => {
    // While the preview is open, printing prints the sheet and not the page behind it.
    document.body.classList.add('print-sheet-open');
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => {
      document.body.classList.remove('print-sheet-open');
      document.body.style.overflow = previousOverflow;
      window.removeEventListener('keydown', onKey);
    };
  }, [onClose]);

  const items = readings.data;
  const rooms = items ? [...new Set(items.map((r) => r.room_number).filter(Boolean))].join(', ') : '';

  return createPortal(
    <div role="dialog" aria-modal="true" aria-label="Print preview"
      className="print-sheet fixed inset-0 z-[100] overflow-auto bg-slate-700/80 p-4 print:static print:overflow-visible print:bg-white print:p-0">
      <div className="mx-auto mb-3 flex max-w-[8.5in] items-center justify-between gap-2 print:hidden">
        <span className="text-sm font-semibold text-white">Print preview</span>
        <div className="flex gap-2">
          <button onClick={() => triggerAuthorizedPrint()} disabled={!items}
            className="flex items-center gap-2 rounded-lg bg-[#005596] px-4 py-2 text-sm font-semibold text-white shadow hover:bg-[#003A66] disabled:opacity-50">
            <Printer className="h-4 w-4" /> Print
          </button>
          <button onClick={onClose}
            className="flex items-center gap-2 rounded-lg bg-white px-4 py-2 text-sm font-semibold text-slate-700 shadow hover:bg-slate-100">
            <X className="h-4 w-4" /> Close
          </button>
        </div>
      </div>

      <div className="mx-auto min-h-[11in] max-w-[8.5in] bg-white p-10 text-[12px] text-black shadow-xl print:min-h-0 print:max-w-none print:p-0 print:shadow-none">
        <div className="border-b-2 border-black pb-2">
          <p className="text-[11px] font-semibold uppercase tracking-wide">University of Windsor · ACare Aquatic System</p>
          <h1 className="text-xl font-bold">Environment Census: Room Temperature and Humidity</h1>
          <p className="mt-1">
            {formatDay(from)} to {formatDay(to)}{rooms && ` · Room ${rooms}`}
          </p>
        </div>

        <table className="mt-3 w-full border-collapse">
          <tbody>
            <tr>
              <th className={`${cell} text-left`}>Readings</th>
              <td className={cell}>{summary.total_readings}</td>
              <th className={`${cell} text-left`}>Days with a reading</th>
              <td className={cell}>{summary.days_with_readings} of {summary.days_in_range}</td>
            </tr>
            <tr>
              <th className={`${cell} text-left`}>Temperature average (range)</th>
              <td className={cell}>{range(summary.temperature_c, '°C')}</td>
              <th className={`${cell} text-left`}>Humidity average (range)</th>
              <td className={cell}>{range(summary.humidity_pct, '%')}</td>
            </tr>
          </tbody>
        </table>

        {readings.isLoading && <p className="mt-4">Loading all readings…</p>}
        {readings.isError && <p role="alert" className="mt-4 font-semibold text-red-700">Could not load the readings. Close the preview and try again.</p>}
        {items && items.length === 0 && <p className="mt-4">No readings in this range.</p>}
        {items && items.length > 0 && (
          <table className="mt-4 w-full border-collapse">
            <thead>
              <tr className="bg-slate-100">
                {['Date', 'Room', 'Temp (°C)', 'Humidity (%)', 'Initials', 'Comments', 'Entered by'].map((h) => (
                  <th key={h} className={`${cell} text-left`}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {items.map((r) => (
                <tr key={r.id} className="break-inside-avoid">
                  <td className={`${cell} whitespace-nowrap`}>{formatDay(r.date)}</td>
                  <td className={cell}>{r.room_number ?? ''}</td>
                  <td className={cell}>{r.temperature_c}</td>
                  <td className={cell}>{r.humidity_pct}</td>
                  <td className={cell}>{r.initials}</td>
                  <td className={`${cell} break-words`}>{r.comments || ''}</td>
                  <td className={cell}>{r.recorded_by || ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}

        {summary.missing_days_total > 0 && (
          <p className="mt-4">
            <strong>Days without a reading ({summary.missing_days_total}):</strong>{' '}
            {summary.missing_days.map(formatDay).join('; ')}
            {summary.missing_days_total > summary.missing_days.length && `; and ${summary.missing_days_total - summary.missing_days.length} more`}
          </p>
        )}

        <div className="mt-10 flex break-inside-avoid justify-between gap-8">
          <p className="flex-1 border-t border-black pt-1">Reviewed by</p>
          <p className="w-48 border-t border-black pt-1">Date</p>
        </div>
        <p className="mt-4 text-[10px] text-slate-600">
          Prepared {new Date().toLocaleString()}{user && ` by ${user.first_name} ${user.last_name}`}
        </p>
      </div>
    </div>,
    document.body,
  );
};
