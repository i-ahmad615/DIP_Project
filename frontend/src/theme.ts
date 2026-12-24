import { createTheme, type MantineColorsTuple } from '@mantine/core';

const accent: MantineColorsTuple = [
  '#eef3fd', '#dae5fa', '#b3c9f4', '#89abee', '#6690e8',
  '#4a78dd', '#3466d2', '#2457c5', '#1c48a8', '#163a88',
];

export const theme = createTheme({
  primaryColor: 'accent',
  primaryShade: 7,
  colors: { accent },
  fontFamily: "'Public Sans Variable', 'Segoe UI', system-ui, sans-serif",
  headings: { fontFamily: 'inherit', fontWeight: '650' },
  defaultRadius: 6,
  cursorType: 'pointer',
  components: {
    Tooltip: { defaultProps: { openDelay: 350, withArrow: true, fz: 12 } },
    ActionIcon: { defaultProps: { variant: 'subtle', color: 'gray' } },
  },
});

/** Checked for color-blind separation and contrast on white. */
export const SERIES = {
  gray: { label: 'Brightness', color: '#4b5a6e' },
  red: { label: 'Red', color: '#c8372d' },
  green: { label: 'Green', color: '#12805c' },
  blue: { label: 'Blue', color: '#2f6fed' },
} as const;
