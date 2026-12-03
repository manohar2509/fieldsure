import { describe, expect, it } from "vitest";
import { copyFor } from "./copy";
import { managerReason, techReason } from "./reasons";

describe("approval reasons", () => {
  const en = copyFor("en");
  const hi = copyFor("hi-en");

  it("maps each known code to fixed technician wording and ignores the rest", () => {
    expect(techReason(en, "REPEAT_REPAIR")).toBe("This part was replaced recently.");
    expect(techReason(en, "TECH_CAP_EXCEEDED")).toBe("The charge is more than your limit.");
    expect(techReason(hi, "CLIENT_CAP_EXCEEDED")).toBe("Charge client ki limit se zyada hai.");
    expect(techReason(en, "INSUFFICIENT_STOCK")).toBeNull();
  });

  it("maps each known code for the manager with the technician's name", () => {
    expect(managerReason(en, { code: "TECH_CAP_EXCEEDED", message: "x" }, "Ravi")).toBe(
      "The charge is more than Ravi's limit",
    );
    expect(managerReason(en, { code: "REPEAT_REPAIR", message: "x" }, "Ravi")).toBe(
      "This part was replaced recently",
    );
  });

  it("falls back to the server's rule message for an unknown or missing code", () => {
    expect(managerReason(en, { code: "INSUFFICIENT_STOCK", message: "No stock" }, "Ravi")).toBe(
      "No stock",
    );
    expect(managerReason(en, { message: "Plain" }, "Ravi")).toBe("Plain");
  });
});
