"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Upload, Loader2, CornerDownLeft, AlertTriangle } from "lucide-react";
import { BarField, type Bar } from "./BarField";

const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8030/api/v1";

interface ColumnProfile {
  name: string;
  dtype: string;
  null_pct: number;
  unique_count: number;
  min: number | null;
  max: number | null;
  mean: number | null;
}

interface Profile {
  row_count: number;
  column_count: number;
  columns: ColumnProfile[];
  warnings: string[];
}

interface Answer {
  question: string;
  answer: string;
  method: string;
  rows: Record<string, string | number>[];
  scalar: number | null;
  chart: { x: (string | number)[]; y: number[]; x_label: string; y_label: string } | null;
}

const DTYPE_TONE: Record<string, string> = {
  numeric: "var(--signal)",
  categorical: "#7BA7F5",
  datetime: "#6FD8C3",
  boolean: "#C79BF0",
  text: "var(--dim)",
};

export default function Home() {
  const [datasetId, setDatasetId] = useState<string | null>(null);
  const [filename, setFilename] = useState<string | null>(null);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [askError, setAskError] = useState<string | null>(null);

  const fileInput = useRef<HTMLInputElement>(null);

  const loadProfile = useCallback(async (id: string) => {
    const res = await fetch(`${API}/datasets/${id}/profile`);
    if (res.ok) setProfile(await res.json());
  }, []);

  // Reattach to a dataset already loaded in the API process.
  useEffect(() => {
    (async () => {
      try {
        const res = await fetch(`${API}/datasets`);
        if (!res.ok) return;
        const all = await res.json();
        if (all.length) {
          setDatasetId(all[0].id);
          setFilename(all[0].filename);
          await loadProfile(all[0].id);
        }
      } catch {
        setError("The API is not answering. Start it on port 8030.");
      }
    })();
  }, [loadProfile]);

  async function upload(file: File) {
    setUploading(true);
    setError(null);
    setAnswer(null);
    setAskError(null);
    try {
      const form = new FormData();
      form.append("file", file);
      const res = await fetch(`${API}/datasets`, { method: "POST", body: form });
      const body = await res.json();
      if (!res.ok) throw new Error(body.detail || "Upload failed");
      setDatasetId(body.id);
      setFilename(body.filename);
      await loadProfile(body.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  }

  async function ask(q: string) {
    if (!datasetId || !q.trim()) return;
    setAsking(true);
    setAskError(null);
    try {
      const res = await fetch(`${API}/datasets/${datasetId}/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q }),
      });
      const body = await res.json();
      if (!res.ok) throw new Error(body.detail || "Could not answer that");
      setAnswer(body);
    } catch (e) {
      setAskError(e instanceof Error ? e.message : "Could not answer that");
      setAnswer(null);
    } finally {
      setAsking(false);
    }
  }

  const bars: Bar[] =
    answer?.chart?.x.map((label, i) => ({
      label: String(label),
      value: answer.chart!.y[i],
    })) ?? [];

  const suggestions = profile ? buildSuggestions(profile) : [];

  return (
    <div className="min-h-screen">
      <section className="border-b border-[var(--hairline)]">
        <div className="mx-auto max-w-[1180px] px-6 py-14 md:py-20">
          <h1 className="display max-w-[16ch] text-[40px] md:text-[58px]">
            Ask your spreadsheet a question.
          </h1>
          <p className="mt-6 max-w-[56ch] text-[15px] leading-relaxed text-[var(--dim)]">
            Your question picks the operation. Pandas computes the number. You are shown
            exactly what was run, so you can check the arithmetic instead of trusting it.
          </p>

          <div className="mt-8 flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => fileInput.current?.click()}
              disabled={uploading}
              className="inline-flex items-center gap-2 rounded-[6px] px-4 py-2.5 text-[13.5px] font-medium transition-opacity disabled:opacity-40"
              style={{ background: "var(--signal)", color: "#2A1A05" }}
            >
              {uploading ? <Loader2 size={15} className="animate-spin" /> : <Upload size={15} />}
              {uploading ? "Reading…" : datasetId ? "Load another CSV" : "Load a CSV"}
            </button>
            {filename && profile && (
              <span className="text-[12.5px] text-[var(--dim)]">
                <span className="text-[var(--text)]">{filename}</span> ·{" "}
                <span className="readout">{profile.row_count.toLocaleString()}</span> rows ·{" "}
                <span className="readout">{profile.column_count}</span> columns
              </span>
            )}
            <input
              ref={fileInput}
              type="file"
              accept=".csv,.tsv,.txt"
              className="sr-only"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void upload(f);
                e.target.value = "";
              }}
            />
          </div>

          {error && (
            <p className="mt-5 max-w-[56ch] rounded-[6px] border border-[var(--bad)] bg-[#1D1012] px-3.5 py-2.5 text-[13px] text-[var(--bad)]">
              {error}
            </p>
          )}
        </div>
      </section>

      {profile && (
        <>
          {profile.warnings.length > 0 && (
            <section className="border-b border-[var(--hairline)]">
              <div className="mx-auto max-w-[1180px] px-6 py-5">
                <ul className="space-y-1.5">
                  {profile.warnings.map((w) => (
                    <li
                      key={w}
                      className="flex items-start gap-2.5 text-[13px]"
                      style={{ color: "var(--warn)" }}
                    >
                      <AlertTriangle size={14} className="mt-[2px] shrink-0" />
                      {w}
                    </li>
                  ))}
                </ul>
              </div>
            </section>
          )}

          <section className="border-b border-[var(--hairline)]">
            <div className="mx-auto max-w-[1180px] px-6 py-10">
              <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
                <div>
                  <label htmlFor="q" className="mb-2.5 block text-[13px] text-[var(--dim)]">
                    Your question
                  </label>
                  <div className="flex gap-2">
                    <input
                      id="q"
                      value={question}
                      onChange={(e) => setQuestion(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") void ask(question);
                      }}
                      placeholder="total revenue by region"
                      className="min-w-0 flex-1 rounded-[6px] border border-[var(--hairline)] bg-[var(--panel)] px-3.5 py-2.5 text-[14px] text-[var(--text)] placeholder:text-[var(--dim)]"
                    />
                    <button
                      type="button"
                      aria-label="Ask"
                      onClick={() => void ask(question)}
                      disabled={asking || !question.trim()}
                      className="inline-flex items-center gap-2 rounded-[6px] px-4 text-[13.5px] font-medium transition-opacity disabled:opacity-40"
                      style={{ background: "var(--signal)", color: "#2A1A05" }}
                    >
                      {asking ? (
                        <Loader2 size={15} className="animate-spin" />
                      ) : (
                        <CornerDownLeft size={15} />
                      )}
                    </button>
                  </div>

                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {suggestions.map((s) => (
                      <button
                        key={s}
                        type="button"
                        onClick={() => {
                          setQuestion(s);
                          void ask(s);
                        }}
                        className="rounded-[5px] border border-[var(--hairline)] bg-[var(--panel)] px-2.5 py-[5px] text-[12px] text-[var(--dim)] transition-colors hover:text-[var(--text)]"
                      >
                        {s}
                      </button>
                    ))}
                  </div>

                  {askError && (
                    <p
                      className="mt-4 rounded-[6px] border px-3.5 py-2.5 text-[13px]"
                      style={{
                        borderColor: "rgba(230,184,77,0.3)",
                        background: "rgba(230,184,77,0.06)",
                        color: "var(--warn)",
                      }}
                    >
                      {askError}
                    </p>
                  )}

                  {answer && (
                    <div className="mt-6">
                      <p className="display text-[21px] leading-snug">{answer.answer}</p>
                      <p className="mt-3 rounded-[6px] border border-[var(--hairline)] bg-[var(--panel)] px-3.5 py-2.5 text-[12.5px] leading-relaxed text-[var(--dim)]">
                        {answer.method}
                      </p>
                    </div>
                  )}
                </div>

                {/* The result, as geometry */}
                <div className="relative min-h-[300px] rounded-[7px] border border-[var(--hairline)] bg-[var(--panel)]">
                  {bars.length > 0 ? (
                    <>
                      <BarField bars={bars} />
                      <div className="pointer-events-none absolute inset-x-0 bottom-0 flex justify-between px-5 pb-3 text-[11px] text-[var(--dim)]">
                        <span>{answer?.chart?.x_label}</span>
                        <span>{answer?.chart?.y_label}</span>
                      </div>
                    </>
                  ) : (
                    <p className="flex h-full min-h-[300px] items-center justify-center px-8 text-center text-[13px] text-[var(--dim)]">
                      Ask something and the computed rows appear here.
                    </p>
                  )}
                </div>
              </div>

              {answer && answer.rows.length > 0 && (
                <div className="mt-8 overflow-x-auto rounded-[7px] border border-[var(--hairline)]">
                  <table className="w-full border-collapse text-[13px]">
                    <thead>
                      <tr className="bg-[var(--panel-hi)]">
                        {Object.keys(answer.rows[0]).map((h) => (
                          <th
                            key={h}
                            className="px-4 py-2.5 text-left font-medium text-[var(--dim)]"
                          >
                            {h.replace(/_/g, " ")}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {answer.rows.map((row, i) => (
                        <tr key={i} className="border-t border-[var(--hairline)] bg-[var(--panel)]">
                          {Object.values(row).map((v, j) => (
                            <td
                              key={j}
                              className={`px-4 py-2.5 ${typeof v === "number" ? "readout" : ""}`}
                            >
                              {typeof v === "number" ? v.toLocaleString() : String(v)}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </section>

          <section>
            <div className="mx-auto max-w-[1180px] px-6 py-10">
              <h2 className="display mb-4 text-[21px]">What is in the file</h2>
              <div className="overflow-x-auto rounded-[7px] border border-[var(--hairline)]">
                <table className="w-full border-collapse text-[13px]">
                  <thead>
                    <tr className="bg-[var(--panel-hi)]">
                      {["Column", "Kind", "Empty", "Distinct", "Range"].map((h) => (
                        <th
                          key={h}
                          className="px-4 py-2.5 text-left font-medium text-[var(--dim)]"
                        >
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {profile.columns.map((c) => (
                      <tr key={c.name} className="border-t border-[var(--hairline)] bg-[var(--panel)]">
                        <td className="px-4 py-2.5">{c.name}</td>
                        <td
                          className="px-4 py-2.5"
                          style={{ color: DTYPE_TONE[c.dtype] ?? "var(--dim)" }}
                        >
                          {c.dtype}
                        </td>
                        <td className="readout px-4 py-2.5 text-[var(--dim)]">{c.null_pct}%</td>
                        <td className="readout px-4 py-2.5 text-[var(--dim)]">
                          {c.unique_count.toLocaleString()}
                        </td>
                        <td className="readout px-4 py-2.5 text-[var(--dim)]">
                          {c.min !== null && c.max !== null
                            ? `${c.min.toLocaleString()} to ${c.max.toLocaleString()}`
                            : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </section>
        </>
      )}
    </div>
  );
}

/** Questions this particular file can actually answer, built from its own columns. */
function buildSuggestions(profile: Profile): string[] {
  const numeric = profile.columns.filter((c) => c.dtype === "numeric").map((c) => c.name);
  const groups = profile.columns.filter((c) => c.dtype === "categorical").map((c) => c.name);
  const out: string[] = [];

  if (numeric[0] && groups[0]) out.push(`total ${numeric[0]} by ${groups[0]}`);
  if (numeric[1] && groups[1]) out.push(`average ${numeric[1]} by ${groups[1]}`);
  if (groups[0]) out.push(`how many rows by ${groups[0]}`);
  if (numeric[0] && groups[0]) out.push(`lowest ${numeric[0]} by ${groups[0]}`);

  return out.slice(0, 4);
}
