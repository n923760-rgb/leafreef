# Release identity, dependency locking and build integrity

هذا المجلد هو مصدر الحقيقة لهوية الإصدار في LEAFREEF V7.1.0. نطاقه **الأدلة والتحقق فقط**: لا يغيّر سلوك التطبيق، ولا يحلّ الاعتماديات، ولا يبني صورًا، ولا ينشر إلى أي registry.

## حالة TECH-003A المثبتة (1 ديسمبر 2026)

تم دمج PR #61 في c92f2a50a2bc0635399931959eaf87413957a5e7.
نجحت الفحوص الخمسة على main، وجُمعت الحزم الخمس (10 مجموعات) من التشغيلين
46635668795 و46635668813، وتحقق Manifest من المصدر والأدلة.
قفل PostgreSQL runtime (21 مكتبة) وdev (8) وtest (35) وقفل npm
موجودة ومؤهلة ضمن النطاق السابق. لا ادعاء بأن Docker قابل لإعادة البناء
بايتًا ببايت؛ لا registry digest أو tag إصدار مثبت. Dockerfile القديم
خارج قفل PostgreSQL، وبيئة runner والمتصفحات ليست مثبتة بالكامل.

الدفعة التالية تضيف نقل الصورة التي اجتازت CI نفسها وأداة تبديل التطبيق
فقط، راجع deploy/QUALIFIED_IMAGE_TRANSPORT.md. هذا تأهيل قيد التنفيذ
وليس موافقة نشر. وضع release القديم يظل fail-closed؛ مسار الترقية
المستقل لا يدّعي reproducibility أو release qualification.

## سجل الحالة الأولي (تاريخي، قبل R3–R4.2)

| البند | الحالة | السبب |
| --- | --- | --- |
| البصمة الحتمية للمصدر | PASS | `source_fingerprint.py` يعيد إنتاج `3a5dd24d…2364d4` لـ`candidate-r3.1` |
| manifest + validator | PASS (fail-closed) | يرفض التزوير، الأسرار، والـhash الدائري |
| قفل runtime/dev/test | BLOCKED | لا resolver ولا wheels ولا hashes موثوقة محليًا |
| base image digest | BLOCKED | لا Docker/socket ولا digest مسجّل |
| local image ID | BLOCKED محليًا | يُسجّل داخل CI فقط عبر `--iidfile` |
| registry digest | NOT_RUN | النشر إلى registry خارج النطاق |
| reproducibility | **غير مُدّعى** | لا يمكن إعلانها قبل إغلاق الموانع أعلاه |
| JUnit للـ7 suites | PASS في التصميم | يُنتج ويُنقّى ويُرفع كـartifact |

## الملفات

| ملف | الوظيفة |
| --- | --- |
| `source_fingerprint.py` | خوارزمية `leafreef-source-sha256/1` |
| `generate_release_manifest.py` | يولّد manifest حتميًا من الشجرة والأدلة المتاحة |
| `validate_release_manifest.py` | validator بثلاثة أنماط: `record`, `ci`, `release` |
| `release-manifest.schema.json` | JSON Schema (draft 2020-12) للعقد |
| `locks/runtime-lock.json` | قفل runtime (غير مكتمل، مقصود) |
| `locks/dev-lock.json` | قفل أدوات التطوير |
| `locks/test-lock.json` | قفل أدوات الاختبار لكل suite |
| `blockers.json` | سجل الموانع القابل للقراءة آليًا |
| `redaction.py` | قواعد تنقية مشتركة بين validator والـsanitizer |
| `ci/run_and_record.py` | يشغّل أوامر ويحوّل نتيجتها الحقيقية إلى JUnit |
| `ci/sanitize_junit.py` | يزيل المسارات والأسرار قبل الرفع |
| `tests/` | اختبارات الأدوات مع jsonschema ضمن بيئة التأهيل فقط |

انظر `SPEC.md` للعقد الكامل و`LOCKS.md` لصيغ الأقفال وخطوات إغلاقها.

## الاستخدام

```bash
# بصمة المصدر
python release/source_fingerprint.py .

# توليد manifest (بدون أي بيانات مُختلقة)
python release/generate_release_manifest.py \
  --version 7.1.0 --commit "$(git rev-parse HEAD)" --tree "$(git rev-parse HEAD^{tree})" \
  --commit-source ci --image-tag leafreef-postgres-preview:ci \
  --local-image-id "$(cat release/evidence/local-image-id.txt)" \
  --generated-at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  --junit-dir release/evidence/junit \
  --out release/evidence/release-manifest.json

# تحقق
python release/validate_release_manifest.py release/evidence/release-manifest.json \
  --mode ci --evidence-root release/evidence/junit

# اختبارات الأدوات
python -m unittest discover -s release/tests
```

## قواعد لا تُخترق

1. **لا قيمة مُختلقة**: أي نسخة أو hash أو digest غير متاح يُكتب `null` مع مانع صريح.
2. **fail-closed**: manifest يدّعي اكتمالًا وهو ناقص = فشل تحقق، لا تحذير.
3. **لا hash دائري**: ملف الـmanifest داخل `release/evidence/` وهو مستثنى من البصمة، وvalidator يرفض أي حقل يشير إلى الـmanifest نفسه.
4. **لا أسرار ولا بيانات عملاء**: أسماء الحقول والقيم تُفحص قبل الاعتماد.
5. **لا تغيير في سلوك الصورة**: تعديل Dockerfile يقتصر على `ARG`/`LABEL`، ونفس أوامر البناء والتشغيل.

## TECH-003A R2 — قيود التأهيل

- `jsonschema==4.26.0` مطلوب في بيئة أدوات الإصدار فقط؛ لا يُثبّت في التطبيق. لا يزال قفل الأدوات غير مكتمل.
- تُزال النصوص الحرة من JUnit المرفوع (stdout/stderr/traceback/properties)، وتبقى أسماء الاختبارات والنتائج والعدادات؛ لا تُرفع الملفات الخام عند فشل التنقية. لا يمكن لقواعد regex ضمان حذف كل قيمة حساسة غير معروفة من أسماء الاختبارات. استخدم fixtures اصطناعية فقط.
- `artifact_inventory.py` يفحص تصدير المصدر المجمد (بدون `.git` أو caches أو evidence)؛ نفّذ الاختبارات على نسخة مؤقتة.
- التأهيل يبني `Dockerfile.postgres-preview` مرة واحدة ويقيس هوية الصورة ومحتوى التطبيق. الصورة لا تُنشر ولا تُحفظ كـ image tar في هذه الدفعة، لذلك لا يزال ترقية نفس الصورة خارج CI غير متاح.
- `ci/evidence_bundle.py collect` يطلب معرفي تشغيل main/push ناجحين لنفس commit وtree ويطابق بصمات ZIP من GitHub ونتائج كل job ومحاولة التشغيل. لا ينفذ محتوى artifacts. لا يَقبل PR merge SHA كإصدار main. اجمع الأدلة من checkout نظيف، والمخرج خارجه.
- عشرة تقارير إلزامية: السبعة الأصلية + notifications (15) + ops (13) + notification mobile browser (1). لا تغيير لأسماء الفحوص الخمسة.
- النسخ المثبتة المرصودة في runtime-lock.json ليست hashes موثوقة للحزم. `complete=false` باقٍ لجميع الأقفال.
- `--mode release` محجوب عمدًا حتى تُضاف أدلة إعادة بناء مستقلة ويُغلق قفل الاعتماديات وهوية الصور. نجاح الأدوات أو تجميع CI لا يعني Release Ready.
