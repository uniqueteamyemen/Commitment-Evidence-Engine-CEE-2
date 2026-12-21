import { FormEvent, useEffect, useState } from "react";

type ProfileDescriptor = {
  profile_id: string;
  version: string;
  name?: string;
  lifecycle: string;
  production_runner_available: boolean;
  production_runner_reason?: string | null;
};

type ProfilesResponse = { profiles: ProfileDescriptor[] };

type EvidenceItem = {
  evidence_id: string;
  review_state: string;
  source_id?: string | null;
  locator?: Record<string, unknown>;
};

type EvidencePage = { total: number; results: EvidenceItem[] };

type NormalizationItem = {
  normalization_id: string;
  evidence_id: string;
  value_path: string;
  value_type: string;
  normalizer_id: string;
};

type NormalizationPage = { results: NormalizationItem[] };

type RunCreated = {
  run_id: string;
  result_id?: string;
  manifest: {
    profile_id?: string;
    profile_version?: string;
    ruleset_version?: string;
    manifest_sha256?: string;
    profile_input_sha256?: string;
    [key: string]: unknown;
  };
  result: {
    output_sha256?: string;
    run_status?: string;
    result_payload?: Record<string, unknown>;
    warnings?: string[];
    limitations?: string[];
    evidence_ids?: string[];
    [key: string]: unknown;
  };
};

type ExportBundle = {
  package_sha256: string;
  report_markdown: string;
  source?: Record<string, string>;
};

type ReplayResponse = {
  comparison: { identical: boolean; reason: string; differences: unknown[] };
  replayed_output_sha256?: string;
  original_output_sha256?: string;
};

type Props = { caseId: string; readOnly?: boolean };

const fieldClass =
  "w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100 disabled:bg-slate-100";
const actionClass =
  "rounded-lg bg-indigo-700 px-3 py-2 text-sm font-semibold text-white hover:bg-indigo-600 disabled:cursor-not-allowed disabled:opacity-50";
const secondaryClass =
  "rounded-lg border border-slate-300 px-3 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50";

async function readApi<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") message = body.detail;
    } catch {
      // Keep the status-based message.
    }
    throw new Error(message);
  }
  return response.json() as Promise<T>;
}

function asText(value: unknown): string {
  if (value === null || value === undefined) return "—";
  return typeof value === "string" ? value : JSON.stringify(value);
}

export default function ProfileWorkspace({ caseId, readOnly = false }: Props) {
  const [profiles, setProfiles] = useState<ProfileDescriptor[]>([]);
  const [profileId, setProfileId] = useState("");
  const [evidence, setEvidence] = useState<EvidenceItem[]>([]);
  const [normalizations, setNormalizations] = useState<NormalizationItem[]>([]);
  const [selectedNormalizations, setSelectedNormalizations] = useState<string[]>([]);
  const [commitmentJson, setCommitmentJson] = useState("{}");
  const [inputIds, setInputIds] = useState("");
  const [claimEvidenceId, setClaimEvidenceId] = useState("");
  const [sourceEvidenceId, setSourceEvidenceId] = useState("");
  const [asOf, setAsOf] = useState(() => new Date().toISOString());
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [run, setRun] = useState<RunCreated | null>(null);
  const [exportData, setExportData] = useState<ExportBundle | null>(null);
  const [replayData, setReplayData] = useState<ReplayResponse | null>(null);

  const selectedProfile = profiles.find((item) => item.profile_id === profileId);
  const acceptedEvidence = evidence.filter((item) => item.review_state === "accepted");

  async function loadCase(caseKey: string) {
    setLoading(true);
    setError("");
    try {
      const profilesResponse = await fetch("/api/profiles");
      const profileData = await readApi<ProfilesResponse>(profilesResponse);
      const available = profileData.profiles.filter((item) => item.production_runner_available);
      setProfiles(profileData.profiles);
      setProfileId((current) => {
        if (available.some((item) => item.profile_id === current)) return current;
        return available[0]?.profile_id ?? "";
      });

      const evidenceResponse = await fetch(
        `/api/cases/${encodeURIComponent(caseKey)}/evidence?limit=100&offset=0`,
      );
      const evidenceData = await readApi<EvidencePage>(evidenceResponse);
      setEvidence(evidenceData.results);
      setClaimEvidenceId((current) => {
        if (evidenceData.results.some((item) => item.evidence_id === current)) return current;
        return evidenceData.results.find((item) => item.review_state === "accepted")?.evidence_id ?? "";
      });
      setSourceEvidenceId((current) => {
        if (evidenceData.results.some((item) => item.evidence_id === current)) return current;
        const accepted = evidenceData.results.filter((item) => item.review_state === "accepted");
        return accepted.find((item) => item.evidence_id !== claimEvidenceId)?.evidence_id ?? "";
      });

      const normalizationResults = await Promise.all(
        evidenceData.results.map(async (item) => {
          try {
            const response = await fetch(
              `/api/cases/${encodeURIComponent(caseKey)}/evidence/${encodeURIComponent(item.evidence_id)}/normalizations?limit=100&offset=0`,
            );
            const data = await readApi<NormalizationPage>(response);
            return data.results;
          } catch {
            return [];
          }
        }),
      );
      setNormalizations(normalizationResults.flat());
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load profile-workspace data.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    setRun(null);
    setExportData(null);
    setReplayData(null);
    setNotice("");
    setError("");
    setEvidence([]);
    setNormalizations([]);
    setSelectedNormalizations([]);
    setClaimEvidenceId("");
    setSourceEvidenceId("");
    if (caseId) void loadCase(caseId);
    // Reload when the selected case changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [caseId]);

  async function runProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!caseId || !selectedProfile || readOnly) return;
    setBusy(true);
    setError("");
    setNotice("");
    setRun(null);
    setExportData(null);
    setReplayData(null);
    try {
      let profileInput: Record<string, unknown>;
      if (selectedProfile.profile_id === "research.claim_source_review") {
        if (!claimEvidenceId || !sourceEvidenceId) {
          throw new Error("اختر دليل الادعاء ودليل المصدر أولاً.");
        }
        profileInput = {
          claim_evidence_id: claimEvidenceId,
          source_evidence_id: sourceEvidenceId,
        };
      } else {
        let commitment: unknown;
        try {
          commitment = JSON.parse(commitmentJson);
        } catch {
          throw new Error("commitment JSON غير صالح.");
        }
        if (!commitment || typeof commitment !== "object" || Array.isArray(commitment)) {
          throw new Error("commitment يجب أن يكون كائن JSON.");
        }
        profileInput = {
          commitment,
          normalization_ids: selectedNormalizations,
          input_ids: inputIds.split(",").map((item) => item.trim()).filter(Boolean),
        };
      }
      const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/profile-runs`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          profile_id: selectedProfile.profile_id,
          profile_version: selectedProfile.version,
          as_of: asOf.trim(),
          input: profileInput,
        }),
      });
      const created = await readApi<RunCreated>(response);
      setRun(created);
      setNotice(`تم تشغيل البروفايل: ${created.run_id}`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "تعذر تشغيل البروفايل.");
    } finally {
      setBusy(false);
    }
  }

  async function exportRun() {
    if (!caseId || !run) return;
    setBusy(true);
    setError("");
    try {
      const response = await fetch(
        `/api/cases/${encodeURIComponent(caseId)}/runs/${encodeURIComponent(run.run_id)}/export`,
      );
      setExportData(await readApi<ExportBundle>(response));
      setNotice("تم توليد حزمة التصدير.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "تعذر التصدير.");
    } finally {
      setBusy(false);
    }
  }

  async function replayRun() {
    if (!caseId || !run) return;
    setBusy(true);
    setError("");
    try {
      const response = await fetch(
        `/api/cases/${encodeURIComponent(caseId)}/runs/${encodeURIComponent(run.run_id)}/replay`,
        { method: "POST" },
      );
      setReplayData(await readApi<ReplayResponse>(response));
      setNotice("تمت إعادة التقييم.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "تعذرت إعادة التقييم.");
    } finally {
      setBusy(false);
    }
  }

  const payload = run?.result.result_payload ?? {};
  const resultSummary = asText(
    payload.primary_status ?? payload.match_status ?? run?.result.run_status,
  );

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="border-b border-slate-200 pb-4">
        <h2 className="text-xl font-semibold text-slate-950">تشغيل البروفايل والنتيجة</h2>
        <p className="mt-1 text-sm leading-6 text-slate-600">
          اختر بروفايلاً مسجلاً، أدخل مدخلاته، ثم شغّله واعرض النتيجة وصدّرها وأعد تقييمها.
        </p>
      </div>

      {error && (
        <div role="alert" className="mt-4 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </div>
      )}
      {notice && (
        <div role="status" className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
          {notice}
        </div>
      )}
      {readOnly && (
        <p className="mt-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          دورك للقراءة فقط؛ لا يمكنك تشغيل بروفايل جديد.
        </p>
      )}
      {!caseId && <p className="mt-4 text-sm text-slate-600">اختر حالة أولاً.</p>}

      {caseId && (
        <form onSubmit={runProfile} className="mt-4 grid gap-4">
          <div className="grid gap-4 md:grid-cols-2">
            <label className="flex flex-col gap-1.5 text-sm font-medium text-slate-700">
              البروفايل
              <select
                className={fieldClass}
                value={profileId}
                onChange={(event) => {
                  setProfileId(event.target.value);
                  setRun(null);
                  setExportData(null);
                  setReplayData(null);
                }}
              >
                <option value="">اختر بروفايلاً...</option>
                {profiles
                  .filter((item) => item.production_runner_available)
                  .map((item) => (
                    <option key={item.profile_id} value={item.profile_id}>
                      {item.profile_id} · {item.version}
                    </option>
                  ))}
              </select>
            </label>
            <label className="flex flex-col gap-1.5 text-sm font-medium text-slate-700">
              as_of (ISO 8601)
              <input
                className={fieldClass}
                value={asOf}
                onChange={(event) => setAsOf(event.target.value)}
              />
            </label>
          </div>

          {selectedProfile?.profile_id === "research.claim_source_review" && (
            <div className="grid gap-4 md:grid-cols-2">
              <label className="flex flex-col gap-1.5 text-sm font-medium text-slate-700">
                دليل الادعاء (مقبول)
                <select
                  className={fieldClass}
                  value={claimEvidenceId}
                  onChange={(event) => setClaimEvidenceId(event.target.value)}
                >
                  <option value="">اختر دليل الادعاء...</option>
                  {acceptedEvidence.map((item) => (
                    <option key={item.evidence_id} value={item.evidence_id}>
                      {item.evidence_id}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex flex-col gap-1.5 text-sm font-medium text-slate-700">
                دليل المصدر (مقبول)
                <select
                  className={fieldClass}
                  value={sourceEvidenceId}
                  onChange={(event) => setSourceEvidenceId(event.target.value)}
                >
                  <option value="">اختر دليل المصدر...</option>
                  {acceptedEvidence.map((item) => (
                    <option key={item.evidence_id} value={item.evidence_id}>
                      {item.evidence_id}
                    </option>
                  ))}
                </select>
              </label>
              {acceptedEvidence.length < 2 && (
                <p className="text-sm text-amber-800 md:col-span-2">
                  تحتاج إلى دليلين مقبولين على الأقل في الحالة. اعتمد الأدلة من مساحة الأدلة أولاً.
                </p>
              )}
            </div>
          )}

          {selectedProfile?.profile_id === "commitment.quantity_threshold" && (
            <div className="grid gap-4">
              <label className="flex flex-col gap-1.5 text-sm font-medium text-slate-700">
                commitment JSON (المُختوم)
                <textarea
                  className={`${fieldClass} min-h-40 font-mono text-xs`}
                  value={commitmentJson}
                  spellCheck={false}
                  onChange={(event) => setCommitmentJson(event.target.value)}
                />
              </label>
              <div className="grid gap-4 md:grid-cols-2">
                <label className="flex flex-col gap-1.5 text-sm font-medium text-slate-700">
                  معرّفات التطبيع (اختر واحداً أو أكثر)
                  <select
                    multiple
                    className={`${fieldClass} min-h-28`}
                    value={selectedNormalizations}
                    onChange={(event) => {
                      setSelectedNormalizations(
                        Array.from(event.target.selectedOptions).map((option) => option.value),
                      );
                    }}
                  >
                    {normalizations.map((item) => (
                      <option key={item.normalization_id} value={item.normalization_id}>
                        {item.normalization_id} · {item.value_path} · {item.value_type}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="flex flex-col gap-1.5 text-sm font-medium text-slate-700">
                  input_ids (اختياري، مفصولة بفواصل)
                  <input
                    className={fieldClass}
                    value={inputIds}
                    placeholder="input-..., input-..."
                    onChange={(event) => setInputIds(event.target.value)}
                  />
                </label>
              </div>
            </div>
          )}

          {selectedProfile && selectedProfile.production_runner_reason && (
            <p className="text-sm text-amber-800">{selectedProfile.production_runner_reason}</p>
          )}

          <div className="flex flex-wrap items-center gap-3 border-t border-slate-200 pt-4">
            <button
              type="submit"
              className={actionClass}
              disabled={busy || loading || readOnly || !selectedProfile?.production_runner_available}
            >
              {busy ? "جارٍ التشغيل…" : "تشغيل البروفايل"}
            </button>
            <span className="text-xs text-slate-500">
              {loading ? "loading…" : `${profiles.filter((item) => item.production_runner_available).length} بروفايلات متاحة`}
            </span>
          </div>
        </form>
      )}

      {run && (
        <div className="mt-5 border-t border-slate-200 pt-4">
          <h3 className="text-sm font-semibold text-slate-900">النتيجة المحفوظة</h3>
          <dl className="mt-2 grid gap-1 text-sm text-slate-700">
            <div><dt className="inline font-semibold">run_id: </dt><dd className="inline break-all font-mono">{run.run_id}</dd></div>
            <div><dt className="inline font-semibold">النتيجة: </dt><dd className="inline font-mono">{resultSummary}</dd></div>
            <div><dt className="inline font-semibold">manifest_sha256: </dt><dd className="inline break-all font-mono">{asText(run.manifest.manifest_sha256)}</dd></div>
            <div><dt className="inline font-semibold">profile_input_sha256: </dt><dd className="inline break-all font-mono">{asText(run.manifest.profile_input_sha256)}</dd></div>
            <div><dt className="inline font-semibold">output_sha256: </dt><dd className="inline break-all font-mono">{asText(run.result.output_sha256)}</dd></div>
            <div><dt className="inline font-semibold">ruleset_version: </dt><dd className="inline font-mono">{asText(run.manifest.ruleset_version)}</dd></div>
          </dl>
          <div className="mt-3 flex flex-wrap gap-3">
            <button type="button" className={secondaryClass} disabled={busy} onClick={() => { void exportRun(); }}>
              تصدير
            </button>
            <button type="button" className={secondaryClass} disabled={busy || readOnly} onClick={() => { void replayRun(); }}>
              إعادة التشغيل (Replay)
            </button>
          </div>
          <details className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-3">
            <summary className="cursor-pointer text-sm font-semibold text-slate-700">JSON النتيجة</summary>
            <pre className="mt-2 max-h-96 overflow-auto text-xs text-slate-600">{JSON.stringify(run.result, null, 2)}</pre>
          </details>

          {replayData && (
            <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm">
              <p className="font-semibold text-slate-900">
                Replay: {replayData.comparison.identical ? "متطابق" : "يوجد فرق"}
              </p>
              <p className="text-slate-600">{replayData.comparison.reason}</p>
              <p className="break-all font-mono text-xs text-slate-500">
                replayed_output_sha256: {asText(replayData.replayed_output_sha256)}
              </p>
              {replayData.comparison.differences.length > 0 && (
                <pre className="mt-2 overflow-auto text-xs text-rose-700">
                  {JSON.stringify(replayData.comparison.differences, null, 2)}
                </pre>
              )}
            </div>
          )}

          {exportData && (
            <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm">
              <p className="font-semibold text-slate-900">حزمة التصدير</p>
              <p className="break-all font-mono text-xs text-slate-600">
                package_sha256: {exportData.package_sha256}
              </p>
              <details className="mt-2">
                <summary className="cursor-pointer font-semibold text-slate-700">التقرير البشري</summary>
                <pre className="mt-2 max-h-96 overflow-auto whitespace-pre-wrap text-xs text-slate-700">
                  {exportData.report_markdown}
                </pre>
              </details>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
