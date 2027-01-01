# WE MATH | الخادم

منصة لتعلّم الرياضيات وفق المنهاج الفلسطيني. يدير الخادم الحسابات والدروس والتقييم والنشر ومحادثات Algo. يوجد [مستودع مستقل للواجهة](https://github.com/SondosMashahreah/WeMath_Frontend). احتفظ بالمجلدين متجاورين باسمي WeMath_Backend وWeMath_Frontend لتعمل اختبارات المتصفح بالإعداد الافتراضي.

## البدء على Windows

استخدم Python 3.12 وGit وPostgreSQL 17. تحتاج Docker فقط إذا اخترت تشغيل القاعدة بحاوية. افتح PowerShell داخل المجلد الأب. إذا لديك نسخ محلية تخطَّ الاستنساخ.

~~~powershell
git clone https://github.com/SondosMashahreah/WeMath_Backend.git
git clone https://github.com/SondosMashahreah/WeMath_Frontend.git
Set-Location WeMath_Backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
~~~

على Linux استخدم python3.12 -m venv .venv ثم source .venv/bin/activate. بقية أوامر Python تعمل من جذر الباك. إذا منع PowerShell التفعيل استخدم مسار .\.venv\Scripts\python.exe بدل python.

### مسار أ • إعداد قائم

إذا كان لديك ملف .env لا تستبدله. تأكد أن العنوان محلي قبل تنفيذ أي ترحيل. لتشغيل حاوية المشروع الموجودة استخدم docker start wemath-postgres. إذا استخدمت اسمًا آخر استعمل الاسم الذي أنشأته. خذ نسخة من أي قاعدة فيها بيانات حسب [دليل الاستعادة](docs/RECOVERY.md).

### مسار ب • جهاز جديد وقاعدة فارغة

استخدم حاوية مستقلة بمنفذ محلي شاغر 5433. الأوامر تولد قيمًا عشوائية محلية وتكتب .env بترميز UTF-8 دون BOM. لا تستخدمها في الإنتاج. افحص عدم وجود متغيرات DATABASE_URL وJWT_SECRET_KEY موروثة من جلسة نشر.

~~~powershell
if (Test-Path .env) { throw "Existing .env" }
if ($env:DATABASE_URL -or $env:JWT_SECRET_KEY) { throw "Use a fresh local shell" }
$env:POSTGRES_PASSWORD = python -c "import secrets; print(secrets.token_hex(24))"
try {
    docker run --name wemath-postgres -d -p 127.0.0.1:5433:5432 -e POSTGRES_USER=wemath -e POSTGRES_DB=wemath -e POSTGRES_PASSWORD -v wemath-pg17-dev:/var/lib/postgresql/data postgres:17
    if ($LASTEXITCODE) { throw "Check Docker, port and container name" }
    python -c "import pathlib,os,secrets; t=pathlib.Path('.env.example').read_text(encoding='utf8'); pathlib.Path('.env').open('x',encoding='utf8').write(t.replace('DATABASE_URL=', 'DATABASE_URL=postgresql+psycopg://wemath:'+os.environ['POSTGRES_PASSWORD']+'@127.0.0.1:5433/wemath',1).replace('JWT_SECRET_KEY=', 'JWT_SECRET_KEY='+secrets.token_hex(48),1))"
} finally {
    Remove-Item Env:POSTGRES_PASSWORD -ErrorAction SilentlyContinue
}
docker exec wemath-postgres pg_isready -U wemath -d wemath
~~~

انتظر ظهور accepting connections. إذا أعدت استخدام وحدة تخزين قديمة فهي تحتفظ بكلمة مرورها الأصلية. لا تحذفها لعلاج خطأ اتصال.

## تشغيل الخدمة

~~~powershell
python -c "from app.db.database import engine; u=engine.url; print(u.host,u.port,u.database); assert u.host in ('localhost','127.0.0.1')"
if ($LASTEXITCODE) { throw "Check database target" }
python -m alembic upgrade head
if ($LASTEXITCODE) { throw "Migration failed" }
python -m alembic current
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8100
~~~

افتح [فحص الخادم](http://127.0.0.1:8100/api/health) و[فحص الاتصال](http://127.0.0.1:8100/api/db-health) وتحقق من success ثم [فهرس الكتب](http://127.0.0.1:8100/api/curriculum/catalog). تأكد من وجود كتب. لا تشغل seed.sql أو stamp لمعالجة فشل الترحيل. شغّل الواجهة في نافذة أخرى.

## خريطة الأدلة

| إذا كنت تريد | ابدأ هنا |
|---|---|
| فهم النظام والبيانات | [المعمارية](docs/ARCHITECTURE.md) · [العلاقات والحقول](docs/ERD.md) |
| ربط تطبيق | [API](docs/API.md) · [كل العمليات](docs/ENDPOINTS.md) · [OpenAPI](docs/openapi.json) |
| إدارة المحتوى | [دليل الإدارة](docs/ADMIN_GUIDE.md) · [دليل المستخدم](https://github.com/SondosMashahreah/WeMath_Frontend/blob/main/docs/USER_GUIDE.md) |
| تسليم تعديل | [المساهمة](CONTRIBUTING.md) · [الفحوص](docs/TESTING.md) · [التغييرات](CHANGELOG.md) |
| تشغيل المنصة | [النشر](docs/DEPLOYMENT.md) · [الاستعادة](docs/RECOVERY.md) · [الأمان](SECURITY.md) |
| مراجعة الحقوق | [حالة الترخيص](LICENSE) · [جرد التبعيات](docs/THIRD_PARTY.md) |
