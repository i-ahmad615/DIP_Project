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
