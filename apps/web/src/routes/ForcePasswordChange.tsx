import React, { useState } from 'react';
import { Navigate } from 'react-router-dom';
import { changePassword } from '../lib/api';
import { useAuth } from '../context/AuthContext';
import { homePathForRole } from '../lib/roles';
import { PasswordInput } from '../components/ui/PasswordInput';

/**
 * Shown to someone signed in with a temporary password set by an admin. The API
 * refuses everything else until it is replaced, so this is the only screen.
 */
export const ForcePasswordChange: React.FC = () => {
  const { user, loading, logout, refetchUser } = useAuth();
  const [oldPassword, setOldPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  if (loading) return null;
  if (!user) return <Navigate to="/login" replace />;
  // Also where a successful change ends up, once the profile has been reloaded.
  if (!user.must_change_password) return <Navigate to={homePathForRole(user.role)} replace />;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    if (newPassword !== confirmPassword) {
      setError('New passwords do not match');
      return;
    }
    setSaving(true);
    try {
      await changePassword({
        old_password: oldPassword,
        new_password: newPassword,
        confirm_password: confirmPassword,
      });
      await refetchUser();
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to change password. Please try again.');
    } finally {
      setSaving(false);
    }
  };

  const fields = [
    { id: 'temporary-password', label: 'Temporary password', value: oldPassword, set: setOldPassword, auto: 'current-password', min: undefined },
    { id: 'new-password', label: 'New password (at least 6 characters)', value: newPassword, set: setNewPassword, auto: 'new-password', min: 6 },
    { id: 'confirm-password', label: 'Confirm new password', value: confirmPassword, set: setConfirmPassword, auto: 'new-password', min: 6 },
  ];

  return (
    <div className="flex min-h-screen items-center justify-center bg-surface px-4">
      <div className="w-full max-w-md rounded-xl bg-white p-8 shadow-md border border-border space-y-6">
        <div className="text-center">
          <h1 className="text-2xl font-bold text-textPrimary">Choose a New Password</h1>
          <p className="mt-1 text-sm text-textSecondary">
            Your password was reset. Set your own password to continue as {user.email}.
          </p>
        </div>

        {error && <div className="rounded-md bg-red-50 p-3 text-sm font-medium text-danger">{error}</div>}

        <form onSubmit={handleSubmit} className="space-y-4">
          {fields.map((f) => (
            <div key={f.id}>
              <label htmlFor={f.id} className="block text-sm font-medium text-textPrimary">{f.label}</label>
              <PasswordInput
                id={f.id}
                required
                minLength={f.min}
                autoComplete={f.auto}
                value={f.value}
                onChange={(e) => f.set(e.target.value)}
              />
            </div>
          ))}

          <button
            type="submit"
            disabled={saving}
            className="w-full rounded-md bg-brandBlue py-2.5 text-sm font-semibold text-white transition-colors hover:bg-brandBlueDark disabled:opacity-50"
          >
            {saving ? 'Saving...' : 'Save New Password'}
          </button>
        </form>

        <div className="text-center">
          <button type="button" onClick={logout} className="text-sm font-semibold text-brandBlue hover:underline">
            Sign out
          </button>
        </div>
      </div>
    </div>
  );
};
