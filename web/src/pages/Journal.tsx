import { useState } from "react";
import { Activity } from "./Activity";
import { Reports } from "./Reports";

type JournalTab = "activity" | "reports";

export function Journal() {
  const [tab, setTab] = useState<JournalTab>("activity");
  return (
    <div className="page journal-page">
      <div className="journal-bar">
        <div className="seg journal-seg" role="tablist" aria-label="Journal sections">
          <button
            type="button"
            role="tab"
            aria-selected={tab === "activity"}
            className={tab === "activity" ? "active" : ""}
            onClick={() => setTab("activity")}
          >
            Activity Stream
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === "reports"}
            className={tab === "reports" ? "active" : ""}
            onClick={() => setTab("reports")}
          >
            Digests &amp; Reports
          </button>
        </div>
      </div>
      {tab === "activity" ? <Activity /> : <Reports />}
    </div>
  );
}
