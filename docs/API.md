# الربط مع الخادم

محليًا افتح [Swagger](http://127.0.0.1:8100/docs) أو [ReDoc](http://127.0.0.1:8100/redoc). يخفي التطبيق المخطط في وضع الإنتاج. عنوان الإنتاج الحالي https://wemath-backend.onrender.com والبادئة /api. لا تضف /v1. راجع [الفهرس](ENDPOINTS.md) و[المخطط](openapi.json) لأسماء الحقول والأنواع. بعض الردود غير مقيّدة بنموذج مفصّل، لذلك راجع الاختبار المقابل عند تعديلها.

## تجربة مع حساب طالب محلي

أنشئ حسابًا تجريبيًا من الواجهة. شغّل في PowerShell. لا تنسخ التوكن في سجل بلاغ.

~~~powershell
$base = "http://127.0.0.1:8100/api"
$cred = Get-Credential -Message "Local student username and password"
$body = @{username=$cred.UserName; password=$cred.GetNetworkCredential().Password} | ConvertTo-Json
try {
    $session = Invoke-RestMethod "$base/auth/login" -Method Post -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes($body))
    $headers = @{Authorization="Bearer $($session.access_token)"}
    Invoke-RestMethod "$base/auth/me" -Headers $headers | Select-Object roles
    Invoke-RestMethod "$base/ai/student/exam" -Headers $headers
    Invoke-RestMethod "$base/auth/logout" -Method Post -Headers $headers
} finally {
    Remove-Variable cred,body,session,headers -ErrorAction SilentlyContinue
}
~~~

خدمة /auth/token تستقبل حقول نموذج OAuth2. للمعلم مسار /platform/teachers/login وجلسة منفصلة. لا تحدد هوية الطالب من جسم طلب التقدم. معرّف الطفل في مسارات الأهل يخضع للتحقق من الربط.

## اتفاقية التعامل

- اقرأ X-Request-ID لتتبّع الطلب وX-API-Version للإصدار. خطأ التطبيق المعتاد يحمل detail وcode وrequest_id. قد تعيد طبقة الاستضافة جسمًا مختلفًا.
- 401 يتطلب جلسة صالحة. عند 403 راجع الدور والملكية. عند 404 حدّث القائمة. عند 409 احتفظ بتعديلاتك واقرأ الإصدار الأحدث قبل الدمج. 413 للحجم و415 للنوع و422 للحقول.
- عند 429 احترم Retry-After إن وُجد. عند 502 أو 503 أو 504 وفّر إعادة محاولة مقصودة. لا تكرر إرسال اختبار أو نشر مادة تلقائيًا.
- يستخدم إنشاء مسودة CMS الحقل create_key عند تزويده. احتفظ بنفس المفتاح لنفس الإنشاء عند فقد الاستجابة. تعتمد التعديلات وتغيير الحالة على version. لا تفترض هذه الخاصية لكل POST.
- لإرسال سؤال طالب استخدم POST /api/ai/student/chat مع جلسة الطالب وجسم مثل {"message":"اشرح جمع الكسور","history":[]}. الرد الخاص private_reply لا يدخل السجل الخارجي. إذا وصل exam_locked اعرض رسالة المنع. قد يستهلك الاتصال الفعلي رصيدًا.

## تحديث المراجع

من جذر الباك، في بيئة التطوير، شغّل python -m scripts.documentation17 ثم python -m scripts.documentation17 --check. راجع التغييرات في الملفات الثلاثة قبل الالتزام. للتصدير المنفصل استخدم python -m scripts.export_openapi مع اسم ملف خارج المستودع. لا تنشر نسخًا من بيانات الطلاب على أنها أمثلة.
