# جرد الكتالوج للقراءة فقط (Issue #40)

`scripts/catalog_inventory.py` يقرأ قاعدة البيانات دون أي كتابة ويعرض أقسام المنتجات وأعدادها وحالة كل منتج دون بيانات عملاء.

- SQLite: `python scripts/catalog_inventory.py --sqlite /path/leafreef.db --format markdown`
- PostgreSQL (معاملة read-only و`search_path` للمخطط المحدد):
  `python scripts/catalog_inventory.py --postgres-url "$LEAFREEF_DATABASE_URL" --schema "$LEAFREEF_PG_SCHEMA" --format json`
- بدون معاملات: يستخدم متغيرات البيئة داخل حاوية التطبيق (`LEAFREEF_DATABASE_URL`/`LEAFREEF_PG_SCHEMA` أو `LEAFREEF_DB`).

المخرجات تشمل: عدد الأقسام/المنتجات، لكل قسم عدّادات (إجمالي، نشط، معطل، مؤرشف، سعر معتمد)، خصائص كل منتج، ومقترحات غير منفّذة (`basics_to_cut`، أقسام فارغة/مخفية). لا ينفّذ أي نقل أو أرشفة؛ تنفيذ #40 يتطلب مراجعة المالك ونسخة احتياطية واستعادة موثّقة أولاً.
