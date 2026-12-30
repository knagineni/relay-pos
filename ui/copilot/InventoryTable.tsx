// Shows device variants and the stock counts returned by a Copilot inventory query.

import type { Run } from "../types";

export function InventoryTable({ items }: { items: Run["inventory"] }) {
  if (!items?.length) return null;
  return (
    <table className="inventoryTable" aria-label="Store inventory">
      <thead>
        <tr>
          <th scope="col">Device</th>
          <th scope="col">Available</th>
        </tr>
      </thead>
      <tbody>
        {items.map(({ name, storage, color, stock }) => (
          <tr key={name}>
            <th scope="row">
              {name}
              <small>{[storage, color].filter(Boolean).join(" · ")}</small>
            </th>
            <td>
              <span className={"badge " + (stock ? "green" : "warn")}>
                {stock ? `${stock} in stock` : "Out of stock"}
              </span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
