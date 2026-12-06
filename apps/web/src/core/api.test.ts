import { describe, expect, it, vi } from "vitest";
import { ApiError, createApi } from "./api";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

describe("createApi", () => {
  it("posts approval with the displayed hash and version, never identity fields", async () => {
    const fetchFn = vi.fn().mockResolvedValue(json({ ok: true }));
    await createApi("tok", fetchFn).decideApproval("D/1", {
      version: 5,
      hash: "current",
      decision: "approved",
    });
    expect(fetchFn).toHaveBeenCalledWith("/v1/drafts/D%2F1/approve", {
      method: "POST",
      body: JSON.stringify({ version: 5, hash: "current", decision: "approved" }),
      headers: { Authorization: "Bearer tok", "Content-Type": "application/json" },
    });
  });

  it("preserves expired confirmation refusals rather than reporting success", async () => {
    const fetchFn = vi
      .fn()
      .mockResolvedValue(
        json({ ok: false, code: "CONFIRMATION_EXPIRED", message: "Request a new read-back" }, 409),
      );
    await expect(
      createApi("tok", fetchFn).confirm("D-1", { version: 5, hash: "current" }),
    ).rejects.toMatchObject({ code: "CONFIRMATION_EXPIRED", status: 409 });
  });

  it("sends the token in the Authorization header, never in the URL", async () => {
    const fetchFn = vi.fn().mockResolvedValue(json([]));
    await createApi("tok", fetchFn).listJobs();
    expect(fetchFn).toHaveBeenCalledWith("/v1/jobs", { headers: { Authorization: "Bearer tok" } });
  });

  it("raises the Core error code from a 404 body", async () => {
    const fetchFn = vi
      .fn()
      .mockResolvedValue(json({ ok: false, code: "NOT_ASSIGNED", message: "No such job" }, 404));
    await expect(createApi("t", fetchFn).getJob("WO-1")).rejects.toMatchObject({
      status: 404,
      code: "NOT_ASSIGNED",
    });
  });

  it("falls back to the FastAPI detail text", async () => {
    const fetchFn = vi.fn().mockResolvedValue(json({ detail: "Invalid or expired token" }, 401));
    const error = await createApi("t", fetchFn)
      .getDraft("D-1")
      .catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 401, code: null, message: "Invalid or expired token" });
  });

  it("reads the code and message from an object detail, never '[object Object]'", async () => {
    const detail = { ok: false, code: "STOCK_UNAVAILABLE", message: "The stock system is down" };
    const fetchFn = vi.fn().mockResolvedValue(json({ detail }, 503));
    const error = await createApi("t", fetchFn)
      .getJob("WO-1")
      .catch((e: unknown) => e);
    expect(error).toMatchObject({
      status: 503,
      code: "STOCK_UNAVAILABLE",
      message: "The stock system is down",
    });
  });

  it("joins the messages of a list detail and falls back to the status text", async () => {
    const list = vi.fn().mockResolvedValue(json({ detail: [{ msg: "Field required" }] }, 422));
    await expect(createApi("t", list).getJob("WO-1")).rejects.toMatchObject({
      message: "Field required",
    });
    const odd = vi.fn().mockResolvedValue(json({ detail: { nope: 1 } }, 500));
    const error = (await createApi("t", odd)
      .getJob("WO-1")
      .catch((e: unknown) => e)) as Error;
    expect(error.message).not.toContain("[object");
  });
});

it("resends an invite for the existing user with an authenticated POST", async () => {
  const fetchFn = vi
    .fn()
    .mockResolvedValue(
      json({ user_id: "U/1", invite_email_sent: true, invite_email_status: "accepted" }),
    );
  const result = await createApi("tok", fetchFn).resendInvite!("U/1");
  expect(fetchFn).toHaveBeenCalledWith(
    "/v1/admin/users/U%2F1/resend-invite",
    expect.objectContaining({
      method: "POST",
      headers: expect.objectContaining({ Authorization: "Bearer tok" }),
      body: "{}",
    }),
  );
  expect(result.invite_email_status).toBe("accepted");
});

describe("collectParts", () => {
  it("posts only the job version, never a quantity or a warehouse", async () => {
    const fetchFn = vi.fn().mockResolvedValue(json({ ok: true, replayed: false, lines: [] }));
    await createApi("tok", fetchFn).collectParts!("WO/1", 3);
    expect(fetchFn).toHaveBeenCalledWith("/v1/jobs/WO%2F1/pickup", {
      method: "POST",
      body: JSON.stringify({ expected_work_order_version: 3 }),
      headers: { Authorization: "Bearer tok", "Content-Type": "application/json" },
    });
  });
});
