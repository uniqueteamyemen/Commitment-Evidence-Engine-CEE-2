# MAP — خريطة المستودع

## الوحدات

| المسار | المسؤولية | ملف الدخول |
|---|---|---|
| `src/cee/schema.py` | السجلات غير القابلة للتغيير، التحقق، الترميز القانوني والهاشات | `FrozenCommitment`، `commitment_digest()` |
| `src/cee/judge.py` | الحكم الحتمي C0/E/S/V بلا شبكة أو ساعة أو ملفات | `judge()` |
| `src/cee/platform.py` | الغلاف المشترك، سجل البروفايلات، حالات المصدر | `seal_assessment()`، `get_profile()` |
| `src/cee/api/app.py` | حدود HTTP، عزل الـtenant، المصنع التطويري | `create_app()`، `create_app_from_env()` |
| `src/cee/services/artifact_intake.py` | تنسيق الرفع والتحقق والتكرار والتعويض | `ArtifactIntakeService` |
| `src/cee/artifacts/` | سلامة القطع وتخزين البيانات الوصفية | `ArtifactStore`، `ArtifactRepository` |
| `src/cee/storage/` | محول نظام الملفات المحلي | `LocalFilesystemArtifactStorage` |
| `src/cee/acquisition/` | استحواذ URL/Sitemap ضمن حدود الشبكة | `SourceAcquisitionService`، `handle_job` |
| `src/cee/extraction/` | استخراج حسب الصيغة مع مواضع المصدر وإصدارات المحللات | `ExtractionService`، `build_extraction_service()` |
| `src/cee/evidence/` | تسجيل الأدلة والمراجعة والتطبيع والفحص | `EvidenceService`، `build_evidence_router()` |
| `src/cee/matching/` | مواصفات عقود المطابقة، ربط الحقول بالمصادر، دورة المسودة/الاعتماد/الإصدارات، والتنفيذ الحتمي | `validate_contract_spec()`، `MatchingService`، `execute_matching()` |
| `src/cee/profiles/` | سجل تشغيل البروفايلات حسب الإصدار ودورة تنفيذ الالتزام والتصدير وإعادة التقييم | `ProfileRunnerRegistry`، `CommitmentProfileRunService`، `build_profile_run_router()` |
| `src/cee/identity/` | المستخدمون والعضويات والأدوار وجلسات Bearer القابلة للإبطال | `AuthService`، `build_auth_router()`، `python -m cee.identity.provision` |
| `src/cee/activity/` | سجل نشاط موحد وإضافي فقط: الفاعل، الوقت، العملية، الهدف، المرجع | `ActivityLogRepository`، `build_activity_router()` |
| `src/cee/observability/` | عدادات Prometheus ووسيط الطلب ومعرّف `X-CEE-Request-ID` | `MetricsRegistry`، `ObservabilityMiddleware` |
| `src/cee/backup/` | نسخ احتياطي/استعادة منطقي لبيانات tenant وقطعها مع تحقق SHA-256 | `TenantBackupService`، `python -m cee.backup` |
| `src/cee/storage/s3.py` | تخزين بعيد متوافق مع S3 | `S3CompatibleArtifactStorage`، `build_storage_from_env()` |
| `deploy/` | صورة الحاوية وcompose وترقية المخطط | `deploy/Dockerfile`، `deploy/docker-compose.yml`، `deploy/upgrade.sh` |
| `src/cee/jobs/` | مهام دائمة، قفل بالإيجار، إعادة المحاولة، الإلغاء | `JobWorker`، `JobHandlerRegistry` |
| `src/cee/runtime/` | عقود التشغيل والمراحل والمدخلات | `JobStage`، `PipelineJob` |
| `src/cee/persistence/` | محرك SQLAlchemy والنماذج | `build_engine()`، `build_session_factory()` |
| `src/cee/worker.py` | CLI العامل | `main()` |
| `migrations/` | ترحيلات Alembic | `migrations/env.py` |
| `frontend/` | واجهة React/Vite لاستقبال الملفات ومراجعة الأدلة وتطبيعها وبناء عقود المطابقة وتشغيلها | `frontend/src/App.tsx`، `EvidenceWorkspace`، `MatchingWorkspace` |
| `tests/` | اختبارات الوحدة والتكامل | `tests/test_judge.py`، `tests/integration/` |
| `examples/` | مثالا الالتزام والبحث ببيانات تركيبية | `examples/minimal_assessment.py` |
| `.github/workflows/` | حراس CI الثلاثة: Kernel وMySQL وFrontend | `cee-kernel.yml` |

## مسار البيانات من الرفع إلى الحكم

1. **الرفع:** `POST /cases/{case_id}/inputs` (ملف واحد) و`POST /cases/{case_id}/inputs/batch` (عدة ملفات) يحفظان البايتات كما هي عبر `LocalFilesystemArtifactStorage`، ويسجّلان SHA-256 والطول والارتباط بالمدخل في MySQL. الرفع المكرر يُبقي إدخالاً منفصلاً ويعيد استخدام القطعة نفسها.
2. **الاستحواذ (اختياري):** `POST /cases/{case_id}/sources` يسجّل مصدراً (URL/Sitemap) ومهمة؛ العامل يجلب البايتات ويحفظها قطعةً أصلية مع ملاحظات المصدر.
3. **الاستخراج:** `POST /cases/{case_id}/inputs/{input_id}/extractions` يضع مهمة؛ العامل ينتج قطعة ابنة منفصلة الهاش، فيها `locator_type`/`locator` لكل مقطع وإصدارات المحللات.
4. **الدليل:** `POST /cases/{case_id}/evidence` يسجّل دليلاً غير قابل للتغيير من مقطع مستخرج مُتحقَّق منه؛ ثم `review-events` لقرار `accept`/`reject`، و`normalizations` لقيمة مُطبّعة بإصدار وأصل.
5. **كتالوج البروفايلات:** `GET /profiles` يعرض البروفايلات وحالة إتاحتها في مشغّل الإنتاج. يعتمد المشغّل على `ProfileRunnerRegistry`؛ لا يكفي وسم `executable` العام، ولا يُسمح بالتنفيذ إلا لبروفايل `IMPLEMENTED` وإصداره المسجل. تظهر البروفايلات `EXPERIMENTAL` و`REFERENCE_ONLY` دون إتاحتها للتنفيذ.
6. **الحكم العام:** `POST /cases/{case_id}/profile-runs` يستقبل `profile_id` و`profile_version` و`as_of` و`input` وفق عقد البروفايل. بروفايل الالتزام المنفذ حالياً يستخدم `commitment` و`normalization_ids` و`input_ids`. المسار القديم `POST /cases/{case_id}/runs` يبقى واجهة متوافقة ويمر عبر سجل التشغيل نفسه. يظل `judge()` حتمياً وبلا تعديل، وتُغلّف النتيجة بـ`seal_assessment()` وتُحفظ.
7. **لقطة المدخلات:** يثبت الـManifest المدخلات التي لها قطعة مصدر واحدة واضحة عبر `RunInputRef`؛ ويحتفظ `profile_input.input_snapshots` بكل المداخل المختارة، وروابط القطع وملاحظات المصادر المرئية عند `as_of`. تُحفظ نتائج المصدر الفارغ أو غير المتاح أو الفاشل كما وردت في سجل الملاحظات، ولا تُستخدم حالة `CaseInputRow` الحالية لأنها بلا سجل تاريخي. تُستبعد الملاحظات والقطع التي وقتها بعد `as_of`، والمدخل المرسل بعد القطع يرفض.
8. **التصدير وإعادة التقييم:** `GET /cases/{case_id}/runs/{run_id}/export` ينشئ تقريراً بشرياً وحزمة آلية قابلة للتحقق، مع حالة المدخلات ومصادرها. `POST /cases/{case_id}/runs/{run_id}/replay` يعيد التقييم من اللقطة المحفوظة فقط وبالإصدار المسجل المتوافق، ولا يعيد جلب المصادر.
9. **عقد المطابقة:** تعرض الواجهة `MatchingWorkspace` القوالب التوضيحية والعقد المخصص. تُنشأ المسودة عبر `POST /cases/{case_id}/matching-contracts`، وتُعدّل قبل الاعتماد عبر `PUT /cases/{case_id}/matching-contracts/{contract_id}/versions/{contract_version_id}`. يحتوي العقد على خرائط مستقلة لكل حقل في المصدرين الأيسر والأيمن، ومفاتيح المطابقة وحقول العرض. مواصفة التنفيذ هي `cee.match-contract/1.0`؛ تسميات الواجهة العربية لا تدخل في المواصفة.
10. **اعتماد العقد:** `POST /cases/{case_id}/matching-contracts/{contract_id}/versions/{contract_version_id}/approve` يتحقق من المواصفة ويجمّد الإصدار ببصمة SHA-256. لا يُعدّل الإصدار المعتمد؛ يُنشأ إصدار مسودة جديد عبر `POST .../revisions`.
11. **تشغيل المطابقة:** بعد الاعتماد تُختار مدخلات منفصلة لكل جانب ويُرسل `as_of` إلى `POST /cases/{case_id}/matching-contracts/{contract_id}/versions/{contract_version_id}/runs`. يعرض المحرك الحالات `matched` و`unmatched` و`ambiguous` و`incomplete` مع المقارنات ومحددات الأدلة وبصمات المدخلات والنتائج. استرجاع التشغيل عبر `GET /cases/{case_id}/matching-runs/{run_id}`. المطابقة مسار مستقل ولا تُغذّي حكم الالتزام، والقوالب الأكاديمية والمهنية توضيحية وليست معايير رسمية.

## الهوية والنشاط والتشغيل

- `create_production_app_from_env()` يشغّل مصادقة الجلسات عبر `Authorization: Bearer`، بلا هوية تطويرية. الجداول: `users` و`memberships` و`auth_sessions`؛ الأدوار `owner` و`admin` و`member` (كتابة) و`viewer` (قراءة فقط). التزويد عبر `python -m cee.identity.provision`. `reviewer_id` و`actor_id` القادمان من جسم الطلب يُتجاهلان ولا يُستخدمان كهوية؛ المراجع يُشتق من سياق الطلب الموثوق، واختبار الإنتاج يثبت أن القيم المزوّرة لا تغيّر `reviewer_id` المخزّن.
- كل طلب محوّل مصادق عليه يُكتب في `activity_events` بالفاعل والوقت والعملية والهدف والمرجع (قيمة ترويسة `X-CEE-Request-ID`). القراءة: `GET /activity` و`GET /cases/{case_id}/activity`.
- `GET /metrics` نص Prometheus: عدادات الطلبات والمدة وin-flight وأخطاء 5xx. `/health` يبقى فحص الحياة الأساسي.
- التخزين: `CEE_STORAGE_BACKEND=local|s3`؛ لـS3: `CEE_S3_BUCKET` و`CEE_S3_PREFIX` و`CEE_S3_ENDPOINT_URL` و`CEE_S3_REGION` و`CEE_S3_ACCESS_KEY_ID` و`CEE_S3_SECRET_ACCESS_KEY`. حزمة النشر: `deploy/Dockerfile` و`deploy/docker-compose.yml` و`deploy/upgrade.sh`.
- النسخ الاحتياطي: `python -m cee.backup create --tenant-id ... --destination ...`؛ الاستعادة: `python -m cee.backup restore --source ... --replace-existing`. يغطي جداول بيانات الحالة والقطع فقط (بلا users/memberships/sessions/activity) ويتحقق من SHA-256 للسجل والقطع.

## أربعة أوامر تشغيل محلي

```bash
python -m pip install -e ".[extraction,ocr]"
PYTHONPATH=src:tests python -m unittest discover -s tests -v
PYTHONPATH=src python examples/minimal_assessment.py
PYTHONPATH=src python examples/research_source_review.py
```

متغيرات بيئة الخدمة: المطلوبة `CEE_DATABASE_URL` و`CEE_DEV_TENANT_ID`؛ ولها افتراضي `CEE_DEV_ACTOR_ID` (الافتراضي `local-developer`) و`CEE_ARTIFACT_ROOT` (الافتراضي `.cee-data/artifacts`).
