import { createTheme, type MantineColorsTuple } from '@mantine/core';

/** The green of the university crest, slightly darker so that text on it is easy to read. */
const accent: MantineColorsTuple = [
  '#e8f4ed', '#d0e8da', '#a3d1b6', '#73ba91', '#48a670',
  '#209556', '#00863f', '#007a3d', '#006331', '#004d26',
];

/** The last three are darker than the defaults, so that white text on them is easy to read. */
const red: MantineColorsTuple = [
  '#fff5f5', '#ffe3e3', '#ffc9c9', '#ffa8a8', '#ff8787',
  '#ff6b6b', '#fa5252', '#c22a24', '#ae211b', '#a81f18',
];

export const theme = createTheme({
  primaryColor: 'accent',
  primaryShade: 7,
  colors: { accent, red },
  fontFamily: "'Source Sans 3 Variable', 'Segoe UI', system-ui, sans-serif",
  fontSizes: { xs: '13px', sm: '15px', md: '16px', lg: '18px', xl: '21px' },
  headings: { fontFamily: 'inherit', fontWeight: '600' },
  defaultRadius: 10,
  cursorType: 'pointer',
  components: {
    Tooltip: { defaultProps: { openDelay: 350, withArrow: true, fz: 13 } },
    ActionIcon: { defaultProps: { variant: 'subtle', color: 'gray', radius: 'xl' } },
    Button: { defaultProps: { radius: 'xl' } },
    Checkbox: { defaultProps: { radius: 5 } },
    Input: { defaultProps: { radius: 'xl' } },
    SegmentedControl: { defaultProps: { radius: 'xl' } },
    Notification: { defaultProps: { closeButtonProps: { 'aria-label': 'Close' } } },
  },
});

/** Checked for color-blind separation and contrast on white. */
export const SERIES = {
  gray: { label: 'Brightness', color: '#4b5a6e' },
  red: { label: 'Red', color: '#c8372d' },
  green: { label: 'Green', color: '#12805c' },
  blue: { label: 'Blue', color: '#2f6fed' },
} as const;
