import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Thermometer } from 'lucide-react';
import { getEnvironmentCensus, getRooms, postEnvironmentCensus } from '../lib/api';
import { useAuth } from '../context/AuthContext';
import { Paginator } from '../components/ui/Paginator';
import { useRefreshOnFocus } from '../hooks/useRefreshOnFocus';
import { newRequestId, serverAnswered, submitErrorMessage } from '../lib/submission';
import { daysAgo, formatDay, localDate } from '../lib/localDate';
import { isManagerPlus } from '../lib/roles';
import { Link } from 'react-router-dom';

interface Room { id?: string; _id?: string; room_number: string; active?: boolean; deleted?: boolean }
interface Reading {
  id: string;
  room_number?: string | null;
  date: string;
  created_at: string;
  temperature_c: number;
  humidity_pct: number;
  initials: string;
  comments?: string | null;
  recorded_by?: string | null;
}

const MAX_BACKFILL_DAYS = 31;
const inputClass =
  'w-full rounded-lg border border-border px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brandBlue focus:border-brandBlue';
const labelClass = 'block text-xs font-semibold text-textSecondary uppercase tracking-wide mb-1';

const roomId = (r: Room) => r.id || r._id || '';
const formatTime = (iso: string) =>
  new Date(iso).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });

export const EnvironmentCensusPage: React.FC = () => {
  const { user } = useAuth();
  const defaultInitials = `${(user?.first_name || '').charAt(0)}${(user?.last_name || '').charAt(0)}`.toUpperCase();

  const [rooms, setRooms] = useState<Room[]>([]);
  const [selectedRoom, setSelectedRoom] = useState('');
  const [date, setDate] = useState(localDate());
  const [temperature, setTemperature] = useState('');
  const [humidity, setHumidity] = useState('');
  const [initials, setInitials] = useState(defaultInitials);
  const [comments, setComments] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  const [readings, setReadings] = useState<Reading[]>([]);
  const [page, setPage] = useState(1);
  const [limit, setLimit] = useState(20);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(1);
  const [loadError, setLoadError] = useState('');
  const [todayCount, setTodayCount] = useState<number | null>(null);

  // One key per attempt. It is kept after a reply that never arrived, so tapping
  // again is recognised as the same reading, and replaced once the server has answered.
  const requestId = useRef(newRequestId());

  // Initials are only prefilled once the profile has loaded, and never over what was typed.
  useEffect(() => { setInitials((current) => current || defaultInitials); }, [defaultInitials]);

  const loadRooms = useCallback(async () => {
    try {
      const res = await getRooms();
      setRooms((res.data as Room[]).filter((r) => r.active !== false && !r.deleted));
    } catch {
      /* the form still works for the one-room case without this list */
    }
  }, []);

  const loadReadings = useCallback(async () => {
    try {
      const res = await getEnvironmentCensus({ page, limit });
      setReadings(res.data.items);
      setTotal(res.data.total);
      setTotalPages(res.data.total_pages);
      setLoadError('');
    } catch {
      setLoadError('Could not load the readings.');
    }
    try {
      const day = localDate();
      const res = await getEnvironmentCensus({ date_from: day, date_to: day, limit: 1 });
      setTodayCount(res.data.total);
    } catch {
      setTodayCount(null);
    }
  }, [page, limit]);

  useEffect(() => { loadRooms(); }, [loadRooms]);
  useEffect(() => { loadReadings(); }, [loadReadings]);
  useRefreshOnFocus(() => { loadReadings(); });

  const singleRoom = rooms.length === 1 ? rooms[0] : null;
  const needsRoomChoice = rooms.length > 1;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setMessage('');
    if (needsRoomChoice && !selectedRoom) {
      setError('Choose which room this reading is for.');
      return;
    }
    setSaving(true);
    try {
      await postEnvironmentCensus({
        room_id: needsRoomChoice ? selectedRoom : undefined,
        date,
        temperature_c: Number(temperature),
        humidity_pct: Number(humidity),
        initials: initials.trim(),
        comments: comments.trim() || undefined,
        request_id: requestId.current,
      });
      requestId.current = newRequestId();
      setMessage('Environment census recorded.');
      setTemperature('');
      setHumidity('');
      setComments('');
      setDate(localDate());
      if (page !== 1) setPage(1); else await loadReadings();
    } catch (err) {
      if (serverAnswered(err)) requestId.current = newRequestId();
      setError(submitErrorMessage(err, 'Failed to record the environment census'));
    } finally {
      setSaving(false);
    }
  };

  const invalid = useMemo(
    () => temperature === '' || humidity === '' || !initials.trim(),
    [temperature, humidity, initials],
  );

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-xl font-bold text-textPrimary">
          <Thermometer className="h-6 w-6 text-brandBlue" />
          Environment Census
        </h1>
        {isManagerPlus(user?.role) && (
          <Link to="/admin/environment-census/report" className="mt-1 inline-block text-sm font-semibold text-brandBlue hover:underline">
            View report and download CSV
          </Link>
        )}
        <p className="mt-1 text-sm text-textSecondary">
          Room temperature and humidity{singleRoom ? ` for Room ${singleRoom.room_number}` : ''}. Entries cannot be edited
          or deleted; to correct a mistake, record a new reading and say so in the comments.
        </p>
      </div>

      {todayCount === 0 && (
        <div className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          No reading has been recorded today yet.
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-4 rounded-xl border border-border bg-white p-5 shadow-sm">
        <h2 className="text-sm font-bold text-textPrimary">Record a reading</h2>
        {error && <div role="alert" className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>}
        {message && <div role="status" className="rounded-lg border border-green-300 bg-green-50 px-4 py-3 text-sm text-green-800">{message}</div>}

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          {needsRoomChoice && (
            <div className="sm:col-span-2">
              <label htmlFor="env-room" className={labelClass}>Room</label>
              <select id="env-room" value={selectedRoom} onChange={(e) => setSelectedRoom(e.target.value)} className={inputClass} required>
                <option value="">Select a room…</option>
                {rooms.map((r) => <option key={roomId(r)} value={roomId(r)}>Room {r.room_number}</option>)}
              </select>
            </div>
          )}
          <div>
            <label htmlFor="env-date" className={labelClass}>Date</label>
            <input id="env-date" type="date" value={date} min={daysAgo(MAX_BACKFILL_DAYS)} max={localDate()}
              onChange={(e) => setDate(e.target.value)} className={inputClass} required />
          </div>
          <div>
            <label htmlFor="env-initials" className={labelClass}>Initials</label>
            <input id="env-initials" type="text" value={initials} maxLength={6} autoComplete="off" autoCapitalize="characters"
              onChange={(e) => setInitials(e.target.value.toUpperCase())} className={inputClass} required />
          </div>
          <div>
            <label htmlFor="env-temp" className={labelClass}>Temperature (°C)</label>
            <input id="env-temp" type="number" inputMode="decimal" step="0.1" min={-10} max={60} value={temperature}
              onChange={(e) => setTemperature(e.target.value)} className={inputClass} required />
          </div>
          <div>
            <label htmlFor="env-humidity" className={labelClass}>Humidity (%)</label>
            <input id="env-humidity" type="number" inputMode="decimal" step="0.1" min={0} max={100} value={humidity}
              onChange={(e) => setHumidity(e.target.value)} className={inputClass} required />
          </div>
        </div>

        <div>
          <label htmlFor="env-comments" className={labelClass}>Comments (optional)</label>
          <textarea id="env-comments" rows={2} maxLength={1000} value={comments}
            onChange={(e) => setComments(e.target.value)} className={inputClass} />
        </div>

        <button type="submit" disabled={saving || invalid}
          className="w-full rounded-xl bg-brandBlue py-2.5 text-sm font-bold text-white transition-colors hover:bg-blue-700 disabled:opacity-50">
          {saving ? 'Saving…' : 'Record Environment Census'}
        </button>
      </form>

      <div className="overflow-hidden rounded-xl border border-border bg-white shadow-sm">
        <div className="border-b border-border px-5 py-3 text-sm font-bold text-textPrimary">Recorded readings</div>
        {loadError && <div className="px-5 py-3 text-sm text-red-700">{loadError}</div>}
        {!loadError && readings.length === 0 && <div className="px-5 py-6 text-sm text-textSecondary">No readings recorded yet.</div>}
        {readings.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase tracking-wide text-textSecondary">
                <tr>
                  <th className="px-4 py-2">Date</th>
                  <th className="px-4 py-2">Entered</th>
                  <th className="px-4 py-2">Temp (°C)</th>
                  <th className="px-4 py-2">Humidity (%)</th>
                  <th className="px-4 py-2">Initials</th>
                  <th className="px-4 py-2">Comments</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {readings.map((r) => (
                  <tr key={r.id}>
                    <td className="whitespace-nowrap px-4 py-2">{formatDay(r.date)}</td>
                    <td className="whitespace-nowrap px-4 py-2 text-textSecondary">{formatTime(r.created_at)}</td>
                    <td className="px-4 py-2 font-semibold">{r.temperature_c}</td>
                    <td className="px-4 py-2 font-semibold">{r.humidity_pct}</td>
                    <td className="px-4 py-2" title={r.recorded_by || undefined}>{r.initials}</td>
                    <td className="px-4 py-2 text-textSecondary">{r.comments || ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Paginator page={page} totalPages={totalPages} total={total} limit={limit}
          onPageChange={setPage} onLimitChange={(n) => { setLimit(n); setPage(1); }} />
      </div>
    </div>
  );
};
