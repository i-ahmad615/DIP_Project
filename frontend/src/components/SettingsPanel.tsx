import { Button, Tooltip } from '@mantine/core';
import { IconPlayerPlayFilled, IconRestore } from '@tabler/icons-react';
import {
  currentOperation, currentParams, hasChangedParams, isVisible, needsSecond, secondImage, useStore,
} from '../store';
import { ImagePicker } from './ImagePicker';
import { ParamControl } from './ParamControl';
import classes from './SettingsPanel.module.css';
import { TechniqueSelect } from './TechniqueNav';

export function SettingsPanel() {
  const state = useStore();
  const operation = currentOperation(state);
  const params = currentParams(state);
  if (!operation) return null;

  const second = needsSecond(operation, params);
  const secondId = second ? secondImage(state) : null;
  const changed = hasChangedParams(state);

  return (
    <section className={`panel ${classes.panel}`} aria-label="Settings">
      <TechniqueSelect />
      <div>
        <div className={classes.heading}>
          <h2 className={classes.title}>{operation.name}</h2>
          {changed && (
            <Tooltip label="Go back to the default settings">
              <Button
                size="compact-xs"
                variant="subtle"
                color="gray"
                leftSection={<IconRestore size={14} />}
                onClick={state.resetParams}
              >
                Reset
              </Button>
            </Tooltip>
          )}
        </div>
        <p className={classes.summary}>{operation.summary}</p>
      </div>

      <ImagePicker
        label={second ? 'First image' : 'Input image'}
        value={state.inputId}
        onChange={state.setInput}
        onUpload={(files) => void state.upload(files)}
      />
      {second && (
        <ImagePicker
          label="Second image"
          value={secondId}
          onChange={state.setSecond}
          onUpload={(files) => void state.upload(files, 'second')}
          error={secondId ? undefined : 'Choose or upload a second image to continue.'}
        />
      )}

      {operation.params.map(
        (param) =>
          isVisible(param, params) && (
            <ParamControl
              key={`${operation.id}-${param.name}`}
              param={param}
              value={params[param.name]}
              onChange={(value) => state.setParam(param.name, value)}
            />
          ),
      )}

      <Button
        fullWidth
        className={classes.apply}
        leftSection={<IconPlayerPlayFilled size={14} />}
        loading={state.processing}
        disabled={!state.inputId || (second && !secondId)}
        onClick={() => void state.apply()}
      >
        Apply
      </Button>
    </section>
  );
}
