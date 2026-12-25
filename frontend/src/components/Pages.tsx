import { Pagination, Select } from '@mantine/core';
import classes from './Pages.module.css';

export const SIZES = ['25', '50', '100'];

interface Props {
  /** The page that is shown, from 1 on. */
  page: number;
  /** Rows on one page, as one of ``SIZES``. */
  size: string;
  /** All rows on all pages. */
  total: number;
  onPage: (page: number) => void;
  onSize: (size: string) => void;
}

/** What belongs below a long table: how much there is, and the way to the other pages. */
export function Pages({ page, size, total, onPage, onSize }: Props) {
  const pages = Math.ceil(total / Number(size));
  const first = (page - 1) * Number(size) + 1;
  return (
    <div className={classes.footer}>
      <p className="tabular" role="status">
        {first.toLocaleString('en-US')} to{' '}
        {Math.min(total, first + Number(size) - 1).toLocaleString('en-US')} of{' '}
        {total.toLocaleString('en-US')}
      </p>
      {pages > 1 && (
        <Pagination
          total={pages}
          value={page}
          onChange={onPage}
          siblings={1}
          boundaries={1}
          radius="xl"
          getControlProps={(control) => ({ 'aria-label': `${control} page` })}
          getItemProps={(number) => ({ 'aria-label': `Page ${number}` })}
        />
      )}
      <Select
        className={classes.size}
        size="sm"
        label="Rows"
        data={SIZES}
        value={size}
        allowDeselect={false}
        onChange={(value) => onSize(value ?? SIZES[0])}
      />
    </div>
  );
}
