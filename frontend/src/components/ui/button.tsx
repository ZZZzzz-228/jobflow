import React from 'react';

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger' | 'outline';
type Size = 'sm' | 'md';

const VARIANTS: Record<Variant, string> = {
  primary: 'primary-action',
  secondary: 'border border-accent/20 bg-accent/10 text-accent enabled:hover:bg-accent/15 enabled:active:bg-accent/20',
  outline: 'border border-faint/40 bg-surface text-ink enabled:hover:border-faint/70 enabled:hover:bg-elevated',
  ghost: 'text-muted enabled:hover:bg-elevated enabled:hover:text-ink',
  danger: 'border border-danger/30 bg-danger/5 text-danger enabled:hover:bg-danger/10 enabled:active:bg-danger/15',
};

const SIZES: Record<Size, string> = {
  sm: 'h-9 px-3 text-xs',
  md: 'h-11 px-4 text-sm',
};

export type ButtonProps = React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: Size };

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = 'primary', size = 'md', className = '', type = 'button', ...props },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      className={`control inline-flex items-center justify-center gap-1.5 rounded-md font-semibold disabled:opacity-40 disabled:cursor-not-allowed ${VARIANTS[variant]} ${SIZES[size]} ${className}`}
      {...props}
    />
  );
});

