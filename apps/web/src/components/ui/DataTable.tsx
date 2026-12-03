import type { ReactNode } from "react";
import { useNarrow } from "./useNarrow";

export interface Column<Row> {
  key: string;
  header: string;
  cell(row: Row): ReactNode;
  align?: "end";
  // The cell that names the row. It becomes the title of the stacked card on a phone.
  title?: boolean;
  // Row actions sit last. On a phone they become a button group under the labelled values.
  actions?: boolean;
  // Hide this column on a phone (an internal id, say).
  hideNarrow?: boolean;
  // A tooltip for the cell, for the raw name behind a plain sentence.
  hint?(row: Row): string | undefined;
}

// One component for every table. A real table from 640 px up; below that every row is a card of
// labelled values. One layout is rendered at a time, and nothing scrolls sideways.
export function DataTable<Row>({
  columns,
  rows,
  rowKey,
  caption,
  footer,
  narrow: forced,
}: {
  columns: Column<Row>[];
  rows: Row[];
  rowKey(row: Row): string;
  caption: string;
  // A closing line, such as a total. A row at the foot of the table, a bold line under the cards.
  footer?: { label: string; value: ReactNode };
  narrow?: boolean;
}) {
  const detected = useNarrow();
  const narrow = forced ?? detected;
  if (narrow) {
    const title = columns.find((column) => column.title);
    const actions = columns.find((column) => column.actions);
    const fields = columns.filter(
      (column) => column !== title && column !== actions && !column.hideNarrow,
    );
    return (
      <ul className="stacked-list" aria-label={caption}>
        {rows.map((row) => (
          <li key={rowKey(row)} className="stacked-row">
            {title && <div className="stacked-title">{title.cell(row)}</div>}
            <dl>
              {fields.map((column) => (
                <div key={column.key} style={{ display: "contents" }}>
                  <dt>{column.header}</dt>
                  <dd>{column.cell(row)}</dd>
                </div>
              ))}
            </dl>
            {actions && <div className="cell-actions">{actions.cell(row)}</div>}
          </li>
        ))}
        {footer && (
          <li className="stacked-total">
            <span>{footer.label}</span>
            <span className="num">{footer.value}</span>
          </li>
        )}
      </ul>
    );
  }
  return (
    <div className="table-wrap">
      <table>
        <caption className="visually-hidden">{caption}</caption>
        <thead>
          <tr>
            {columns.map((column) => (
              <th
                key={column.key}
                scope="col"
                className={column.align === "end" ? "num" : undefined}
              >
                {column.actions ? (
                  <span className="visually-hidden">{column.header}</span>
                ) : (
                  column.header
                )}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={rowKey(row)}>
              {columns.map((column) =>
                column.title ? (
                  <th key={column.key} scope="row" title={column.hint?.(row)}>
                    {column.cell(row)}
                  </th>
                ) : (
                  <td key={column.key} className={column.align === "end" ? "num" : undefined}>
                    {column.actions ? (
                      <div className="cell-actions">{column.cell(row)}</div>
                    ) : (
                      column.cell(row)
                    )}
                  </td>
                ),
              )}
            </tr>
          ))}
        </tbody>
        {footer && (
          <tfoot>
            <tr>
              <th scope="row" colSpan={Math.max(1, columns.length - 1)}>
                {footer.label}
              </th>
              <td className="num">{footer.value}</td>
            </tr>
          </tfoot>
        )}
      </table>
    </div>
  );
}
