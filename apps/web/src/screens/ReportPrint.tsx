import { useParams } from "react-router-dom";
import { useCopy } from "../copy";
import { ReportBody } from "../components/report/ReportBody";
import { useResource } from "../hooks";
import { useServices } from "../services";

// The printable service report for staff: the same document as the customer link, plus the
// internal timeline is left out. "Print" uses the browser, which can also save a PDF.
export function ReportPrint() {
  const { workOrderId = "" } = useParams();
  const copy = useCopy();
  const api = useServices()?.api;
  const loaded = useResource(
    api?.getReport ? `print:${workOrderId}` : null,
    () => api!.getReport!(workOrderId),
    0,
  );
  const r = copy.report;
  return (
    <main className="report-print">
      <div className="report-actions no-print">
        <button type="button" onClick={() => window.history.back()}>
          {r.back}
        </button>
        <button type="button" onClick={() => window.print()} disabled={!loaded.data}>
          {r.print}
        </button>
      </div>
      <h1>{r.title}</h1>
      {loaded.error && !loaded.data && (
        <p className="error" role="alert">
          {r.error}
        </p>
      )}
      {!loaded.data && !loaded.error && <p aria-busy="true">{r.loading}</p>}
      {loaded.data && <ReportBody doc={loaded.data} copy={copy} />}
    </main>
  );
}
