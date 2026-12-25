/** Written as in a textbook, with a real minus sign. */
export const written = (value: number) => String(value).replace('-', '−');

/** For use after another value, with brackets around negative numbers. */
export const signed = (value: number) => (value < 0 ? `(${written(value)})` : written(value));

export const product = (a: number, b: number) =>
  written(Number((a * b).toFixed(Number.isInteger(b) ? 0 : 2)));
