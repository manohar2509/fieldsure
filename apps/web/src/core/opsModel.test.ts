import { describe, expect, it } from "vitest";
import type { DispatchWorkOrder } from "./api";
import { attentionItems, filterJobs, paginate } from "./opsModel";
import { opsDashboard } from "../test/fakes";

const wo = (over: Partial<DispatchWorkOrder>): DispatchWorkOrder => ({
  work_order_id: "WO-1",
  client_id: "CL-1",
  client_name: "Aurora Mall",
  serial_no: "VRF-02",
  equipment_model: "VRF",
  assigned_to: "T-17",
  assigned_to_name: "Ravi",
  status: "open",
  tech_cap_paise: 300000,
  version: 1,
  priority: "normal",
  notes: null,
  created_by: null,
  created_at: "2026-12-05T09:00:00Z",
  symptom: "Outdoor unit trips on high pressure",
  site_name: "East Block",
  site_address: "Plot 12, Madhapur",
  contact_name: "Anil Rao",
  contact_phone: "+91 555 010 4412",
  scheduled_from: null,
  scheduled_to: null,
  sla_due_at: "2026-12-05T09:00:00Z",
  details_version: 1,
  ...over,
});

describe("attentionItems", () => {
  const ops = () => opsDashboard().ops!;

  it("is empty when nothing is wrong", () => {
    const quiet = {
      ...ops(),
      erp: { ...ops().erp, failed: 0, failures: [] },
      erp_failed: 0,
      erp_stuck: 0,
      waiting_on_manager: { ...ops().waiting_on_manager, count: 0, oldest_seconds: null },
      stock_risk: [],
      pool: { count: 0, oldest_seconds: null },
    };
    expect(attentionItems(quiet)).toEqual([]);
  });

  it("leaves a short manager wait out, and counts it once it is over 15 minutes", () => {
    expect(attentionItems(ops()).map((i) => i.key)).not.toContain("waiting");
    const late = {
      ...ops(),
      waiting_on_manager: { ...ops().waiting_on_manager, oldest_seconds: 901 },
    };
    expect(attentionItems(late).map((i) => i.key)).toEqual(["erp", "waiting", "stock", "pool"]);
  });

  it("counts only stock that is out, not low", () => {
    const low = {
      ...ops(),
      stock_risk: [{ ...ops().stock_risk[0]!, status: "low" as const, available: 1 }],
    };
    expect(attentionItems(low).map((i) => i.key)).not.toContain("stock");
  });

  it("says 'and N more' past two parts", () => {
    const row = ops().stock_risk[0]!;
    const many = {
      ...ops(),
      stock_risk: [row, { ...row, part_id: "B", part_name: "Fan motor" }, { ...row, part_id: "C" }],
    };
    const stock = attentionItems(many).find((i) => i.key === "stock")!;
    expect(stock.title).toBe("3 parts are out of stock");
    expect(stock.detail).toContain("and 1 more");
  });
});

describe("filterJobs", () => {
  const jobs = [
    wo({ work_order_id: "WO-1" }),
    wo({
      work_order_id: "WO-2",
      status: "completed",
      assigned_to: "T-22",
      assigned_to_name: "Suresh",
    }),
    wo({ work_order_id: "WO-3", assigned_to: null, assigned_to_name: null }),
    wo({ work_order_id: "WO-4", status: "authorised", client_id: "CL-2", client_name: "Orion" }),
  ];
  const q = { filter: "active" as const, technician: "", client: "", text: "" };
  const ids = (rows: DispatchWorkOrder[]) => rows.map((r) => r.work_order_id);

  it("keeps pool jobs out of the table, and closed jobs out of Active", () => {
    expect(ids(filterJobs(jobs, q))).toEqual(["WO-1", "WO-4"]);
    expect(ids(filterJobs(jobs, { ...q, filter: "closed" }))).toEqual(["WO-2"]);
    expect(ids(filterJobs(jobs, { ...q, filter: "all" }))).toEqual(["WO-1", "WO-2", "WO-4"]);
  });

  it("filters by technician, client and words, and combines them", () => {
    const all = { ...q, filter: "all" as const };
    expect(ids(filterJobs(jobs, { ...all, technician: "T-22" }))).toEqual(["WO-2"]);
    expect(ids(filterJobs(jobs, { ...all, client: "CL-2" }))).toEqual(["WO-4"]);
    expect(ids(filterJobs(jobs, { ...all, text: " orion " }))).toEqual(["WO-4"]);
    expect(ids(filterJobs(jobs, { ...all, text: "suresh" }))).toEqual(["WO-2"]);
    expect(ids(filterJobs(jobs, { ...all, technician: "T-22", client: "CL-2" }))).toEqual([]);
  });
});

describe("paginate", () => {
  const rows = Array.from({ length: 52 }, (_, i) => i);

  it("slices a page and says where it is", () => {
    const page = paginate(rows, 2);
    expect(page).toMatchObject({ page: 2, pages: 3, from: 26, to: 50, total: 52 });
    expect(page.rows).toHaveLength(25);
  });

  it("holds the page inside the real range", () => {
    expect(paginate(rows, 99).page).toBe(3);
    expect(paginate(rows, 0).page).toBe(1);
    expect(paginate([], 4)).toMatchObject({ page: 1, pages: 1, from: 0, to: 0, total: 0 });
  });
});

describe("attentionItems for ERP deliveries (change request 33)", () => {
  const base = () => ({ ...opsDashboard().ops!, erp_failed: 0, erp_stuck: 0 });
  const row = (over = {}) => ({
    event_id: "E1",
    work_order_id: "WO-4526",
    seq: 1,
    kind: "authorise",
    status: "FAILED",
    attempts: 3,
    last_error: "Item not found",
    created_at: "2026-12-05T09:00:00Z",
    age_seconds: 600,
    blocked_after: 1,
    ...over,
  });

  it("adds a failed item that opens the job, and a stuck one", () => {
    const items = attentionItems({ ...base(), erp_failed: 2, erp_stuck: 1 }, [
      row(),
      row({ event_id: "E2", work_order_id: "WO-1", status: "PENDING" }),
    ]);
    const erp = items.filter((i) => i.key === "erp" || i.key === "erp-stuck");
    expect(erp.map((i) => i.title)).toEqual(["2 ERP deliveries failed", "1 ERP delivery is stuck"]);
    expect(erp[0]!.detail).toBe("WO-4526. Item not found");
    expect(erp[0]!.action).toEqual({ label: "Open the job", to: { job: "WO-4526" } });
    expect(erp[1]!.action?.to).toEqual({ job: "WO-1" });
  });

  it("shows nothing for ERP when both counts are zero", () => {
    expect(attentionItems(base(), [row()]).map((i) => i.key)).not.toContain("erp");
  });

  it("still shows the item, without a link, before the list has loaded", () => {
    const [item] = attentionItems({ ...base(), erp_failed: 1 });
    expect(item!.action).toBeNull();
    expect(item!.detail).toContain("Jobs tab");
  });
});
