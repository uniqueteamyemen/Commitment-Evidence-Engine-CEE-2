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
| `src/cee/matching/` | مطابقة سجلات حتمية بعقود قابلة للتجميد وإعادة التشغيل | `execute_matching()`، `MatchingService` |
| `src/cee/profiles/` | تنفيذ بروفايل الالتزام المحفوظ ومسارات `/runs` | `CommitmentProfileRunService`، `build_profile_run_router()` |
| `src/cee/jobs/` | مهام دائمة، قفل بالإيجار، إعادة المحاولة، الإلغاء | `JobWorker`، `JobHandlerRegistry` |
| `src/cee/runtime/` | عقود التشغيل والمراحل والمدخلات | `JobStage`، `PipelineJob` |
| `src/cee/persistence/` | محرك SQLAlchemy والنماذج | `build_engine()`، `build_session_factory()` |
| `src/cee/worker.py` | CLI العامل | `main()` |
| `migrations/` | ترحيلات Alembic | `migrations/env.py` |
| `frontend/` | واجهة React/Vite للمراجعة والتطبيع | `frontend/src/main.tsx` |
| `tests/` | اختبارات الوحدة والتكامل | `tests/test_judge.py`، `tests/integration/` |
| `examples/` | مثالا الالتزام والبحث ببيانات تركيبية | `examples/minimal_assessment.py` |
| `.github/workflows/` | حراس CI الثلاثة: Kernel وMySQL وFrontend | `cee-kernel.yml` |

## مسار البيانات من الرفع إلى الحكم

1. **الرفع:** `POST /cases/{case_id}/inputs` (ملف واحد) و`POST /cases/{case_id}/inputs/batch` (عدة ملفات) يحفظان البايتات كما هي عبر `LocalFilesystemArtifactStorage`، ويسجّلان SHA-256 والطول والارتباط بالمدخل في MySQL. الرفع المكرر يُبقي إدخالاً منفصلاً ويعيد استخدام القطعة نفسها.
2. **الاستحواذ (اختياري):** `POST /cases/{case_id}/sources` يسجّل مصدراً (URL/Sitemap) ومهمة؛ العامل يجلب البايتات ويحفظها قطعةً أصلية مع ملاحظات المصدر.
3. **الاستخراج:** `POST /cases/{case_id}/inputs/{input_id}/extractions` يضع مهمة؛ العامل ينتج قطعة ابنة منفصلة الهاش، فيها `locator_type`/`locator` لكل مقطع وإصدارات المحللات.
4. **الدليل:** `POST /cases/{case_id}/evidence` يسجّل دليلاً غير قابل للتغيير من مقطع مستخرج مُتحقَّق منه؛ ثم `review-events` لقرار `accept`/`reject`، و`normalizations` لقيمة مُطبّعة بإصدار وأصل.
5. **الحكم:** `POST /cases/{case_id}/runs` يقبل `normalization_ids`؛ `CommitmentProfileRunService` يعيد التحقق من ربط كل تطبيع بمقطعه، ثم ينادي `judge()` دون تغييره، ويُغلّف النتيجة بـ`seal_assessment()` ويحفظها. ويُصدَّر من `run_id` عبر `GET /cases/{case_id}/runs/{run_id}/export` تقرير بشري وحزمة آلية قابلة للتحقق، ويُعاد تقييمه عبر `POST /cases/{case_id}/runs/{run_id}/replay` من اللقطة المحفوظة فقط.
6. **المطابقة الحتمية** مسار موازٍ منفصل عبر `/matching-contracts` و`/matching-runs`، ولا يُغذّي حكم الالتزام.

## أربعة أوامر تشغيل محلي

```bash
python -m pip install -e ".[extraction,ocr]"
PYTHONPATH=src:tests python -m unittest discover -s tests -v
PYTHONPATH=src python examples/minimal_assessment.py
PYTHONPATH=src python examples/research_source_review.py
```

متغيرات بيئة الخدمة: المطلوبة `CEE_DATABASE_URL` و`CEE_DEV_TENANT_ID`؛ ولها افتراضي `CEE_DEV_ACTOR_ID` (الافتراضي `local-developer`) و`CEE_ARTIFACT_ROOT` (الافتراضي `.cee-data/artifacts`).
