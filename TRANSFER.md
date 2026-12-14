# TRANSFER — سجل النقل

نُسخ هذا المستودع من
[`uniqueteamyemen/Commitment-Evidence-Engine-CEE-`](https://github.com/uniqueteamyemen/Commitment-Evidence-Engine-CEE-)
عند البصمة `5d474060c4b2190219a4e7940588b8f9f699a5bf` (فرع `main`)، بتاريخ 2026-12-14.

## ما نُقل

- `src/`
- `tests/`
- `examples/` — أُضيف إلى قائمة النقل بقرار المستخدم لأن `cee-kernel.yml` يشغّله
- `frontend/`
- `migrations/`
- `.github/` (بما فيه `workflows/cee-kernel.yml` المعدّل أدناه)
- `pyproject.toml`
- `alembic.ini`
- `.gitignore` — أُضيف بقرار المستخدم
- `docs/JUDGMENT_TRUTH_TABLE_v0.1.md`
- `docs/DOMAIN_MODEL_v0.1.md`
- `docs/MATCHING_CONTRACT_ENGINE_V1.md`
- `docs/EXTRACTION_DEPENDENCY_LICENSES.md`
- `docs/adr/0001-application-runtime.md`

## ما لم يُنقل

- `artifacts/cee-kernel-source.tar.xz` و`artifacts/cee-multiprofile-overlay.tar.xz`
- `docs/CEE_PLATFORM_EXECUTION_REPORT_v2.md` (تقرير التنفيذ)
- `docs/IMPLEMENTATION_STATUS_v0.1.md` و`docs/DECISION_LOG.md` (ملفات الحالة والتاريخ)
- `AGENTS.md` القديم
- `README.md` القديم (استُبدل بـ`README.md` الجديد)
- `.git`
- بقية ملفات `docs/` غير المذكورة أعلاه: `ACCEPTANCE_MATRIX_v0.1.md`، `END_TO_END_PLATFORM_BUILD_BLUEPRINT_v1.md`، `PHASE_A_FILE_INTAKE_IMPLEMENTATION.md`، `PHASE_D_EXTRACTION_IMPLEMENTATION.md`، `PLATFORM_ARCHITECTURE_v0.1.md`، `PRODUCT_CONTRACT_v0.1.md`، `PRODUCT_PORTFOLIO_AND_ROADMAP_v0.1.md`، `RESEARCH_PROFILE_v0.1.md`

لم تُعدَّل بايتات الملفات المنقولة، باستثناء الملفات المذكورة في «الملفات المعدّلة» أدناه.

## الملفات المعدّلة

| الملف | التعديل |
|---|---|
| `.github/workflows/cee-kernel.yml` | إزالة أجزاء الأرشيف من البرومبت الأول، وإزالة `paths` من `pull_request` |
| `.github/workflows/cee-persistence.yml` | إزالة `paths` من `pull_request` |
| `.github/workflows/cee-frontend.yml` | إزالة `paths` من `pull_request`، واستبدال `npm install` بـ`npm ci` |
| `frontend/README.md` | استبدال الرابط المكسور إلى `../docs/PHASE_A_FILE_INTAKE_IMPLEMENTATION.md` (غير المنقول) برابط إلى `../MAP.md`، وتحديث أمر التشغيل المحلي إلى `npm ci` |
| `src/cee/profiles/routes.py` | إضافة مسار تصدير الحزمة (F4) ومسار إعادة التشغيل (F5) |
| `tests/integration/test_profile_runs_api.py` | إضافة تحقق التصدير (F4) وإعادة التشغيل (F5) إلى اختبار تشغيل البروفايل |
| `src/cee/profiles/execution.py` | استخدام قائمة التحفظات المشتركة لضمان تطابق إعادة التشغيل (F5) |

## التحقق من التطابق

- عدد الملفات المنسوخة: 113 ملفاً.
- قبل أي تعديل: طابقت SHA-256 لكل الملفات الـ113 نظيرها في المصدر.
- بعد التعديلات المسجلة أعلاه: 106 ملفات ما زالت مطابقة بالبايت، والملفات السبعة المختلفة هي المذكورة في جدول «الملفات المعدّلة».

## روابط تشغيلات CI في المستودع الأصلي

> تنبيه: هذه التشغيلات تخصّ المستودع الأصلي `Commitment-Evidence-Engine-CEE-` لا هذا المستودع، وهي مرجع تاريخي فقط.

| التشغيل | البصمة | النتيجة | الرابط |
|---|---|---|---|
| Kernel (على بصمة النقل) | `5d47406` | success | https://github.com/uniqueteamyemen/Commitment-Evidence-Engine-CEE-/actions/runs/49169232277 |
| MySQL Persistence (على بصمة النقل) | `5d47406` | success | https://github.com/uniqueteamyemen/Commitment-Evidence-Engine-CEE-/actions/runs/49169232161 |
| Frontend (على بصمة النقل) | `5d47406` | success | https://github.com/uniqueteamyemen/Commitment-Evidence-Engine-CEE-/actions/runs/49169232216 |
| الأخيرة في المستودع الأصلي (Kernel) | `0948575` | success | https://github.com/uniqueteamyemen/Commitment-Evidence-Engine-CEE-/actions/runs/49169650784 |
