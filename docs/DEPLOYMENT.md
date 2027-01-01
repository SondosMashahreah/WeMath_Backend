# النشر عبر Render

هذه وصفة تشغيل مبنية على ملفات المشروع. قارنها بلوحة الخدمة قبل التغيير. وجود سكربت لا يثبت تشغيله في الإنتاج.

## قبل الدمج

استخدم staging لبيئة اختبار مستقلة وmain للإنتاج. افحص الاختبارات والاعتماديات، وسجّل SHA الحالي لكل مستودع ونسخة Alembic وآخر نسخة احتياطية مجرّبة. اختبر الترحيلات على نسخة منعزلة. رتّب التغييرات ليبقى الباك متوافقًا مع الواجهة السابقة أثناء النشر.

## خدمة Python

- بيئة Linux وPython 3.12. أمر البناء المقترح عند استخدام القفل هو python -m pip install -r requirements.txt -c ops/runtime.lock. أمر البدء المحمي هو sh ops/start.sh. يسبق الترحيل فحص python -m ops.preflight ثم ترقية Alembic وبدء Uvicorn. اضبط مسار الفحص على /api/health واختبر GET.
- عيّن WM_ENV إلى production أو staging. ضع FRONTEND_URL كأصل HTTPS كامل، وWM_EXPECTED_FRONTEND_HOST كاسم مضيف فقط. في الإنتاج الحالي القيمتان https://wemath.onrender.com وwemath.onrender.com.
- صيغة الاتصال postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB?sslmode=require. خزّنها في DATABASE_URL وحدّد WM_DB_HOST وWM_DB_USER وWM_DB_NAME بالقيم المطابقة. استخدم اتصالًا ملائمًا للترحيلات ورمّز محارف كلمة المرور الخاصة. لا تضع عنوان القاعدة في Git.
- اضبط JWT_SECRET_KEY مستقلًا لكل بيئة. WM_CONCURRENCY الافتراضي 64. راقب اتصالات PostgreSQL مع زيادة عدد العمال. يبدأ عامل المهام مع كل عملية. لا تزد العدد دون اختبار التزامن.
- في staging عيّن WM_PRODUCTION_PROJECT_REF، واستخدم مشروعًا آخر وCMS_STORAGE=database وبريدًا محليًا. اترك مفاتيح المزوّدين الحية فارغة. لا تنسخ أسرار الإنتاج.
- في الإنتاج اضبط CMS_STORAGE=supabase وSUPABASE_URL وSUPABASE_SECRET_KEY وSUPABASE_BUCKET عند استخدام التخزين الخاص. اضبط R2 للفيديو حسب الحساب. قبل MEDIA_SCAN_REQUIRED=true شغّل clamd في شبكة خاصة واختبر حدوده وفشل الاتصال. الافتراضي المحلي لا يفحص البرمجيات الخبيثة.
- لتشغيل Algo المباشر استخدم OPENAI_API_KEY على الخادم فقط. مسار n8n بديل عند غياب إعداد OpenAI ويحتاج عنوانًا وسرًا. راجع SMTP وWM_ALERT_EMAIL. اضبط WM_PRIVACY_OPERATOR وWM_PRIVACY_EMAIL في بيئة العملية. لا تضع WM_PRIVACY_REVIEWED=1 قبل الاعتماد الفعلي.

## الواجهة والفحص

اتبع [دليل الواجهة](https://github.com/SondosMashahreah/WeMath_Frontend/blob/main/docs/DEPLOYMENT.md). ادمج الباك ثم الواجهة عند اعتمادها عليه. قارن رقم الـcommit المعروض في Render مع main. إذا لم يبدأ النشر التلقائي افحص الفرع ونتائج CI ثم استخدم Manual Deploy للإصدار المقصود.

~~~powershell
$env:SERVICE_URL="https://wemath-backend.onrender.com"
python -m ops.release api
Remove-Item Env:SERVICE_URL
~~~

يفحص الأمر الصحة واتصال القاعدة والكتب دون إطلاق نشر. افحص كذلك تسجيل الدخول وفتح درس ومرفق. إذا فشل التحقق طبّق [خطة الرجوع](RECOVERY.md).
