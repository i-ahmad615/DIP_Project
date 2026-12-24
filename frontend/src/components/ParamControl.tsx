import { Input, NumberInput, SegmentedControl, Select, Slider, Switch } from '@mantine/core';
import { useId } from 'react';
import type { NumberParam, Param, ParamValue } from '../api/types';
import classes from './ParamControl.module.css';

interface Props<T extends Param = Param> {
  param: T;
  value: ParamValue;
  onChange: (value: ParamValue) => void;
}

const decimals = (step: number) => (Number.isInteger(step) ? 0 : 1);

function NumberControl({ param, value, onChange }: Props<NumberParam>) {
  const id = useId();
  const suffix = param.unit === '%' ? '%' : param.unit && ` ${param.unit}`;
  const input = (
    <NumberInput
      id={id}
      size="xs"
      className={param.kind === 'slider' ? classes.number : undefined}
      value={Number(value)}
      onChange={(next) => typeof next === 'number' && onChange(next)}
      min={param.min}
      max={param.max}
      step={param.step}
      decimalScale={decimals(param.step)}
      suffix={suffix}
      clampBehavior="blur"
      allowNegative={param.min < 0}
    />
  );
  if (param.kind === 'number') {
    return (
      <Input.Wrapper label={param.label} id={id} description={param.help || undefined}
        inputWrapperOrder={['label', 'input', 'description']}>
        {input}
      </Input.Wrapper>
    );
  }
  return (
    <div>
      <div className={classes.row}>
        <label htmlFor={id} className={classes.label}>{param.label}</label>
        {input}
      </div>
      <Slider
        size={4}
        thumbSize={16}
        label={null}
        thumbLabel={param.label}
        value={Number(value)}
        onChange={onChange}
        min={param.min}
        max={param.max}
        step={param.step}
        classNames={{ root: classes.slider, thumb: classes.thumb }}
      />
      {param.help && <p className={classes.help}>{param.help}</p>}
    </div>
  );
}

/** Builds the right control from the description sent by the server. */
export function ParamControl({ param, value, onChange }: Props) {
  if (param.kind === 'switch') {
    return (
      <Switch
        label={param.label}
        description={param.help || undefined}
        checked={Boolean(value)}
        onChange={(event) => onChange(event.currentTarget.checked)}
      />
    );
  }

  if (param.kind === 'choice') {
    const length = param.options.reduce((sum, option) => sum + option.label.length, 0);
    const short = param.options.length <= 3 && length <= 30;
    return (
      <div>
        {short ? (
          <>
            <div className={classes.label}>{param.label}</div>
            <SegmentedControl
              fullWidth
              size="xs"
              className={classes.segments}
              aria-label={param.label}
              value={String(value)}
              onChange={onChange}
              data={param.options}
            />
          </>
        ) : (
          <Select
            size="sm"
            label={param.label}
            value={String(value)}
            onChange={(next) => next && onChange(next)}
            allowDeselect={false}
            data={param.options}
          />
        )}
        {param.help && <p className={classes.help}>{param.help}</p>}
      </div>
    );
  }

  return <NumberControl param={param} value={value} onChange={onChange} />;
}
