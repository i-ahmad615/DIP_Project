import { Button, Switch } from '@mantine/core';
import { IconTool } from '@tabler/icons-react';
import { useState } from 'react';
import { switchMaintenance } from '../api/client';
import { useSession } from '../session';
import { showError } from '../store';
import classes from './MaintenanceControls.module.css';
import { Window } from './Window';
import frame from './Window.module.css';

function useMaintenance() {
  const isOn = useSession((state) => state.maintenance);
  const [busy, setBusy] = useState(false);

  async function change(on: boolean) {
    setBusy(true);
    try {
      useSession.setState(await switchMaintenance(on));
    } catch (error) {
      showError(error);
    }
    setBusy(false);
  }

  return { isOn, busy, change };
}

/** Reminds administrators on every page that nobody else can use the site. */
export function MaintenanceBar() {
  const { isOn, busy, change } = useMaintenance();
  if (!isOn) return null;
  return (
    <div className={`${classes.bar} glass`} role="status">
      <IconTool size={19} aria-hidden />
      <p>
        <strong>Under maintenance.</strong> Only administrators can use the site.
      </p>
      <Button size="xs" loading={busy} onClick={() => void change(false)}>End maintenance</Button>
    </div>
  );
}

/** The switch on the page "Users". */
export function MaintenanceSwitch() {
  const { isOn, busy, change } = useMaintenance();
  const [asking, setAsking] = useState(false);
  const close = () => setAsking(false);

  return (
    <>
      {/* The texts are not a label of the switch, because a click on them would then turn it on. */}
      <div className={classes.switch}>
        <Switch
          size="md"
          classNames={{ input: classes.input, track: classes.track, thumb: classes.thumb }}
          aria-label="Under maintenance"
          aria-describedby="maintenance-text"
          checked={isOn}
          disabled={busy}
          onChange={() => (isOn ? void change(false) : setAsking(true))}
        />
        <div>
          <p>Under maintenance</p>
          <p id="maintenance-text">While this is on, only administrators can use the site.</p>
        </div>
      </div>
      <Window opened={asking} onClose={close} title="Start maintenance?">
        <p className={frame.text}>
          Everybody except administrators will see the page “Under maintenance” until you turn it
          off again. Their images are not deleted.
        </p>
        <div className={frame.buttons}>
          <Button variant="default" onClick={close}>Cancel</Button>
          <Button
            data-autofocus
            loading={busy}
            onClick={() => void change(true).then(close)}
          >
            Start maintenance
          </Button>
        </div>
      </Window>
    </>
  );
}
