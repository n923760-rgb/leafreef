# نسخة احتياطية خارجية مشفرة — أدوات جاهزة بلا تهيئة موفر

هذه الأدوات تنفّذ الحزمة المشفرة والتحقق منها فقط. **لا** ترفع ملفات، ولا تعدّل VPS، ولا تشغّل مهمة دورية، ولا تفترض مزوداً سحابياً.

## سلسلة العمل

1. يُنشأ bundle محلي موثّق عبر `scripts/postgres_bundle.py create` (يتضمن `database.dump` و`media/` و`private.env` مع `manifest.json` ومجاميع SHA-256).
2. يُشفّر الـbundle بمفتاح متماثل AES-256 عبر GnuPG:
   `python scripts/offsite_backup.py create --bundle backup.zip --key-file /path/offsite.key --output backup.zip.gpg`
   - مفتاح التشفير ملف منفصل بصلاحيات `0600` ولا يُخزّن داخل الأرشيف.
   - الأرشيف الناتج `0600` ولا يُستبدل إن وُجد.
3. التحقق والاستعادة إلى مجلد خاص جديد بصلاحيات `0700`:
   `python scripts/offsite_backup.py verify --archive backup.zip.gpg --key-file /path/offsite.key`
   `python scripts/offsite_backup.py restore --archive backup.zip.gpg --key-file /path/offsite.key --destination /new/private/dir`
   - يفشل التحقق عند تلف الأرشيف أو المفتاح الخاطئ أو عدم تطابق `manifest.json`.
   - استعادة قاعدة البيانات إلى PostgreSQL تبقى خطوة منفصلة (`postgres_bundle.py` + إجراء الاستعادة الموثّق).

## ما يبقى قرار مالك (غير منفّذ)

- اختيار وجهة خارجية منفصلة عن الـVPS وآلية النقل (SSH/rsync/كائنات...) وصلاحيات الحساب الناقل.
- سياسة الاحتفاظ والجدولة وتكلفتها، ومكان حفظ المفتاح خارج المضيف.
- تجربة نقل فعلية + استعادة معزولة على VPS بديل قبل تفعيل أي مهمة دورية.

راجع Issue #47 لمعايير القبول الكاملة. حتى اعتماد ما سبق يبقى التشغيل اليدوي فقط وبدون إرسال أي بيانات.
