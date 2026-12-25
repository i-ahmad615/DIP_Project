import { Select } from '@mantine/core';
import {
  IconAdjustments, IconBlur, IconColorFilter, IconContrast2, IconLogicAnd, IconMathSymbols,
  IconRulerMeasure, IconSquareHalf, IconTriangle, IconVectorTriangle, IconWand,
  type Icon,
} from '@tabler/icons-react';
import { useEffect, useMemo, useRef } from 'react';
import type { Operation } from '../api/types';
import { useStore } from '../store';
import classes from './TechniqueNav.module.css';

const ICONS: Record<string, Icon> = {
  Convert: IconSquareHalf,
  Channels: IconColorFilter,
  Geometry: IconRulerMeasure,
  Enhance: IconWand,
  Smooth: IconBlur,
  Sharpen: IconTriangle,
  Edges: IconVectorTriangle,
  Threshold: IconContrast2,
  Arithmetic: IconMathSymbols,
  Logical: IconLogicAnd,
};

/** The techniques by group, in the order of the course. */
export function useGroups() {
  const operations = useStore((state) => state.operations);
  return useMemo(() => {
    const groups = new Map<string, Operation[]>();
    for (const operation of operations) {
      groups.set(operation.group, [...(groups.get(operation.group) ?? []), operation]);
    }
    return [...groups];
  }, [operations]);
}

export function TechniqueNav() {
  const groups = useGroups();
  const operationId = useStore((state) => state.operationId);
  const setOperation = useStore((state) => state.setOperation);

  // Opening a result from the history can select a technique out of view.
  const current = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    current.current?.scrollIntoView({ block: 'nearest' });
  }, [operationId]);

  return (
    <nav className={classes.nav} aria-label="Techniques">
      {groups.map(([group, operations]) => {
        const GroupIcon = ICONS[group] ?? IconAdjustments;
        return (
          <div key={group} className={classes.group}>
            <h2 className={classes.groupName}>
              <GroupIcon size={15} stroke={1.7} aria-hidden />
              {group}
            </h2>
            {operations.map((operation) => (
              <button
                key={operation.id}
                ref={operation.id === operationId ? current : undefined}
                type="button"
                className={classes.item}
                aria-current={operation.id === operationId || undefined}
                onClick={() => setOperation(operation.id)}
              >
                {operation.name}
              </button>
            ))}
          </div>
        );
      })}
    </nav>
  );
}

/** The same list as a menu, for where the list does not fit. */
export function TechniqueSelect({ className }: { className?: string }) {
  const groups = useGroups();
  const operationId = useStore((state) => state.operationId);
  const setOperation = useStore((state) => state.setOperation);

  return (
    <Select
      className={className}
      label="Technique"
      value={operationId}
      onChange={(id) => id && setOperation(id)}
      allowDeselect={false}
      data={groups.map(([group, operations]) => ({
        group,
        items: operations.map(({ id, name }) => ({ value: id, label: name })),
      }))}
    />
  );
}
