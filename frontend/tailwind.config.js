/** @type {import('tailwindcss').Config} */
export default {
  darkMode: ['class'],
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        canvas: 'rgb(var(--canvas) / <alpha-value>)',
        surface: 'rgb(var(--surface) / <alpha-value>)',
        elevated: 'rgb(var(--elevated) / <alpha-value>)',
        line: 'rgb(var(--line) / <alpha-value>)',
        ink: 'rgb(var(--ink) / <alpha-value>)',
        muted: 'rgb(var(--muted) / <alpha-value>)',
        faint: 'rgb(var(--faint) / <alpha-value>)',
        accent: 'rgb(var(--accent) / <alpha-value>)',
        'accent-ink': 'rgb(var(--accent-ink) / <alpha-value>)',
        ok: 'rgb(var(--ok) / <alpha-value>)',
        warn: 'rgb(var(--warn) / <alpha-value>)',
        danger: 'rgb(var(--danger) / <alpha-value>)',
      },
      borderRadius: { md: '8px', lg: '12px', xl: '16px' },
      fontSize: {
        xs: ['12px', '1.4'], sm: ['14px', '1.45'], base: ['15px', '1.55'],
        lg: ['16px', '1.5'], xl: ['18px', '1.35'], '2xl': ['22px', '1.25'], '3xl': ['28px', '1.2'],
      },
      boxShadow: { pop: '0 16px 48px -12px rgb(var(--shadow) / 0.3), 0 0 0 1px rgb(var(--line) / 0.6)' },
    },
  },
  plugins: [],
};

