"""Only the API talks to the private bucket. Existing inline bytes remain readable."""
import re
from random import uniform
from time import sleep
from uuid import UUID
import httpx
from fastapi import HTTPException
from app.core.config import settings


def request(method, path, **kwargs):
    url = settings.SUPABASE_URL.rstrip('/')
    bucket = settings.SUPABASE_BUCKET
    key = settings.SUPABASE_SECRET_KEY
    if not (re.fullmatch(r'https://[a-z0-9-]+\.supabase\.co', url) and
            re.fullmatch('[a-zA-Z0-9_-]+', bucket) and key.startswith('sb_secret_')):
        raise HTTPException(503, 'راجع إعدادات التخزين الخاصة بالخادم')
    headers = {'apikey': key, **kwargs.pop('headers', {})}
    # One retry for transient read failures only. Uploads may already have committed.
    for attempt in range(2):
        try:
            response = httpx.request(method, url + '/storage/v1/' + path, headers=headers,
                                     timeout=httpx.Timeout(60, connect=5, pool=5),
                                     follow_redirects=False, **kwargs)
            response.raise_for_status()
            return response
        except httpx.HTTPError as error:
            status = error.response.status_code if isinstance(error, httpx.HTTPStatusError) else None
            if status == 413:
                raise HTTPException(413, 'تجاوز الملف الحد المسموح به في Supabase') from None
            transient = isinstance(error, (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadError))
            if not attempt and method == 'GET' and (transient or status in (502, 503, 504)):
                if status and 'retry-after' in error.response.headers:
                    raise HTTPException(503, 'خدمة الملفات مشغولة. حاولي لاحقًا.') from None
                sleep(uniform(0.1, 0.3))
                continue
            if isinstance(error, httpx.TimeoutException) or status == 504:
                raise HTTPException(504, 'انتهت مهلة الاتصال بخدمة الملفات') from None
            raise HTTPException(503, 'تعذّر الوصول إلى مساحة الملفات الخاصة') from None


def object_key(asset):
    return f'cms/{asset.workspace_id}/{UUID(asset.id)}'


def store(asset, content):
    bucket = settings.SUPABASE_BUCKET
    try:
        metadata = request('GET', 'bucket/' + bucket).json()
    except ValueError:
        raise HTTPException(502, 'استجابة التخزين غير صالحة') from None
    if not isinstance(metadata, dict) or metadata.get('public') is not False:
        raise HTTPException(503, 'يجب أن تكون حاوية الملفات خاصة')
    request('POST', f'object/{bucket}/{object_key(asset)}',
            headers={'Content-Type': asset.mime, 'x-upsert': 'false'}, content=content)


def read(asset, start, end):
    if asset.data:
        return asset.data[start:end+1]
    return download(asset, start, end)


def download(asset, start, end):
    path = f'object/authenticated/{settings.SUPABASE_BUCKET}/{object_key(asset)}'
    response = request('GET', path, headers={'Range': f'bytes={start}-{end}'})
    data = response.content if response.status_code == 206 else response.content[start:end+1]
    if len(data) != end-start+1:
        raise HTTPException(502, 'الملف غير مكتمل')
    return data
