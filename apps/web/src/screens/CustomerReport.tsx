import { useEffect, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { ApiError, fetchCustomerReport, type CustomerReport as Report } from "../core/api";
import { asLang, copyFor } from "../core/copy";
import { formatStamp } from "../core/jobInfo";
import { ReportBody } from "../components/report/ReportBody";

// The page behind the customer link. No login, read only. `?lang=hi-en` or `te-en` picks the
// words; the default is English. Everything shown comes from the server's customer view.
export function CustomerReport() {
  const { token = "" } = useParams();
  const [search] = useSearchParams();
  const copy = copyFor(asLang(search.get("lang")));
  const [report, setReport] = useState<Report | null>(null);
  const [problem, setProblem] = useState<"gone" | "missing" | null>(null);

  useEffect(() => {
    let alive = true;
    fetchCustomerReport(token)
      .then((data) => alive && setReport(data))
      .catch((err) => {
        if (alive) setProblem(err instanceof ApiError && err.status === 410 ? "gone" : "missing");
      });
    return () => {
      alive = false;
    };
  }, [token]);

  const r = copy.report;
  return (
    <main className="report-print customer-report">
      <h1>{r.customerTitle}</h1>
      {problem && <p role="alert">{problem === "gone" ? r.customerGone : r.customerMissing}</p>}
      {!report && !problem && <p aria-busy="true">{r.loading}</p>}
      {report && (
        <>
          <ReportBody doc={report} copy={copy} timeline={report.timeline} />
          <p className="muted">{r.customerExpires(formatStamp(report.expires_at) ?? "")}</p>
          <div className="no-print">
            <button type="button" onClick={() => window.print()}>
              {r.print}
            </button>{" "}
            <a href={`/v1/public/reports/${encodeURIComponent(token)}/pdf`}>{r.pdf}</a>
          </div>
        </>
      )}
    </main>
  );
}
