import React, { useState } from 'react';
import { Eye, EyeOff } from 'lucide-react';

type PasswordInputProps = Omit<React.InputHTMLAttributes<HTMLInputElement>, 'type'>;

/** A password field with an eye button to check what has been typed. */
export const PasswordInput: React.FC<PasswordInputProps> = (props) => {
  const [visible, setVisible] = useState(false);

  return (
    <div className="relative mt-1">
      <input
        {...props}
        type={visible ? 'text' : 'password'}
        // Revealed text must not be spell-checked or auto-corrected.
        spellCheck={false}
        autoCapitalize="none"
        autoCorrect="off"
        className="w-full rounded-md border border-border px-3 py-2 pr-10 text-sm focus:border-brandBlue focus:outline-none"
      />
      <button
        type="button"
        onClick={() => setVisible((prev) => !prev)}
        // Keeps the cursor, and the tablet keyboard, in the field.
        onMouseDown={(e) => e.preventDefault()}
        aria-label={visible ? 'Hide password' : 'Show password'}
        className="absolute inset-y-0 right-0 flex items-center px-3 text-textSecondary hover:text-textPrimary"
      >
        {visible ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
      </button>
    </div>
  );
};
