/** An account. The server never sends passwords. */
/** The person who is logged in, if any, and what the login page has to know. */
interface Accounts {
  accounts: true;
  emails: boolean;
  maintenance: boolean;
  idle_minutes: number;
}

export type SessionInfo =
  | { accounts: false; emails: false; maintenance: false; user: null }
  | (Accounts & { user: null; seconds_left: null })
  | (Accounts & { user: User; seconds_left: number });

export type ActivityGroup = 'logins' | 'signups' | 'users' | 'images' | 'problems';

/** One line of the activity log. */
export interface Activity {
  id: string;
  /** Milliseconds, as in JavaScript. */
  time: number;
  kind: string;
  /** Who did it, such as "Sara Khan <sara@lgu.edu.pk>". Empty when nobody knows. */
  person: string;
  target: string;
  detail: string;
  address: string;
  browser: string;
}

export interface ActivityPage {
  total: number;
  page: number;
  entries: Activity[];
}

export interface User {
  id: number;
  /** Several people can have the same name. */
  name: string;
  /** Only the first administrator, and accounts from before everybody needed one, have none. */
  email: string | null;
  admin: boolean;
  created: string;
}

export interface ImageInfo {
  id: string;
  name: string;
  width: number;
  height: number;
  megapixels: number;
  channels: number;
  color_mode: string;
  bit_depth: number;
  dpi: [number, number] | null;
  format: string | null;
  size_bytes: number | null;
  statistics: { min: number; max: number; mean: number; std: number };
}

export type ParamValue = number | string | boolean;
export type Params = Record<string, ParamValue>;

/** A setting is shown only while all of its conditions are met. */
export interface Condition {
  param: string;
  values: ParamValue[];
}

interface ParamBase {
  name: string;
  label: string;
  help: string;
  when: Condition[];
}

export interface NumberParam extends ParamBase {
  kind: 'slider' | 'number';
  default: number;
  min: number;
  max: number;
  step: number;
  unit: string;
}

export interface ChoiceParam extends ParamBase {
  kind: 'choice';
  default: string;
  options: { value: string; label: string }[];
}

export interface SwitchParam extends ParamBase {
  kind: 'switch';
  default: boolean;
}

export type Param = NumberParam | ChoiceParam | SwitchParam;

export interface Operation {
  id: string;
  group: string;
  name: string;
  summary: string;
  params: Param[];
  second_image: boolean;
  second_image_when: Condition[];
  view: 'slider' | 'side';
}

export interface Sample {
  id: string;
  name: string;
}

export interface ProcessRequest {
  operation: string;
  image_id: string;
  second_image_id: string | null;
  params: Params;
}

export interface ProcessResponse {
  outputs: { label: string; image: NewImage }[];
  notes: string[];
  params: Params;
  elapsed_ms: number;
}

export type Channel = 'gray' | 'red' | 'green' | 'blue';
export type Histogram = { gray: number[] } & Partial<Record<Channel, number[]>>;

/** A new image as the server sends it, with what the screen shows of it. */
export type NewImage = ImageInfo & { histogram: Histogram; preview: string | null };

export type SaveFormat = 'png' | 'jpg' | 'bmp' | 'tiff';

/** Numbers of an image or a kernel, with the position of the first one. */
export interface Grid {
  label: string;
  values: number[][];
  left: number;
  top: number;
  tint: Channel | 'signed';
  /** Written next to a kernel, such as 1/25. */
  factor: string;
}

/** How one pixel of the result was calculated. */
export interface FigureCell {
  lines: string[];
  /** Column, row, width, and height of the values used, within the source grid. */
  window: [number, number, number, number];
  source: Grid | null;
  weights: Grid | null;
}

export interface Curve {
  /** Output level for every input level. */
  values: number[];
  marks: number[];
  histogram: number[] | null;
}

/** A small block of a result, worked out by the server from the real numbers. */
export interface Figure {
  formula: string;
  how: string[];
  sources: Grid[];
  /** Sign between two sources, such as + or AND. */
  join: string;
  kernels: Grid[];
  curve: Curve | null;
  output: Grid;
  cells: FigureCell[];
  by_channel: boolean;
  /** Index of the cell that was asked for, and its place in the input. */
  active: number;
  place: [number, number];
  input_size: [number, number];
  result_size: [number, number];
  notes: string[];
  picture: string | null;
}

export type ColorChannel = Exclude<Channel, 'gray'>;

export interface ExplainRequest extends ProcessRequest {
  x: number | null;
  y: number | null;
  on_result: boolean;
  channel: ColorChannel;
  with_picture: boolean;
}
