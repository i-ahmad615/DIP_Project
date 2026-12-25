import katex from 'katex';
import 'katex/dist/katex.min.css';
import { useMemo } from 'react';

export function Formula({ children, className }: { children: string; className?: string }) {
  const html = useMemo(
    () => katex.renderToString(children, { displayMode: true, throwOnError: false }),
    [children],
  );
  return <div className={className} dangerouslySetInnerHTML={{ __html: html }} />;
}
