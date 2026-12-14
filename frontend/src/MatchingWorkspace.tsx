import { useEffect, useState } from "react";

type Side = "left" | "right";
type LocatorType = "csv_row" | "xlsx_cell" | "docx_table_cell" | "html_table_row" | "json_path";
type ValueType = "date" | "datetime" | "quantity" | "currency" | "identifier" | "party" | "event";

type Binding = {
  segment_kind: string;
  locator_match: Record<string, string | number>;
  value_selector: { path: Array<string | number> } | null;
};

type MatchField = {
  field_id: string;
  value_path: string;
  value_type: ValueType;
  normalizer_id: string;
  normalizer_version: string;
  source_binding: Record<Side, Binding>;
};

type MatchSpec = {
  schema_version: "cee.match-contract/1.0";
  template_id: "academic_thesis" | "legal_accountant" | "custom";
  record_grouping: Record<Side, LocatorType>;
  fields: MatchField[];
  matching: { mode: "all_exact"; cardinality: "one_to_one"; keys: string[] };
  display_fields: string[];
};

type TemplateItem = {
  template_id: MatchSpec["template_id"];
  name: string;
  description: string;
  limitations: string[];
  suggested_grouping_types: LocatorType[];
  spec: MatchSpec;
};

type ContractVersion = {
  contract_id: string;
  contract_version_id: string;
  version_number: number;
  parent_contract_version_id: string | null;
  name: string;
  template_id: MatchSpec["template_id"];
  lifecycle_state: "draft" | "approved";
  spec: MatchSpec;
  contract_sha256: string | null;
  approved_by: string | null;
  approved_at: string | null;
  is_matchable: boolean;
};

type InputItem = {
  input_id: string;
  kind: string;
  original_name: string | null;
  source_uri: string | null;
  state: string;
  failure_code: string | null;
  failure_detail: string | null;
  sha256: string | null;
  submitted_at: string;
};

type MatchingRun = {
  run_id: string;
  status: string;
  input_sha256: string;
  result_sha256: string;
  software_commit_sha: string;
  replay_command: string;
  created_at: string;
  result: {
    matching: {
      left_summary: Record<string, number>;
      right_summary: Record<string, number>;
      left_records: Array<Record<string, any>>;
      right_records: Array<Record<string, any>>;
    };
    [key: string]: any;
  };
};

const NORMALIZERS: Record<ValueType, string> = {
  date: "cee.date",
  datetime: "cee.datetime",
  quantity: "cee.quantity",
  currency: "cee.currency",
  identifier: "cee.identifier",
  party: "cee.party",
  event: "cee.event",
};

const VALUE_OPTIONS: Array<{ id: ValueType; label: string }> = [
  { id: "identifier", label: "معرّف / نص" },
  { id: "date", label: "تاريخ" },
  { id: "datetime", label: "تاريخ ووقت" },
  { id: "quantity", label: "كمية" },
  { id: "currency", label: "عملة" },
  { id: "party", label: "طرف" },
  { id: "event", label: "حدث" },
];

const LOCATOR_OPTIONS: Array<{ id: LocatorType; label: string }> = [
  { id: "csv_row", label: "صف CSV" },
  { id: "xlsx_cell", label: "خلية Excel" },
  { id: "docx_table_cell", label: "خلية جدول Word" },
  { id: "html_table_row", label: "صف جدول HTML" },
  { id: "json_path", label: "مسار JSON" },
];

const TEMPLATE_LABELS: Record<MatchSpec["template_id"], string> = {
  academic_thesis: "مطابقة سجلات الرسائل الجامعية — قالب توضيحي",
  legal_accountant: "مطابقة سجلات المحاسبين القانونيين — قالب توضيحي",
  custom: "عقد مخصص",
};

const INPUT_STATES = new Set(["acquired", "available", "completed"]);

async function readApi<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let message = "فشل الطلب (" + response.status + ")";
    try {
      const body = await response.json();
      if (typeof body.detail === "string") message = body.detail;
    } catch {
      // Retain the status-based message when the response is not JSON.
    }
    throw new Error(message);
  }
  return response.json() as Promise<T>;
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function locatorKind(locator: LocatorType): string {
  return {
    csv_row: "csv_row",
    xlsx_cell: "xlsx_cell",
    docx_table_cell: "docx_table_cell",
    html_table_row: "html_table_row",
    json_path: "json_value",
  }[locator];
}

function newBinding(locator: LocatorType, column = 0): Binding {
  if (locator === "csv_row") {
    return { segment_kind: "csv_row", locator_match: {}, value_selector: { path: [column] } };
  }
  if (locator === "html_table_row") {
    return { segment_kind: "html_table_row", locator_match: { table_selector: "table" }, value_selector: { path: [column] } };
  }
  if (locator === "xlsx_cell") {
    return { segment_kind: "xlsx_cell", locator_match: { column: column + 1 }, value_selector: null };
  }
  if (locator === "docx_table_cell") {
    return { segment_kind: "docx_table_cell", locator_match: { table: 1, column: column + 1 }, value_selector: null };
  }
  return { segment_kind: "json_value", locator_match: { json_path_pattern: "$[*].value" }, value_selector: null };
}

function defaultCustomSpec(): MatchSpec {
  const binding = newBinding("csv_row", 0);
  return {
    schema_version: "cee.match-contract/1.0",
    template_id: "custom",
    record_grouping: { left: "csv_row", right: "csv_row" },
    fields: [{
      field_id: "record_identifier",
      value_path: "record_identifier",
      value_type: "identifier",
      normalizer_id: NORMALIZERS.identifier,
      normalizer_version: "1.0.0",
      source_binding: { left: clone(binding), right: clone(binding) },
    }],
    matching: { mode: "all_exact", cardinality: "one_to_one", keys: ["record_identifier"] },
    display_fields: [],
  };
}

function initialLocalDateTime(): string {
  const local = new Date(Date.now() - new Date().getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 16);
}

function asOfIso(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) throw new Error("وقت القطع غير صالح.");
  return date.toISOString();
}

function localSpecErrors(spec: MatchSpec): string[] {
  const errors: string[] = [];
  if (!spec.fields.length) errors.push("يجب تعريف حقل واحد على الأقل.");
  if (spec.fields.length > 100) errors.push("الحد الأقصى 100 حقل.");
  const ids = spec.fields.map((field) => field.field_id.trim());
  const paths = spec.fields.map((field) => field.value_path.trim());
  if (ids.some((id) => !id)) errors.push("كل حقل يحتاج إلى معرّف ثابت.");
  if (new Set(ids).size !== ids.length) errors.push("معرّفات الحقول يجب أن تكون فريدة.");
  if (new Set(paths).size !== paths.length) errors.push("مسارات الحقول يجب أن تكون فريدة.");
  if (ids.some((id) => id.length > 80) || paths.some((path) => path.length > 512)) {
    errors.push("أحد معرّفات أو مسارات الحقول يتجاوز الحد المسموح.");
  }
  if (!spec.matching.keys.length) errors.push("حدد مفتاح مطابقة واحداً على الأقل.");
  if (spec.matching.keys.some((key) => !ids.includes(key))) errors.push("مفاتيح المطابقة يجب أن تشير إلى حقول موجودة.");
  if (spec.display_fields.some((field) => !ids.includes(field))) errors.push("حقول العرض يجب أن تشير إلى حقول موجودة.");
  return errors;
}

function bindingColumn(binding: Binding, locator: LocatorType): number {
  if (binding.value_selector?.path.length && typeof binding.value_selector.path[0] === "number") {
    return binding.value_selector.path[0] as number;
  }
  const column = binding.locator_match.column;
  return typeof column === "number" ? Math.max(0, column - 1) : 0;
}

type Props = { caseId: string };

export default function MatchingWorkspace({ caseId }: Props) {
  const [templates, setTemplates] = useState<TemplateItem[]>([]);
  const [inputs, setInputs] = useState<InputItem[]>([]);
  const [contracts, setContracts] = useState<ContractVersion[]>([]);
  const [versions, setVersions] = useState<ContractVersion[]>([]);
  const [selectedVersion, setSelectedVersion] = useState<ContractVersion | null>(null);
  const [spec, setSpec] = useState<MatchSpec | null>(null);
  const [contractName, setContractName] = useState("");
  const [templateId, setTemplateId] = useState<MatchSpec["template_id"]>("academic_thesis");
  const [leftInputIds, setLeftInputIds] = useState<string[]>([]);
  const [rightInputIds, setRightInputIds] = useState<string[]>([]);
  const [asOf, setAsOf] = useState(initialLocalDateTime);
  const [latestRun, setLatestRun] = useState<MatchingRun | null>(null);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [localErrors, setLocalErrors] = useState<string[]>([]);

  const casePath = "/api/cases/" + encodeURIComponent(caseId);
  const editable = !selectedVersion || selectedVersion.lifecycle_state === "draft";
  const chosenTemplate = templates.find((item) => item.template_id === templateId);
  const eligibleInputs = inputs.filter((item) => INPUT_STATES.has(item.state) || item.state === "registered");

  async function refreshWorkspace() {
    if (!caseId) return;
    setLoading(true);
    setError("");
    try {
      const [inputRows, templatePayload, contractPayload] = await Promise.all([
        fetch(casePath + "/inputs?limit=100").then(readApi<InputItem[]>),
        fetch("/api/matching/templates").then(readApi<{ classification: string; templates: TemplateItem[] }>),
        fetch(casePath + "/matching-contracts").then(readApi<{ contracts: ContractVersion[] }>),
      ]);
      setInputs(inputRows);
      setTemplates(templatePayload.templates);
      setContracts(contractPayload.contracts);
      if (!spec && templatePayload.templates.length) {
        const first = templatePayload.templates.find((item) => item.template_id === "academic_thesis");
        if (first) setTemplateId(first.template_id);
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "تعذر تحميل مساحة المطابقة.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    setTemplates([]);
    setInputs([]);
    setContracts([]);
    setVersions([]);
    setSelectedVersion(null);
    setSpec(null);
    setContractName("");
    setLeftInputIds([]);
    setRightInputIds([]);
    setLatestRun(null);
    setError("");
    setNotice("");
    if (caseId) void refreshWorkspace();
    // The current case is the only automatic reload trigger.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [caseId]);

  function startNew(template: MatchSpec["template_id"]) {
    const found = templates.find((item) => item.template_id === template);
    const next = found ? clone(found.spec) : defaultCustomSpec();
    setTemplateId(template);
    setSpec(next);
    setSelectedVersion(null);
    setVersions([]);
    setContractName(TEMPLATE_LABELS[template]);
    setLatestRun(null);
    setLocalErrors([]);
    setNotice("مسودة جديدة؛ جميع خرائط الحقول قابلة للتعديل قبل الاعتماد.");
  }

  async function openContract(contract: ContractVersion) {
    setLoading(true);
    setError("");
    try {
      const payload = await readApi<{ versions: ContractVersion[] }>(
        await fetch(casePath + "/matching-contracts/" + encodeURIComponent(contract.contract_id) + "/versions"),
      );
      const ordered = [...payload.versions].sort((a, b) => a.version_number - b.version_number);
      const current = ordered[ordered.length - 1] ?? contract;
      setVersions(ordered);
      setSelectedVersion(current);
      setSpec(clone(current.spec));
      setTemplateId(current.template_id);
      setContractName(current.name);
      setLatestRun(null);
      setLocalErrors([]);
      setNotice("تم تحميل الإصدار " + current.version_number + " بحالته المسجلة.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "تعذر فتح العقد.");
    } finally {
      setLoading(false);
    }
  }

  function changeGrouping(side: Side, locator: LocatorType) {
    setSpec((current) => {
      if (!current) return current;
      const fields = current.fields.map((field) => {
        const previous = field.source_binding[side];
        return {
          ...field,
          source_binding: {
            ...field.source_binding,
            [side]: newBinding(locator, bindingColumn(previous, current.record_grouping[side])),
          },
        };
      });
      return {
        ...current,
        record_grouping: { ...current.record_grouping, [side]: locator },
        fields,
      };
    });
  }

  function changeField(fieldId: string, patch: Partial<MatchField>) {
    setSpec((current) => {
      if (!current) return current;
      return {
        ...current,
        fields: current.fields.map((field) => field.field_id === fieldId ? { ...field, ...patch } : field),
      };
    });
  }

  function changeBinding(fieldId: string, side: Side, patch: (binding: Binding) => Binding) {
    setSpec((current) => {
      if (!current) return current;
      return {
        ...current,
        fields: current.fields.map((field) => field.field_id === fieldId
          ? {
              ...field,
              source_binding: {
                ...field.source_binding,
                [side]: patch(clone(field.source_binding[side])),
              },
            }
          : field),
      };
    });
  }

  function toggleKey(fieldId: string, checked: boolean) {
    setSpec((current) => current ? {
      ...current,
      matching: {
        ...current.matching,
        keys: checked
          ? [...current.matching.keys, fieldId]
          : current.matching.keys.filter((item) => item !== fieldId),
      },
    } : current);
  }

  function toggleDisplay(fieldId: string, checked: boolean) {
    setSpec((current) => current ? {
      ...current,
      display_fields: checked
        ? [...current.display_fields, fieldId]
        : current.display_fields.filter((item) => item !== fieldId),
    } : current);
  }

  function addField() {
    setSpec((current) => {
      if (!current || current.fields.length >= 100) return current;
      let index = current.fields.length + 1;
      let id = "field_" + index;
      while (current.fields.some((field) => field.field_id === id)) {
        index += 1;
        id = "field_" + index;
      }
      const left = newBinding(current.record_grouping.left, current.fields.length);
      const right = newBinding(current.record_grouping.right, current.fields.length);
      return {
        ...current,
        fields: [...current.fields, {
          field_id: id,
          value_path: id,
          value_type: "identifier",
          normalizer_id: NORMALIZERS.identifier,
          normalizer_version: "1.0.0",
          source_binding: { left, right },
        }],
        display_fields: [...current.display_fields, id],
      };
    });
  }

  function removeField(fieldId: string) {
    setSpec((current) => current ? {
      ...current,
      fields: current.fields.filter((field) => field.field_id !== fieldId),
      matching: { ...current.matching, keys: current.matching.keys.filter((item) => item !== fieldId) },
      display_fields: current.display_fields.filter((item) => item !== fieldId),
    } : current);
  }

  async function saveDraft() {
    if (!spec || !caseId) return;
    const issues = localSpecErrors(spec);
    setLocalErrors(issues);
    if (issues.length) return;
    if (!contractName.trim()) {
      setError("أدخل اسماً للعقد.");
      return;
    }
    setSaving(true);
    setError("");
    setNotice("");
    try {
      let payload: { contract: ContractVersion };
      if (selectedVersion) {
        if (selectedVersion.lifecycle_state !== "draft") throw new Error("الإصدار المعتمد غير قابل للتعديل. أنشئ إصداراً جديداً.");
        payload = await readApi<{ contract: ContractVersion }>(await fetch(
          casePath + "/matching-contracts/" + encodeURIComponent(selectedVersion.contract_id) +
          "/versions/" + encodeURIComponent(selectedVersion.contract_version_id),
          {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ name: contractName, spec }),
          },
        ));
      } else {
        payload = await readApi<{ contract: ContractVersion }>(await fetch(casePath + "/matching-contracts", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name: contractName, template_id: templateId, spec }),
        }));
      }
      setSelectedVersion(payload.contract);
      setSpec(clone(payload.contract.spec));
      setVersions((current) => {
        const remaining = current.filter((item) => item.contract_version_id !== payload.contract.contract_version_id);
        return [...remaining, payload.contract].sort((a, b) => a.version_number - b.version_number);
      });
      const list = await readApi<{ contracts: ContractVersion[] }>(await fetch(casePath + "/matching-contracts"));
      setContracts(list.contracts);
      setNotice("حُفظت المسودة. لم يُعتمد العقد بعد.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "تعذر حفظ المسودة.");
    } finally {
      setSaving(false);
    }
  }

  async function approveDraft() {
    if (!selectedVersion || selectedVersion.lifecycle_state !== "draft") return;
    const issues = spec ? localSpecErrors(spec) : ["لا توجد مواصفة عقد."];
    setLocalErrors(issues);
    if (issues.length) return;
    setSaving(true);
    setError("");
    try {
      const payload = await readApi<{ contract: ContractVersion; idempotent_replay: boolean }>(await fetch(
        casePath + "/matching-contracts/" + encodeURIComponent(selectedVersion.contract_id) +
        "/versions/" + encodeURIComponent(selectedVersion.contract_version_id) + "/approve",
        { method: "POST" },
      ));
      setSelectedVersion(payload.contract);
      setSpec(clone(payload.contract.spec));
      setVersions((current) => current.map((item) =>
        item.contract_version_id === payload.contract.contract_version_id ? payload.contract : item,
      ));
      const list = await readApi<{ contracts: ContractVersion[] }>(await fetch(casePath + "/matching-contracts"));
      setContracts(list.contracts);
      setNotice("اعتمد العقد وجُمّد الإصدار. البصمة: " + (payload.contract.contract_sha256 ?? "غير متاحة"));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "تعذر اعتماد العقد.");
    } finally {
      setSaving(false);
    }
  }

  async function createRevision() {
    if (!selectedVersion || selectedVersion.lifecycle_state !== "approved") return;
    setSaving(true);
    setError("");
    try {
      const payload = await readApi<{ contract: ContractVersion }>(await fetch(
        casePath + "/matching-contracts/" + encodeURIComponent(selectedVersion.contract_id) +
        "/versions/" + encodeURIComponent(selectedVersion.contract_version_id) + "/revisions",
        { method: "POST" },
      ));
      setSelectedVersion(payload.contract);
      setSpec(clone(payload.contract.spec));
      setContractName(payload.contract.name);
      setVersions((current) => [...current, payload.contract].sort((a, b) => a.version_number - b.version_number));
      setLatestRun(null);
      setNotice("أُنشئ إصدار مسودة جديد. الإصدار المعتمد السابق لم يتغير.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "تعذر إنشاء إصدار جديد.");
    } finally {
      setSaving(false);
    }
  }

  function toggleInput(side: Side, inputId: string, checked: boolean) {
    if (side === "left") {
      setLeftInputIds((current) => checked ? [...current, inputId] : current.filter((item) => item !== inputId));
      if (checked) setRightInputIds((current) => current.filter((item) => item !== inputId));
    } else {
      setRightInputIds((current) => checked ? [...current, inputId] : current.filter((item) => item !== inputId));
      if (checked) setLeftInputIds((current) => current.filter((item) => item !== inputId));
    }
  }

  async function executeMatch() {
    if (!selectedVersion || selectedVersion.lifecycle_state !== "approved") return;
    if (!leftInputIds.length || !rightInputIds.length) {
      setError("اختر مصدراً واحداً على الأقل لكل جانب.");
      return;
    }
    if (leftInputIds.some((id) => rightInputIds.includes(id))) {
      setError("يجب أن تكون مصادر الجانبين منفصلة.");
      return;
    }
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const payload = await readApi<MatchingRun>(await fetch(
        casePath + "/matching-contracts/" + encodeURIComponent(selectedVersion.contract_id) +
        "/versions/" + encodeURIComponent(selectedVersion.contract_version_id) + "/runs",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            left_input_ids: leftInputIds,
            right_input_ids: rightInputIds,
            as_of: asOfIso(asOf),
          }),
        },
      ));
      setLatestRun(payload);
      setNotice("اكتمل التشغيل الحتمي. حالة التشغيل: " + payload.status);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "تعذر تنفيذ المطابقة.");
    } finally {
      setSaving(false);
    }
  }

  function renderInputChoices(side: Side) {
    const selected = side === "left" ? leftInputIds : rightInputIds;
    const opposite = side === "left" ? rightInputIds : leftInputIds;
    return (
      <div className="mt-2 max-h-56 space-y-2 overflow-auto rounded-lg border border-slate-200 p-3">
        {eligibleInputs.length === 0 ? (
          <p className="text-xs text-slate-500">لا توجد مدخلات متاحة في هذه الحالة.</p>
        ) : eligibleInputs.map((item) => (
          <label key={item.input_id} className="flex items-start gap-2 text-xs">
            <input
              type="checkbox"
              checked={selected.includes(item.input_id)}
              disabled={opposite.includes(item.input_id) || !editable && !selectedVersion?.is_matchable}
              onChange={(event) => toggleInput(side, item.input_id, event.target.checked)}
              className="mt-0.5"
            />
            <span className="min-w-0">
              <span className="block break-all font-medium text-slate-800">{item.original_name || item.source_uri || item.input_id}</span>
              <span className="block text-slate-500">{item.kind} · {item.state}</span>
              {item.failure_detail && <span className="block text-rose-700">{item.failure_code}: {item.failure_detail}</span>}
              {item.sha256 && <span className="block break-all font-mono text-[10px] text-slate-400">{item.sha256}</span>}
            </span>
          </label>
        ))}
      </div>
    );
  }

  function renderBindingEditor(field: MatchField, side: Side) {
    const locator = spec?.record_grouping[side] ?? "csv_row";
    const binding = field.source_binding[side];
    const column = bindingColumn(binding, locator);
    return (
      <div className="mt-2 space-y-2 rounded-md bg-slate-50 p-3">
        <p className="text-xs font-semibold text-slate-600">خريطة المصدر {side === "left" ? "الأيسر" : "الأيمن"}</p>
        {locator === "csv_row" && (
          <label className="block text-xs text-slate-600">
            فهرس العمود (يبدأ من صفر)
            <input type="number" min="0" max="10000" value={column} onChange={(event) => {
              const value = Math.max(0, Number(event.target.value));
              changeBinding(field.field_id, side, (current) => ({ ...current, value_selector: { path: [value] } }));
            }} className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5" />
          </label>
        )}
        {locator === "html_table_row" && (
          <>
            <label className="block text-xs text-slate-600">
              محدد الجدول CSS
              <input value={String(binding.locator_match.table_selector ?? "table")} onChange={(event) => {
                const value = event.target.value;
                changeBinding(field.field_id, side, (current) => ({ ...current, locator_match: { table_selector: value } }));
              }} className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5" />
            </label>
            <label className="block text-xs text-slate-600">
              فهرس العمود (يبدأ من صفر)
              <input type="number" min="0" max="10000" value={column} onChange={(event) => {
                const value = Math.max(0, Number(event.target.value));
                changeBinding(field.field_id, side, (current) => ({ ...current, value_selector: { path: [value] } }));
              }} className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5" />
            </label>
          </>
        )}
        {locator === "xlsx_cell" && (
          <>
            <label className="block text-xs text-slate-600">
              اسم الورقة (اتركه فارغاً لقبول كل الأوراق)
              <input value={String(binding.locator_match.sheet ?? "")} onChange={(event) => {
                const value = event.target.value;
                changeBinding(field.field_id, side, (current) => {
                  const locatorMatch = { ...current.locator_match, column: Math.max(1, Number(current.locator_match.column ?? 1)) };
                  if (value) locatorMatch.sheet = value;
                  else delete locatorMatch.sheet;
                  return { ...current, locator_match: locatorMatch, value_selector: null };
                });
              }} className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5" />
            </label>
            <label className="block text-xs text-slate-600">
              رقم العمود (يبدأ من واحد)
              <input type="number" min="1" max="10000" value={Number(binding.locator_match.column ?? column + 1)} onChange={(event) => {
                const value = Math.max(1, Number(event.target.value));
                changeBinding(field.field_id, side, (current) => ({ ...current, locator_match: { ...current.locator_match, column: value }, value_selector: null }));
              }} className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5" />
            </label>
          </>
        )}
        {locator === "docx_table_cell" && (
          <div className="grid grid-cols-2 gap-2">
            <label className="block text-xs text-slate-600">
              رقم الجدول
              <input type="number" min="1" max="10000" value={Number(binding.locator_match.table ?? 1)} onChange={(event) => {
                const value = Math.max(1, Number(event.target.value));
                changeBinding(field.field_id, side, (current) => ({ ...current, locator_match: { ...current.locator_match, table: value }, value_selector: null }));
              }} className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5" />
            </label>
            <label className="block text-xs text-slate-600">
              رقم العمود
              <input type="number" min="1" max="10000" value={Number(binding.locator_match.column ?? column + 1)} onChange={(event) => {
                const value = Math.max(1, Number(event.target.value));
                changeBinding(field.field_id, side, (current) => ({ ...current, locator_match: { ...current.locator_match, column: value }, value_selector: null }));
              }} className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5" />
            </label>
          </div>
        )}
        {locator === "json_path" && (
          <label className="block text-xs text-slate-600">
            نمط مسار JSON (استخدم [*] لموضع مصفوفة متكرر)
            <input value={String(binding.locator_match.json_path_pattern ?? "$[*].value")} onChange={(event) => {
              const value = event.target.value;
              changeBinding(field.field_id, side, (current) => ({ ...current, locator_match: { json_path_pattern: value }, value_selector: null }));
            }} className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5 font-mono" />
          </label>
        )}
        <p className="text-[10px] text-slate-500">نوع المقطع: {binding.segment_kind} · المعيار محفوظ بشكل مستقل لكل جانب.</p>
      </div>
    );
  }

  function renderRecordRows(rows: Array<Record<string, any>>, side: Side) {
    return (
      <div className="space-y-2">
        {rows.map((item, index) => {
          const record = item[side] ?? {};
          return (
            <details key={record.record_id ?? index} className="rounded-lg border border-slate-200 p-3">
              <summary className="flex cursor-pointer flex-wrap items-center justify-between gap-2 text-sm">
                <span className="break-all font-mono text-xs">{record.record_id ?? "سجل غير معرّف"}</span>
                <span className={
                  "rounded-full px-2 py-1 text-xs font-semibold " +
                  (item.status === "matched" ? "bg-emerald-100 text-emerald-800" :
                    item.status === "ambiguous" ? "bg-amber-100 text-amber-800" :
                    item.status === "incomplete" ? "bg-rose-100 text-rose-800" : "bg-slate-100 text-slate-700")
                }>{item.status}</span>
              </summary>
              <div className="mt-3 space-y-2 text-xs">
                <pre className="overflow-auto rounded bg-slate-50 p-2">{JSON.stringify(record.fields ?? {}, null, 2)}</pre>
                {record.record_reasons?.length > 0 && <p className="text-rose-700">الأسباب: {record.record_reasons.join("، ")}</p>}
                {item.field_comparisons?.length > 0 && (
                  <div className="overflow-x-auto">
                    <table className="min-w-full border-collapse text-right">
                      <thead><tr><th className="border-b p-2">الحقل</th><th className="border-b p-2">الحالة</th><th className="border-b p-2">القيمة اليسرى</th><th className="border-b p-2">القيمة اليمنى</th></tr></thead>
                      <tbody>{item.field_comparisons.map((field: any) => (
                        <tr key={field.field_id}>
                          <td className="border-b p-2 font-mono">{field.field_id}</td>
                          <td className="border-b p-2">{field.state}</td>
                          <td className="border-b p-2">{JSON.stringify(field.left_value)}</td>
                          <td className="border-b p-2">{JSON.stringify(field.right_value)}</td>
                        </tr>
                      ))}</tbody>
                    </table>
                  </div>
                )}
                <details><summary className="cursor-pointer text-slate-500">أدلة ومحددات المصدر</summary><pre className="mt-2 overflow-auto rounded bg-slate-50 p-2">{JSON.stringify({ evidence_ids: record.evidence_ids, source_locators: record.source_locators, field_bindings: record.field_bindings, field_binding_issues: record.field_binding_issues }, null, 2)}</pre></details>
              </div>
            </details>
          );
        })}
      </div>
    );
  }

  if (!caseId) {
    return <section className="rounded-xl border border-slate-200 bg-white p-5"><h2 className="font-semibold">عقود المطابقة</h2><p className="mt-2 text-sm text-slate-500">اختر حالة لبدء تكوين عقد مطابقة.</p></section>;
  }

  const specErrors = spec ? localSpecErrors(spec) : [];

  return (
    <section className="space-y-5 rounded-xl border border-slate-200 bg-white p-5 shadow-sm" dir="rtl">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold text-slate-900">منشئ عقود المطابقة الحتمية</h2>
          <p className="mt-1 max-w-3xl text-sm leading-6 text-slate-600">
            أنشئ عقداً قابلاً للتعديل قبل الاعتماد. الاعتماد يجمّد الإصدار وبصمته؛ أي تعديل لاحق يبدأ إصداراً جديداً. لا تُستخدم درجات تشابه أو اختيارات بشرية لنتائج السجلات.
          </p>
        </div>
        <button type="button" onClick={() => void refreshWorkspace()} disabled={loading || saving} className="rounded-lg border border-slate-300 px-3 py-2 text-sm font-semibold text-slate-700 disabled:opacity-50">تحديث</button>
      </div>

      {error && <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800">{error}</div>}
      {notice && <div role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-900">{notice}</div>}
      {loading && <p className="text-xs text-slate-500">جارٍ تحميل العقود والمدخلات…</p>}

      <div className="grid gap-4 lg:grid-cols-[minmax(220px,0.75fr)_minmax(0,2fr)]">
        <aside className="space-y-3 rounded-lg border border-slate-200 p-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="font-semibold text-slate-900">العقود والإصدارات</h3>
            <span className="text-xs text-slate-500">{contracts.length}</span>
          </div>
          <label className="block text-xs font-semibold text-slate-600">
            إنشاء عقد
            <select value={templateId} onChange={(event) => startNew(event.target.value as MatchSpec["template_id"])} className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2 py-2">
              <option value="academic_thesis">{TEMPLATE_LABELS.academic_thesis}</option>
              <option value="legal_accountant">{TEMPLATE_LABELS.legal_accountant}</option>
              <option value="custom">{TEMPLATE_LABELS.custom}</option>
            </select>
          </label>
          <button type="button" onClick={() => startNew(templateId)} disabled={!templates.length || saving} className="w-full rounded-lg bg-indigo-700 px-3 py-2 text-sm font-semibold text-white disabled:opacity-50">بدء مسودة جديدة</button>
          <div className="space-y-2 border-t border-slate-100 pt-3">
            {contracts.map((contract) => (
              <button key={contract.contract_id} type="button" onClick={() => void openContract(contract)} className={
                "w-full rounded-lg border p-3 text-right " +
                (selectedVersion?.contract_id === contract.contract_id ? "border-indigo-400 bg-indigo-50" : "border-slate-200 hover:bg-slate-50")
              }>
                <span className="block text-sm font-semibold text-slate-800">{contract.name}</span>
                <span className="mt-1 block text-[11px] text-slate-500">{TEMPLATE_LABELS[contract.template_id]} · v{contract.version_number}</span>
                <span className="mt-1 block text-xs text-slate-600">{contract.lifecycle_state === "approved" ? "معتمد ومجمّد" : "مسودة قابلة للتعديل"}</span>
              </button>
            ))}
            {contracts.length === 0 && <p className="text-xs text-slate-500">لا توجد عقود محفوظة لهذه الحالة.</p>}
          </div>
          {versions.length > 0 && (
            <div className="border-t border-slate-100 pt-3">
              <p className="mb-2 text-xs font-semibold text-slate-600">سجل الإصدارات</p>
              {versions.map((version) => (
                <div key={version.contract_version_id} className="flex items-center justify-between gap-2 py-1 text-xs">
                  <span>الإصدار {version.version_number}</span>
                  <span>{version.lifecycle_state === "approved" ? "مجمّد" : "مسودة"}</span>
                </div>
              ))}
            </div>
          )}
        </aside>

        <div className="min-w-0 space-y-4">
          {!spec ? (
            <div className="rounded-lg border border-dashed border-slate-300 p-6 text-sm text-slate-500">اختر قالباً أو ابدأ مسودة لإنشاء عقد.</div>
          ) : (
            <>
              <div className="rounded-lg border border-slate-200 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="font-semibold text-slate-900">تعريف العقد</h3>
                    <p className="mt-1 text-xs text-slate-500">المواصفة: {spec.schema_version} · القالب: {spec.template_id}</p>
                  </div>
                  {selectedVersion && <span className={"rounded-full px-2.5 py-1 text-xs font-semibold " + (selectedVersion.lifecycle_state === "approved" ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-800")}>{selectedVersion.lifecycle_state === "approved" ? "معتمد / مجمّد" : "مسودة"}</span>}
                </div>
                <label className="mt-3 block text-xs font-semibold text-slate-600">
                  اسم العقد
                  <input value={contractName} disabled={!editable} onChange={(event) => setContractName(event.target.value)} maxLength={200} className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-normal disabled:bg-slate-100" />
                </label>
                {selectedVersion?.contract_sha256 && <p className="mt-3 break-all font-mono text-[11px] text-slate-500">SHA-256: {selectedVersion.contract_sha256}</p>}
                {selectedVersion?.approved_at && <p className="mt-1 text-xs text-slate-500">الاعتماد: {selectedVersion.approved_at} · الفاعل: {selectedVersion.approved_by}</p>}
              </div>

              {chosenTemplate && (
                <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs leading-5 text-amber-900">
                  <p className="font-semibold">قالب توضيحي وليس معياراً رسمياً</p>
                  <p className="mt-1">{chosenTemplate.description}</p>
                  <ul className="mt-2 list-disc space-y-1 pr-5">{chosenTemplate.limitations.map((item) => <li key={item}>{item}</li>)}</ul>
                </div>
              )}

              <div className="rounded-lg border border-slate-200 p-4">
                <h3 className="font-semibold text-slate-900">تجميع السجلات من كل مصدر</h3>
                <div className="mt-3 grid gap-3 md:grid-cols-2">
                  {(["left", "right"] as const).map((side) => (
                    <label key={side} className="block text-xs font-semibold text-slate-600">
                      نوع محدد المصدر {side === "left" ? "الأيسر" : "الأيمن"}
                      <select disabled={!editable} value={spec.record_grouping[side]} onChange={(event) => changeGrouping(side, event.target.value as LocatorType)} className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2 py-2 disabled:bg-slate-100">
                        {LOCATOR_OPTIONS.map((option) => <option key={option.id} value={option.id}>{option.label} · {option.id}</option>)}
                      </select>
                    </label>
                  ))}
                </div>
                <p className="mt-2 text-[11px] text-slate-500">يمكن أن يختلف تنسيق المصدر الأيسر عن الأيمن. يجب أن تشير كل خريطة إلى موضع صريح في المقطع المستخرج.</p>
              </div>

              <div className="rounded-lg border border-slate-200 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="font-semibold text-slate-900">الحقول والخرائط</h3>
                  <button type="button" disabled={!editable || spec.fields.length >= 100} onClick={addField} className="rounded-lg border border-slate-300 px-3 py-2 text-xs font-semibold text-slate-700 disabled:opacity-50">إضافة حقل</button>
                </div>
                <div className="mt-3 space-y-4">
                  {spec.fields.map((field) => (
                    <div key={field.field_id} className="rounded-lg border border-slate-200 p-3">
                      <div className="grid gap-3 md:grid-cols-[minmax(0,1fr)_180px_auto]">
                        <label className="block text-xs font-semibold text-slate-600">
                          معرّف الحقل الثابت
                          <input value={field.field_id} disabled={!editable} maxLength={80} onChange={(event) => {
                            const id = event.target.value;
                            changeField(field.field_id, { field_id: id, value_path: id });
                            setSpec((current) => current ? {
                              ...current,
                              matching: { ...current.matching, keys: current.matching.keys.map((key) => key === field.field_id ? id : key) },
                              display_fields: current.display_fields.map((key) => key === field.field_id ? id : key),
                            } : current);
                          }} className="mt-1 w-full rounded border border-slate-300 px-2 py-2 font-mono font-normal disabled:bg-slate-100" />
                        </label>
                        <label className="block text-xs font-semibold text-slate-600">
                          نوع القيمة
                          <select value={field.value_type} disabled={!editable} onChange={(event) => {
                            const type = event.target.value as ValueType;
                            changeField(field.field_id, { value_type: type, normalizer_id: NORMALIZERS[type], normalizer_version: "1.0.0" });
                          }} className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-2 disabled:bg-slate-100">
                            {VALUE_OPTIONS.map((option) => <option key={option.id} value={option.id}>{option.label} · {option.id}</option>)}
                          </select>
                        </label>
                        <div className="flex flex-wrap items-end gap-3 text-xs">
                          <label className="flex items-center gap-1"><input type="checkbox" disabled={!editable} checked={spec.matching.keys.includes(field.field_id)} onChange={(event) => toggleKey(field.field_id, event.target.checked)} /> مفتاح</label>
                          <label className="flex items-center gap-1"><input type="checkbox" disabled={!editable} checked={spec.display_fields.includes(field.field_id)} onChange={(event) => toggleDisplay(field.field_id, event.target.checked)} /> عرض</label>
                          <button type="button" disabled={!editable || spec.fields.length <= 1} onClick={() => removeField(field.field_id)} className="text-rose-700 underline disabled:opacity-30">حذف</button>
                        </div>
                      </div>
                      <div className="mt-3 grid gap-3 lg:grid-cols-2">
                        {renderBindingEditor(field, "left")}
                        {renderBindingEditor(field, "right")}
                      </div>
                      <p className="mt-2 font-mono text-[10px] text-slate-400">{field.normalizer_id} · v{field.normalizer_version} · value_path={field.value_path}</p>
                    </div>
                  ))}
                </div>
                <div className="mt-4 rounded-lg bg-slate-50 p-3">
                  <p className="text-xs font-semibold text-slate-700">قواعد المطابقة</p>
                  <div className="mt-2 grid gap-2 sm:grid-cols-2 text-xs text-slate-600">
                    <p>النمط: all_exact — تطابق دقيق لجميع المفاتيح المحددة</p>
                    <p>العلاقة: one_to_one — سجل مقابل سجل</p>
                  </div>
                  <p className="mt-2 text-xs text-slate-600">مفاتيح العقد: {spec.matching.keys.join("، ") || "لم تُحدد"}</p>
                  <p className="mt-1 text-xs text-slate-600">حقول العرض: {spec.display_fields.join("، ") || "لا توجد"}</p>
                </div>
              </div>

              {localErrors.length > 0 && <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">{localErrors.map((item) => <p key={item}>{item}</p>)}</div>}
              {specErrors.length > 0 && <p className="text-xs text-amber-700">توجد ملاحظات تحقق محلية؛ لن يُحفظ العقد حتى تُعالج.</p>}

              <div className="flex flex-wrap gap-2">
                <button type="button" disabled={!editable || saving || specErrors.length > 0} onClick={() => void saveDraft()} className="rounded-lg bg-indigo-700 px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-40">{saving ? "جارٍ الحفظ…" : "حفظ المسودة"}</button>
                {selectedVersion?.lifecycle_state === "draft" && (
                  <button type="button" disabled={saving || specErrors.length > 0} onClick={() => void approveDraft()} className="rounded-lg bg-emerald-700 px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-40">اعتماد وتجميد الإصدار</button>
                )}
                {selectedVersion?.lifecycle_state === "approved" && (
                  <button type="button" disabled={saving} onClick={() => void createRevision()} className="rounded-lg border border-slate-300 px-4 py-2.5 text-sm font-semibold text-slate-700">إنشاء إصدار جديد للتعديل</button>
                )}
              </div>

              <details className="rounded-lg border border-slate-200 p-3">
                <summary className="cursor-pointer text-xs font-semibold text-slate-600">عرض مواصفة العقد التنفيذية JSON</summary>
                <pre className="mt-2 max-h-80 overflow-auto rounded bg-slate-50 p-3 text-[10px] leading-5" dir="ltr">{JSON.stringify(spec, null, 2)}</pre>
              </details>

              {selectedVersion?.lifecycle_state === "approved" && (
                <div className="space-y-4 rounded-lg border border-slate-200 p-4">
                  <div>
                    <h3 className="font-semibold text-slate-900">تنفيذ المطابقة</h3>
                    <p className="mt-1 text-xs leading-5 text-slate-500">تُستخدم المدخلات المسجلة والأدلة والمحددات والتطبيعات المحفوظة. غياب سجل أو قيمة يظهر كنقص أو حالة غير مكتملة، ولا يُختار مرشح تلقائياً عند الغموض.</p>
                  </div>
                  <div className="grid gap-4 md:grid-cols-2">
                    <div><h4 className="text-sm font-semibold text-slate-800">المصادر اليسرى</h4>{renderInputChoices("left")}</div>
                    <div><h4 className="text-sm font-semibold text-slate-800">المصادر اليمنى</h4>{renderInputChoices("right")}</div>
                  </div>
                  <label className="block max-w-sm text-xs font-semibold text-slate-600">
                    وقت القطع as_of
                    <input type="datetime-local" value={asOf} onChange={(event) => setAsOf(event.target.value)} className="mt-1 w-full rounded border border-slate-300 px-2 py-2" />
                  </label>
                  <button type="button" disabled={saving || !leftInputIds.length || !rightInputIds.length} onClick={() => void executeMatch()} className="rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-40">{saving ? "جارٍ التنفيذ…" : "تنفيذ العقد المعتمد"}</button>
                </div>
              )}
            </>
          )}
        </div>
      </div>

      {latestRun && (
        <div className="space-y-4 border-t border-slate-200 pt-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div><h3 className="text-lg font-semibold text-slate-900">نتيجة التشغيل</h3><p className="mt-1 break-all font-mono text-xs text-slate-500">{latestRun.run_id}</p></div>
            <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-semibold">{latestRun.status}</span>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            {(["left_summary", "right_summary"] as const).map((key) => (
              <div key={key} className="rounded-lg border border-slate-200 p-3">
                <p className="font-semibold text-sm">{key === "left_summary" ? "ملخص الجانب الأيسر" : "ملخص الجانب الأيمن"}</p>
                <div className="mt-2 grid grid-cols-2 gap-2 text-xs">
                  {(["matched", "unmatched", "ambiguous", "incomplete"] as const).map((status) => (
                    <p key={status} className="flex justify-between rounded bg-slate-50 px-2 py-1"><span>{status}</span><strong>{latestRun.result.matching[key][status] ?? 0}</strong></p>
                  ))}
                </div>
              </div>
            ))}
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <div><h4 className="mb-2 font-semibold text-sm">سجلات الجانب الأيسر</h4>{renderRecordRows(latestRun.result.matching.left_records, "left")}</div>
            <div><h4 className="mb-2 font-semibold text-sm">سجلات الجانب الأيمن</h4>{renderRecordRows(latestRun.result.matching.right_records, "right")}</div>
          </div>
          <div className="space-y-1 break-all rounded-lg bg-slate-50 p-3 font-mono text-[10px] text-slate-600">
            <p>input SHA-256: {latestRun.input_sha256}</p>
            <p>result SHA-256: {latestRun.result_sha256}</p>
            <p>software commit: {latestRun.software_commit_sha}</p>
            <p>replay: {latestRun.replay_command}</p>
          </div>
          <p className="text-xs leading-5 text-slate-500">المطابقة تثبت توافق السجلات وفق هذا العقد وهذه المدخلات فقط. لا تصادق بذاتها على المؤهل الأكاديمي أو الترخيص المهني أو هوية صاحب السجل أو صلاحية المصدر.</p>
        </div>
      )}
    </section>
  );
}
