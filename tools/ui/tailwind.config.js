/** Design tokens taken from the Stitch export. */
const COLORS = {
  'status-downloading': '#00E5FF',
  'status-idle': '#818CF8',
  'status-paused': '#FEC931',
  'status-complete': '#34D399',
  'status-error': '#FF5449',
  'status-overwrite': '#FF9F43',
  'neon-violet': '#C084FC',
  'dark-primary': '#C3F5FF',
  'dark-on-primary': '#00363D',
  'dark-primary-container': '#00E5FF',
  'dark-on-primary-container': '#00363D',
  'dark-secondary': '#98D0DA',
  'dark-on-secondary': '#00363D',
  'dark-secondary-container': '#11505A',
  'dark-on-secondary-container': '#D2F7FF',
  'dark-tertiary': '#FFEAC0',
  'dark-on-tertiary': '#3E2E00',
  'dark-tertiary-container': '#FEC931',
  'dark-on-tertiary-container': '#3E2E00',
  'dark-error': '#FFB4AB',
  'dark-on-error': '#690005',
  'dark-error-container': '#93000A',
  'dark-on-error-container': '#FFDAD6',
  'dark-background': '#080F11',
  'dark-on-background': '#DCE4E5',
  'dark-surface': '#0D1516',
  'dark-surface-container-lowest': '#080F11',
  'dark-surface-container-low': '#151D1E',
  'dark-surface-container': '#192122',
  'dark-surface-container-high': '#242B2D',
  'dark-surface-container-highest': '#2E3638',
  'dark-on-surface': '#DCE4E5',
  'dark-on-surface-variant': '#BAC9CC',
  'dark-outline': '#849396',
  'dark-outline-variant': '#3B494C',
};

// Every colour is a variable (--c-<name>, as "r g b"), so a Tempest theme can replace it.
// The defaults below are written into :root, so without a theme nothing changes.
const channels = (hex) => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16)).join(' ');
const colorVariables = Object.fromEntries(Object.entries(COLORS).map(([name, hex]) => [`--c-${name}`, channels(hex)]));
const colorTokens = Object.fromEntries(Object.keys(COLORS).map((name) => [name, `rgb(var(--c-${name}) / <alpha-value>)`]));

// Corners and border width are variables for the same reason; round things (rounded-full) always stay round.
const RADII = { sm: '6px', DEFAULT: '8px', md: '12px', lg: '16px', xl: '20px' };
const radiusName = (name) => `--radius${name === 'DEFAULT' ? '' : `-${name}`}`;
const shapeVariables = {
  ...Object.fromEntries(Object.entries(RADII).map(([name, px]) => [radiusName(name), px])),
  '--radius-check': '4px', '--border-width': '1px',
};
const radiusTokens = Object.fromEntries(Object.keys(RADII).map((name) => [name, `var(${radiusName(name)})`]));

module.exports = {
  content: ['../../tempestdl/ui/index.html', '../../tempestdl/ui/js/*.js'],
  theme: {
    extend: {
      colors: colorTokens,
      borderRadius: { ...radiusTokens, check: 'var(--radius-check)', full: '9999px' },
      borderWidth: { DEFAULT: 'var(--border-width)' },
      spacing: {
        'gutter-xs': '4px',
        'gutter-sm': '8px',
        'gutter-md': '16px',
        'gutter-lg': '24px',
        'gutter-xl': '32px',
        'section': '40px',
        'page-margin': '24px',
      },
      fontFamily: {
        'display': ['"Space Grotesk"', 'sans-serif'],
        'headline': ['"Space Grotesk"', 'sans-serif'],
        'title': ['"Space Grotesk"', 'sans-serif'],
        'body': ['"Ubuntu"', 'sans-serif'],
        'label': ['"Ubuntu"', 'sans-serif'],
        'mono': ['"Space Mono"', 'monospace'],
      },
      fontSize: {
        'display-lg': ['36px', { lineHeight: '42px', letterSpacing: '-0.5px', fontWeight: '700' }],
        'display-lg-mobile': ['28px', { lineHeight: '34px', letterSpacing: '-0.25px', fontWeight: '700' }],
        'headline-lg': ['24px', { lineHeight: '30px', letterSpacing: '-0.25px', fontWeight: '700' }],
        'headline-md': ['18px', { lineHeight: '24px', letterSpacing: '0px', fontWeight: '600' }],
        'title-md': ['15px', { lineHeight: '20px', letterSpacing: '0px', fontWeight: '600' }],
        'body-md': ['14px', { lineHeight: '20px', letterSpacing: '0px', fontWeight: '400' }],
        'body-sm': ['12px', { lineHeight: '16px', letterSpacing: '0px', fontWeight: '400' }],
        'label-lg': ['14px', { lineHeight: '20px', letterSpacing: '0.1px', fontWeight: '500' }],
        'label-sm': ['11px', { lineHeight: '16px', letterSpacing: '0.4px', fontWeight: '500' }],
        'mono-md': ['13px', { lineHeight: '18px', letterSpacing: '0px', fontWeight: '700' }],
        'mono-sm': ['11px', { lineHeight: '16px', letterSpacing: '0px', fontWeight: '400' }],
      },
      transitionDuration: {
        'state-change': '120ms',
        'surface-enter': '240ms',
        'slime-ambient': '4000ms',
      },
      transitionDelay: {
        'state-change': '0ms',
        'surface-enter': '0ms',
        'slime-ambient': '0ms',
      },
      transitionTimingFunction: {
        'state-change': 'ease-out',
        'surface-enter': 'cubic-bezier(0.2, 0, 0, 1)',
        'slime-ambient': 'ease-in-out',
      },
    },
  },
  plugins: [require('@tailwindcss/forms'), ({ addBase }) => addBase({ ':root': { ...colorVariables, ...shapeVariables } })],
};
