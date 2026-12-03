import { describe, expect, it, vi } from "vitest";
import { ApiError, createApi } from "./api";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

describe("createApi", () => {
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
});
