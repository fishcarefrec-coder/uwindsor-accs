import React, { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useAuth } from '../../context/AuthContext';
import { login, refreshSession } from '../../lib/api';
import { getToken, setToken } from '../../lib/session';
import { PasswordInput } from '../ui/PasswordInput';

/** Renew once the token is this old, so an active user always has most of it left. */
const RENEW_AFTER_SECONDS = 60 * 60;
const LIFETIME_SECONDS = 12 * 60 * 60;
const RETRY_AFTER_MS = 5 * 60 * 1000;

const claimsOf = (token: string): { exp?: number; rem?: boolean } => {
  try {
    return JSON.parse(atob(token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')));
  } catch {
    return {};
  }
};

/**
 * Keeps an in-use session alive, and when a session does end, asks for the
 * password on top of the current page so nothing half-typed is lost.
 */
export const SessionKeeper: React.FC = () => {
  const { user, logout, refetchUser } = useAuth();
  const queryClient = useQueryClient();
  const [ended, setEnded] = useState(false);
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!user) {
      setEnded(false);
      return;
    }
    const onEnded = () => setEnded(true);
    window.addEventListener('session-ended', onEnded);
    return () => window.removeEventListener('session-ended', onEnded);
  }, [user]);

  // Renewal is driven by touches and key presses only. Background polling must
  // not keep an abandoned tablet signed in.
  useEffect(() => {
    if (!user || ended) return;
    let waitUntil = 0;
    const onActivity = async () => {
      const token = getToken();
      if (!token || Date.now() < waitUntil) return;
      const { exp, rem } = claimsOf(token);
      if (rem !== false || !exp) return;
      if (exp - Date.now() / 1000 > LIFETIME_SECONDS - RENEW_AFTER_SECONDS) return;
      waitUntil = Date.now() + RETRY_AFTER_MS;
      try {
        const { data } = await refreshSession();
        // Skip if the person signed out while the request was in flight.
        if (data.renewed && getToken() === token) setToken(data.access_token, false);
      } catch {
        // An ended session is reported by the API client; anything else retries later.
      }
    };
    window.addEventListener('pointerdown', onActivity, true);
    window.addEventListener('keydown', onActivity, true);
    return () => {
      window.removeEventListener('pointerdown', onActivity, true);
      window.removeEventListener('keydown', onActivity, true);
    };
  }, [user, ended]);

  if (!ended || !user) return null;

  const close = () => {
    setEnded(false);
    setPassword('');
    setError('');
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    const remember = localStorage.getItem('token') !== null;
    try {
      const { data } = await login({ email: user.email, password, remember_me: remember });
      setToken(data.access_token, remember);
      close();
      await refetchUser();
      void queryClient.invalidateQueries();
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Could not sign in. Check your connection and try again.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div role="dialog" aria-modal="true" aria-labelledby="session-title"
      className="fixed inset-0 z-[200] flex items-center justify-center bg-slate-900/70 p-4 print:hidden">
      <form onSubmit={handleSubmit} className="w-full max-w-sm space-y-4 rounded-xl bg-white p-6 shadow-xl">
        <div>
          <h2 id="session-title" className="text-lg font-bold text-textPrimary">Please sign in again</h2>
          <p className="mt-1 text-sm text-textSecondary">
            Your session ended. This page is still here, so nothing you typed is lost. Sign in, then save again.
          </p>
        </div>
        {error && <div role="alert" className="rounded-md bg-red-50 p-3 text-sm font-medium text-danger">{error}</div>}
        <p className="break-all text-sm font-semibold text-textPrimary">{user.email}</p>
        <label className="block text-sm font-medium text-textPrimary">
          Password
          <PasswordInput required autoFocus value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        <button type="submit" disabled={busy}
          className="w-full rounded-md bg-brandBlue px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">
          {busy ? 'Signing in…' : 'Sign in'}
        </button>
        <button type="button" onClick={() => { close(); logout(); }}
          className="w-full text-sm font-semibold text-textSecondary hover:text-textPrimary">
          Not you? Sign out
        </button>
      </form>
    </div>
  );
};
