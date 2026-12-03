import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { DataTable, type Column } from "./DataTable";
import { NARROW_PX, narrowQuery, useNarrow } from "./useNarrow";

interface Person {
  id: string;
  name: string;
  role: string;
  note: string;
}

const people: Person[] = [
  { id: "a", name: "Priya", role: "Manager", note: "internal-a" },
  { id: "b", name: "Ravi", role: "Technician", note: "internal-b" },
];

const onDisable = vi.fn();

const columns: Column<Person>[] = [
  { key: "name", header: "Name", title: true, cell: (p) => p.name, hint: (p) => `id ${p.id}` },
  { key: "role", header: "Role", cell: (p) => p.role },
  { key: "note", header: "Internal", hideNarrow: true, cell: (p) => p.note },
  {
    key: "act",
    header: "Actions",
    actions: true,
    cell: (p) => (
      <button type="button" onClick={() => onDisable(p.id)}>
        Disable {p.name}
      </button>
    ),
  },
];

const props = { caption: "People", columns, rows: people, rowKey: (p: Person) => p.id };

describe("DataTable wide layout", () => {
  it("renders a real table with column headers, row headers and the action in its own cell", async () => {
    render(<DataTable {...props} narrow={false} />);
    const table = screen.getByRole("table", { name: "People" });
    expect(
      within(table)
        .getAllByRole("columnheader")
        .map((h) => h.textContent),
    ).toEqual(["Name", "Role", "Internal", "Actions"]);
    const rowheader = within(table).getByRole("rowheader", { name: "Priya" });
    expect(rowheader).toHaveAttribute("title", "id a");
    await userEvent.click(within(table).getByRole("button", { name: "Disable Ravi" }));
    expect(onDisable).toHaveBeenCalledWith("b");
  });

  it("shows a footer total as a table foot", () => {
    render(<DataTable {...props} narrow={false} footer={{ label: "Total", value: "₹10" }} />);
    const foot = screen.getByRole("table").querySelector("tfoot")!;
    expect(foot).toHaveTextContent("Total");
    expect(foot).toHaveTextContent("₹10");
  });
});

describe("DataTable narrow layout", () => {
  it("renders labelled cards instead of a table, with no table in the page", () => {
    render(<DataTable {...props} narrow />);
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    const list = screen.getByRole("list", { name: "People" });
    const cards = within(list).getAllByRole("listitem");
    expect(cards).toHaveLength(2);
    expect(within(cards[0]!).getByText("Priya")).toBeInTheDocument();
    expect(within(cards[0]!).getByText("Role")).toBeInTheDocument();
    expect(within(cards[0]!).getByText("Manager")).toBeInTheDocument();
  });

  it("drops columns marked hideNarrow and keeps the row action", async () => {
    render(<DataTable {...props} narrow />);
    expect(screen.queryByText("Internal")).not.toBeInTheDocument();
    expect(screen.queryByText("internal-a")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Disable Priya" }));
    expect(onDisable).toHaveBeenCalledWith("a");
  });

  it("shows a footer total as a line under the cards", () => {
    render(<DataTable {...props} narrow footer={{ label: "Total", value: "₹10" }} />);
    expect(screen.getByText("Total")).toBeInTheDocument();
    expect(screen.getByText("₹10")).toBeInTheDocument();
  });
});

describe("breakpoint", () => {
  function stubMatchMedia(matches: boolean) {
    const listeners: (() => void)[] = [];
    const query = {
      matches,
      addEventListener: (_: string, fn: () => void) => listeners.push(fn),
      removeEventListener: vi.fn(),
    };
    vi.stubGlobal(
      "matchMedia",
      vi.fn(() => query),
    );
    return {
      flip(next: boolean) {
        query.matches = next;
        listeners.forEach((fn) => fn());
      },
    };
  }

  function Probe() {
    return <p>{useNarrow() ? "narrow" : "wide"}</p>;
  }

  it("switches at 640 px", () => {
    expect(NARROW_PX).toBe(640);
    expect(narrowQuery).toBe("(max-width: 639px)");
  });

  it("is wide when matchMedia is missing", () => {
    vi.stubGlobal("matchMedia", undefined);
    render(<Probe />);
    expect(screen.getByText("wide")).toBeInTheDocument();
  });

  it("picks the layout from the media query and follows it when the window changes", async () => {
    const media = stubMatchMedia(true);
    render(<DataTable {...props} />);
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    media.flip(false);
    expect(await screen.findByRole("table", { name: "People" })).toBeInTheDocument();
  });
});
