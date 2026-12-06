import type { DispatchWorkOrder, JobDetailFields } from "../../core/api";
import { fromLocalInput, toLocalInput } from "../../core/jobInfo";

// The job detail fields as an Ops form keeps them: all text, times as <input type="datetime-local">.
export interface JobDetailValues {
  symptom: string;
  siteName: string;
  siteAddress: string;
  contactName: string;
  contactPhone: string;
  scheduledFrom: string;
  scheduledTo: string;
}

export const emptyDetail: JobDetailValues = {
  symptom: "",
  siteName: "",
  siteAddress: "",
  contactName: "",
  contactPhone: "",
  scheduledFrom: "",
  scheduledTo: "",
};

export const detailFromJob = (w: DispatchWorkOrder): JobDetailValues => ({
  symptom: w.symptom ?? "",
  siteName: w.site_name ?? "",
  siteAddress: w.site_address ?? "",
  contactName: w.contact_name ?? "",
  contactPhone: w.contact_phone ?? "",
  scheduledFrom: toLocalInput(w.scheduled_from),
  scheduledTo: toLocalInput(w.scheduled_to),
});

const blank = (text: string): string | null => text.trim() || null;

export const detailPayload = (v: JobDetailValues): JobDetailFields => ({
  symptom: v.symptom.trim(),
  site_name: blank(v.siteName),
  site_address: blank(v.siteAddress),
  contact_name: blank(v.contactName),
  contact_phone: blank(v.contactPhone),
  scheduled_from: fromLocalInput(v.scheduledFrom),
  scheduled_to: fromLocalInput(v.scheduledTo),
});

// The same limits the server checks, so a mistake shows before the request. The server decides.
export function detailProblem(v: JobDetailValues): string | null {
  const symptom = v.symptom.trim();
  if (symptom.length < 5 || symptom.length > 500) return "The symptom needs 5 to 500 characters.";
  if (v.siteName.trim().length > 200) return "The site name is too long (200 characters at most).";
  if (v.siteAddress.trim().length > 400) {
    return "The site address is too long (400 characters at most).";
  }
  const phone = v.contactPhone.trim();
  if (phone && !/^\+?[0-9][0-9 -]{5,18}[0-9]$/.test(phone)) {
    return "The phone number may hold digits, spaces, plus and dash only (7 to 20 characters).";
  }
  if (v.scheduledFrom && v.scheduledTo && !(v.scheduledFrom < v.scheduledTo)) {
    return "The visit must start before it ends.";
  }
  return null;
}

export function JobDetailFieldsForm({
  value,
  onChange,
}: {
  value: JobDetailValues;
  onChange(next: JobDetailValues): void;
}) {
  const set = (key: keyof JobDetailValues) => (text: string) => onChange({ ...value, [key]: text });
  return (
    <>
      <label>
        Symptom
        <textarea
          aria-label="Job symptom"
          placeholder="What the customer reports"
          rows={3}
          maxLength={500}
          required
          value={value.symptom}
          onChange={(e) => set("symptom")(e.target.value)}
        />
      </label>
      <label>
        Site name
        <input
          aria-label="Job site name"
          maxLength={200}
          value={value.siteName}
          onChange={(e) => set("siteName")(e.target.value)}
        />
      </label>
      <label>
        Site address
        <input
          aria-label="Job site address"
          maxLength={400}
          value={value.siteAddress}
          onChange={(e) => set("siteAddress")(e.target.value)}
        />
      </label>
      <label>
        Contact name
        <input
          aria-label="Job contact name"
          maxLength={120}
          value={value.contactName}
          onChange={(e) => set("contactName")(e.target.value)}
        />
      </label>
      <label>
        Contact phone
        <input
          aria-label="Job contact phone"
          type="tel"
          inputMode="tel"
          placeholder="+91 555 010 0000"
          maxLength={20}
          value={value.contactPhone}
          onChange={(e) => set("contactPhone")(e.target.value)}
        />
      </label>
      <label>
        Visit from
        <input
          aria-label="Job visit from"
          type="datetime-local"
          value={value.scheduledFrom}
          onChange={(e) => set("scheduledFrom")(e.target.value)}
        />
      </label>
      <label>
        Visit to
        <input
          aria-label="Job visit to"
          type="datetime-local"
          value={value.scheduledTo}
          onChange={(e) => set("scheduledTo")(e.target.value)}
        />
      </label>
    </>
  );
}
