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

لم تُعدَّل بايتات الملفات المنقولة، باستثناء الملفات المذكورة في «الملفات المعدّلة» أدناه، والملفات الجديدة التي أُضيفت ضمن حزم التنفيذ.

## الملفات المعدّلة أو المضافة ضمن حزم التنفيذ

| الملف | التعديل |
|---|---|
| `.github/workflows/cee-kernel.yml` | إزالة أجزاء أرشيف النقل من مسار CI، وتشغيل التحقق على كل Pull Request |
| `.github/workflows/cee-persistence.yml` | تشغيل تحقق MySQL على كل Pull Request |
| `.github/workflows/cee-frontend.yml` | تشغيل بناء الواجهة على كل Pull Request واستخدام `npm ci` |
| `frontend/package-lock.json` | ملف قفل الاعتماديات المطلوب لتثبيت قابل لإعادة الإنتاج |
| `frontend/README.md` | إصلاح الرابط إلى وثيقة غير منقولة وتوثيق `npm ci` |
| `MAP.md` | تصحيح مسارات رفع المدخلات ومتغيرات البيئة؛ توثيق التصدير وإعادة التقييم والمطابقة |
| `TRANSFER.md` | تحديث سجل الملفات المعدّلة ومراجع تشغيل CI التاريخية |
| `src/cee/profiles/export.py` | إنشاء تقرير Markdown وحزمة تصدير آلية والتحقق من سلسلة البصمات |
| `src/cee/profiles/replay.py` | إعادة تقييم تشغيل الالتزام من اللقطة المحفوظة والتحقق من توافق إصدار البروفايل والقواعد |
| `src/cee/profiles/routes.py` | إضافة مساري التصدير وإعادة التقييم |
| `src/cee/profiles/execution.py` | توحيد قيود التشغيل المحفوظة لتطابق نتيجة إعادة التقييم |
| `src/cee/profiles/run_limitations.py` | تعريف التحفظات المشتركة المستخدمة في التشغيل وإعادة التقييم |
| `tests/test_profile_export.py` | اختبارات وحدة لمحتوى التصدير وسلامة الحزمة |
| `tests/test_profile_replay.py` | اختبارات وحدة لإعادة التقييم وإظهار الفروقات ورفض الإصدارات غير المدعومة |
| `tests/integration/test_profile_runs_api.py` | تغطية تكامل MySQL لمساري التصدير وإعادة التقييم |
| `frontend/src/App.tsx` | ربط مساحة بناء عقود المطابقة بتطبيق الواجهة |
| `frontend/src/MatchingWorkspace.tsx` | واجهة عربية لبناء العقود وتعديل خرائط المصدرين والاعتماد والتجميد والإصدارات وتشغيل المطابقة وعرض النتائج |
| `src/cee/profiles/runner.py` | سجل تشغيل حتمي حسب البروفايل والإصدار؛ يرفض التجريبي والمرجعي، ويمنع التنفيذ المتزامن للبروفايلات التي تتطلب عاملاً دائماً |
| `src/cee/profiles/routes.py` | إضافة `GET /profiles` و`POST /cases/{case_id}/profile-runs` وتمرير المسار القديم عبر سجل التشغيل نفسه |
| `src/cee/runtime/repository.py` | تحميل المدخلات وروابط القطع وملاحظات المصادر ضمن tenant/case محددين |
| `src/cee/profiles/execution.py` | تثبيت `input_snapshots` وحالات المصادر المرئية عند `as_of` وبناء `RunManifest.inputs` من روابط المصدر الفريدة |
| `src/cee/profiles/export.py` | إظهار حالة المدخلات وملاحظات المصادر والقطع وبصماتها في التقرير البشري |
| `tests/test_profile_runner.py` | اختبارات سياسة إتاحة البروفايلات، الإصدار، التغطية الموثوقة، والعامل الدائم |
| `tests/integration/test_profile_runs_api.py` | اختبار المسار العام وحظر التجريبي وإثبات لقطة المدخلات في التصدير |
| `src/cee/persistence/models.py` | نماذج المستخدمين والعضويات والجلسات والنشاط |
| `src/cee/api/app.py` | ربط الهوية والجلسات والأدوار وسجل النشاط والمراقبة ومصنع الإنتاج |
| `src/cee/api/__init__.py` | تصدير مصنع التطبيق الإنتاجي |
| `src/cee/evidence/routes.py` | رفض `reviewer_id` القادم من العميل عبر منع الحقول الإضافية في طلب المراجعة |
| `pyproject.toml` | إضافة الحزمة الاختيارية `remote` لاعتماد `boto3` |
| `src/cee/identity/service.py` | المصادقة بكلمة مرور PBKDF2 وجلسات Bearer مخزنة كهاش والعضويات والأدوار |
| `src/cee/identity/routes.py` | مسارات `/auth/login` و`/auth/me` و`/auth/logout` |
| `src/cee/identity/provision.py` | واجهة تشغيل لتزويد المستخدمين والعضويات والحالات |
| `src/cee/activity/repository.py` | سجل نشاط موحد tenant-scoped |
| `src/cee/activity/routes.py` | قراءة سجل النشاط على مستوى tenant والحالة |
| `src/cee/observability/metrics.py` | عدادات Prometheus |
| `src/cee/observability/middleware.py` | وسيط الطلب: المقاييس، `X-CEE-Request-ID`، كتابة النشاط |
| `src/cee/storage/s3.py` | محول تخزين بعيد متوافق مع S3 |
| `src/cee/storage/factory.py` | اختيار التخزين المحلي/البعيد من متغيرات البيئة |
| `src/cee/backup/service.py` | نسخ احتياطي واستعادة tenant مع تحقق SHA-256 |
| `src/cee/backup/__main__.py` | أمر `python -m cee.backup` |
| `migrations/versions/0007_identity_activity.py` | ترحيل جداول الهوية والنشاط |
| `deploy/Dockerfile` | صورة الحاوية للـAPI والعامل |
| `deploy/docker-compose.yml` | نشر API والعامل وMySQL وتخزين القطع |
| `deploy/upgrade.sh` | ترقية المخطط عبر Alembic |
| `deploy/README.md` | تشغيل وتحديث وتشغيل الهوية والنسخ الاحتياطي |
| `tests/test_storage_s3.py` | اختبارات وحدة لمحول S3 بمزود وهمي |
| `tests/test_observability.py` | اختبارات عدادات Prometheus |
| `tests/integration/test_identity_activity_api.py` | اختبارات MySQL للجلسات والأدوار وسجل النشاط والمقاييس |
| `tests/integration/test_backup_restore.py` | اختبارات MySQL للنسخ الاحتياطي والاستعادة وكشف التلاعب |

## التحقق من التطابق

- عند النقل، طابقت SHA-256 لكل الملفات الـ113 المنقولة مع نظائرها في المصدر.
- فحص التطابق الأولي بعد نقل الخط الأساسي: 106 ملفات بقيت مطابقة بالبايت، و7 ملفات كانت مختلفة بسبب تغييرات النقل المسجلة في النسخة الأولية من هذا السجل.
- تغييرات حزم التنفيذ اللاحقة موثقة على حدة في الجدول أعلاه؛ لذلك لا يُستخدم رقم 106 لوصف حالة التطابق الحالية.
- المستودع الأصلي مرجع تاريخي للقراءة فقط. لا تُنقل تشغيلات CI التاريخية أو ملفاتها إلى هذا المستودع؛ تُحفظ روابطها هنا فقط.

## روابط تشغيلات CI في المستودع الأصلي

> تنبيه: هذه التشغيلات تخصّ المستودع الأصلي `Commitment-Evidence-Engine-CEE-` لا هذا المستودع، وهي مرجع تاريخي فقط.

| التشغيل | البصمة | النتيجة | الرابط |
|---|---|---|---|
| Kernel (على بصمة النقل) | `5d47406` | success | https://github.com/uniqueteamyemen/Commitment-Evidence-Engine-CEE-/actions/runs/49169232277 |
| MySQL Persistence (على بصمة النقل) | `5d47406` | success | https://github.com/uniqueteamyemen/Commitment-Evidence-Engine-CEE-/actions/runs/49169232161 |
| Frontend (على بصمة النقل) | `5d47406` | success | https://github.com/uniqueteamyemen/Commitment-Evidence-Engine-CEE-/actions/runs/49169232216 |
| الأخيرة في المستودع الأصلي (Kernel) | `0948575` | success | https://github.com/uniqueteamyemen/Commitment-Evidence-Engine-CEE-/actions/runs/49169650784 |
