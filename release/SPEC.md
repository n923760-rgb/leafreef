# SPEC — عقد هوية الإصدار `leafreef.release-manifest/1`

## 1. المشكلة

كان الـcommit الواحد ينتج صورًا مختلفة: وسم أساس متغيّر، نطاقات اعتماديات مفتوحة بلا hashes، ولا صلة بين الحاوية العاملة وإصدار أو هدف تراجع. الـmanifest هنا يربط سلسلة الهوية كاملة، ويفشل بصوت عالٍ عند أي حلقة مفقودة بدلًا من ملئها بالتخمين.

## 2. سلسلة الهوية

```
source tree ──fingerprint──┐
commit ──tree──────────────┤
Dockerfile ──sha256────────┼──► release-manifest.json ──► local image id ──► (اختياري) registry digest
locks (runtime/dev/test) ──┘
JUnit evidence (7 suites) ─┘
```

كل سهم هو sha256 محسوب من ملف على القرص. لا يوجد سهم يعود إلى الـmanifest (انظر §5).

## 3. خوارزمية البصمة `leafreef-source-sha256/1`

1. تمشيط الشجرة مع تجاهل `.git`, `__pycache__`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`, `node_modules`, `.venv`, `venv`.
2. تجاهل البادئة `release/evidence/` (مخرجات مشتقة من الشجرة نفسها).
3. رفض أي symlink أو عنصر غير عادي (fail-closed).
4. ترتيب المسارات ببايتات UTF-8.
5. لكل ملف: `hash.update(relpath + "\0" + sha256(content) + "\n")`.

النتيجة مستقلة عن موقع الاستخراج وmtime والمستخدم. ليست git tree hash: هي إثبات تطابق محتوى شجرة كاملة، وقد أُعيد إنتاج `3a5dd24d7f7281aebe27e0c8bda4b9740e78e9930137fd6ace7d3bb7522364d4` لمرشح R3.1 المجمد (216 ملفًا) بنفس الخوارزمية.

## 4. حقول الـmanifest

| قسم | الحقول | القاعدة |
| --- | --- | --- |
| `release` | `version`, `tag`, `tagStatus`, `channel` | `tag=null` + `tagStatus=unreleased` عند غياب وسم حقيقي |
| `source` | `commit`, `tree`, `fingerprintAlgorithm`, `fileCount`, `fingerprint`, `excludes` | تُعاد الحسابات في التحقق |
| `build` | `strategy=build-once`, `dockerfile.sha256`, `baseImage.{reference,digest,identityStatus}`, `platform`, `imageTag`, `localImageId`, `registryDigest` | أي digest غير معروف = `null` |
| `dependencies` | `runtime`, `dev`, `test` → `{path, sha256, lockFormat, complete, entryCount}` | ثلاثة صيغ منفصلة |
| `evidence` | `completeness`, `requiredSuites` (7), `suites[{file,sha256,cases,skipped,failures,errors}]`, `unverifiedSuites` | لا suite مخفية |
| `status` | `identity`, `dependencies`, `reproducibility` | مشتقة، لا تُملأ يدويًا |
| `blockers` | `[{id, category, impact}]` | كل `null` له مانع |

## 5. منع الـhash الدائري وhash الذات

- الـmanifest يُكتب في `release/evidence/` المستثنى من البصمة، وإلا لأصبحت بصمته تابعة لنفسها.
- validator يرفض (`V022`) manifest داخل الشجرة غير مغطى بالاستثناءات.
- يرفض (`V020`) أي حقل باسم `manifestSha256`/`selfHash`/`manifestDigest` وأي قيمة تساوي sha256 للملف نفسه.
- يرفض (`V021`) أي قفل يشير إلى الـmanifest، أو يحمل قيمة تساوي sha256 الخاص به.
- القفل قد يhash مدخلاته (`inputs[].sha256`)؛ هذا مسموح لأنه DAG وليس حلقة.

## 6. منع الأسرار وبيانات العملاء

- أسماء حقول ممنوعة: `password`, `token`, `api_key`, `authorization`, `cookie`, `customer_*`, `phone`, `email`, `address`, `card_number`, `cvv` … (`V030`).
- قيم ممنوعة: JWT، مفاتيح AWS/GitHub، `sk-…`، بريد، هاتف دولي، `password=…`، كتلة مفتاح خاص (`V031`).
- نفس القواعد تُستخدم في `sanitize_junit.py` قبل رفع أي دليل.

## 7. الأنماط

| النمط | يشترط | الاستخدام |
| --- | --- | --- |
| `record` | البنية، البصمة، الأقفال، الصدق، الأسرار | توليد محلي/CI مبكر |
| `ci` | `record` + وجود `identity`/`container`/`backup` + مطابقة hashes + عدّادات | بوابة داخل CI |
| `release` | `ci` + هوية كاملة + أقفال كاملة + 7 suites خضراء | بوابة الإصدار (حاليًا BLOCKED) |

## 8. قواعد الصدق (fail-closed)

- `status.identity=complete` مع أي حقل هوية `null` → `V060`.
- `status.dependencies=complete` مع قفل غير مكتمل → `V060`.
- `reproducibility=claimed` بلا هوية وأقفال كاملة → `V061`.
- `evidence.completeness=complete` مع suites غير مُتحققة → `V075`.
- بوابات العدّ محفوظة: `native-postgres=73`, `container=1`, `backup=1` (`V072`).
- `V073`: أي skip يُرفض في suites `native-postgres`, `container`, `backup`, `browser`, `identity`. أما `python`/`node` فتبقيان skips المحكومة بالبيئة (قاعدة/متصفح) ظاهرة في JUnit دون إخفاء، لأنها جزء من العقد المؤهل.

## 9. ما لا يستطيع الـvalidator إثباته

- أنه لا يوجد digest أفضل من `null` (يفترض الصدق في مُدخل CLI).
- أن البناء قابل لإعادة الإنتاج فعلًا؛ يحتاج بناءين متسلسلين ومقارنة digest.
- أن الأدلة التي رفعتها وظائف CI أخرى لم تُعدّل؛ يحتاج تجميع artifacts في manifest واحد.
- سلامة سلسلة توريد الأدوات نفسها (SHA مثبتة للأفعال، لا توقيع للصور).
