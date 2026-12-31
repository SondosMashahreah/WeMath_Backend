"""Private R2 multipart video uploads. No file bytes pass through the API on upload."""
import json
import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache, wraps
from typing import Literal
from uuid import uuid4

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import and_, case, func, or_, select, text

from app.core.config import settings
from app.db.database import get_db
from . import service, antivirus
from .upload_policy import check_name
from .dependencies import staff
from .catalog import MODULES
from .models import MediaAsset as Asset

router = APIRouter(prefix='/api/cms/r2')
PART = 10 * 1024 * 1024
MAX_FILE = 2_000_000_000
CAP = 9_000_000_000
# Existing data is either empty (Supabase) or a validated file. No valid
# video is two bytes long. Pending rows are never valid media references.
MARKER = b'R2'
PENDING = 'r2_pending'


def in_r2():
    return or_(Asset.kind == PENDING, and_(Asset.kind == 'video',
        case((func.length(Asset.data) == len(MARKER), Asset.data == MARKER), else_=False)))


def configured():
    return bool(settings.R2_ACCESS_KEY_ID and settings.R2_SECRET_ACCESS_KEY and
                (settings.R2_ACCOUNT_ID or settings.R2_ENDPOINT_URL))


@lru_cache(maxsize=1)
def client():
    account = settings.R2_ACCOUNT_ID.strip()
    endpoint = settings.R2_ENDPOINT_URL.strip().rstrip('/') or f'https://{account}.r2.cloudflarestorage.com'
    if settings.R2_BUCKET and endpoint.endswith('/'+settings.R2_BUCKET):
        endpoint = endpoint.rsplit('/',1)[0]
    match = re.fullmatch(r'https://([a-f0-9]{32})(?:\.(?:eu|fedramp))?\.r2\.cloudflarestorage\.com', endpoint)
    if not configured() or not match or (account and account != match[1]) or not settings.R2_BUCKET:
        raise HTTPException(503, 'تحققي من إعدادات R2 في خدمة الباك')
    return boto3.client('s3', region_name='auto', endpoint_url=endpoint,
        aws_access_key_id=settings.R2_ACCESS_KEY_ID.strip(),
        aws_secret_access_key=settings.R2_SECRET_ACCESS_KEY.strip(),
        config=Config(signature_version='s3v4', s3={'addressing_style':'path'},
                      request_checksum_calculation='when_required', response_checksum_validation='when_required',
                      connect_timeout=5, read_timeout=20, retries={'total_max_attempts':2}))


def storage_errors(fn):
    @wraps(fn)
    def checked(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (BotoCoreError, ClientError) as exc:
            if isinstance(exc, ClientError) and exc.response['Error']['Code'] in ('AccessDenied', 'InvalidAccessKeyId', 'SignatureDoesNotMatch'):
                raise HTTPException(503, 'راجعي صلاحيات ومفاتيح R2 في الباك') from None
            raise HTTPException(503, 'تعذّر الاتصال بتخزين الفيديو. اختاري الملف نفسه للاستكمال.') from None
    return checked


def obj(a):
    return dict(Bucket=settings.R2_BUCKET, Key=f'videos/{a.workspace_id}/{a.id}')


def multipart(a):
    return dict(**obj(a), UploadId=json.loads(a.data)['upload'])


def guard(db, user, workspace, module):
    if module not in MODULES or module == 'worksheet' or MODULES[module].get('teacherLibrary'):
        raise HTTPException(422, 'هذا القسم لا يقبل الفيديو')
    service.workspace_access(db, user, workspace, module)


def owned(db, user, uid):
    a = db.scalar(select(Asset).where(Asset.id == uid, Asset.author_id == user.id).with_for_update())
    if not a or not (a.kind == PENDING or (a.kind == 'video' and a.data == MARKER)):
        raise HTTPException(404, 'جلسة الرفع غير متاحة')
    guard(db, user, a.workspace_id, a.module)
    return a


def quota(db):
    rows = db.execute(select(Asset.kind, func.sum(Asset.size)).where(in_r2()).group_by(Asset.kind))
    sizes = dict(rows.all())
    used, reserved = int(sizes.get('video', 0)), int(sizes.get(PENDING, 0))
    return dict(used=used, reserved=reserved, free=max(0, CAP-used-reserved), limit=CAP)


def missing(exc):
    return exc.response['Error']['Code'] in ('NoSuchUpload', '404', 'NoSuchKey', 'NotFound')


def discard(db, a):
    try:
        client().abort_multipart_upload(**multipart(a))
    except ClientError as exc:
        if not missing(exc):
            raise
    # Also remove an object completed just before a lost API response.
    client().delete_object(**obj(a))
    db.delete(a)


@router.get('/usage')
def usage(workspace_id: int, module: str, user=Depends(staff), db=Depends(get_db)):
    guard(db, user, workspace_id, module)
    mine = db.scalars(select(Asset).where(Asset.author_id == user.id, Asset.kind == PENDING,
                         Asset.workspace_id == workspace_id, Asset.module == module))
    return dict(enabled=configured(), **quota(db), pending=[
        dict(id=a.id, filename=a.filename, size=a.size) for a in mine])


class Start(BaseModel):
    workspace_id: int
    module: str
    filename: str = Field(min_length=1, max_length=180)
    size: int = Field(gt=0, le=MAX_FILE)
    mime: Literal['video/mp4','video/webm']
    fingerprint: str = Field(pattern='^[0-9a-f]{64}$')


def result(a):
    return dict(asset_id=a.id, kind='video', filename=a.filename, size=a.size, alt='', caption='')


def parts(a):
    try:
        return client().list_parts(**multipart(a), MaxParts=1000).get('Parts', [])
    except ClientError as exc:
        if not missing(exc):
            raise
        try:
            client().head_object(**obj(a))
            return None  # object exists, finalize the DB transaction on retry
        except ClientError as head:
            if not missing(head):
                raise
            db_message = 'انتهت جلسة الرفع. ألغِي الحجز المعلّق واختاري الملف مجددًا.'
            raise HTTPException(410, db_message) from None


def expected(a, n):
    return min(PART, a.size - (n-1)*PART)


@router.post('/start')
@storage_errors
def start(body: Start, user=Depends(staff), db=Depends(get_db)):
    guard(db, user, body.workspace_id, body.module)
    check_name(body.filename)
    if settings.MEDIA_SCAN_REQUIRED and body.size > settings.CLAMD_MAX_BYTES:
        raise HTTPException(413, 'حجم الفيديو أكبر من حد الفحص الأمني.')
    filename = body.filename.replace('\\','/').split('/')[-1]
    if not filename.lower().endswith('.'+body.mime.split('/')[1]):
        raise HTTPException(422, 'اختاري فيديو MP4 أو WebM بالامتداد الصحيح')
    s3 = client()
    # Serialize reservations across workspaces, including multiple Render workers.
    if db.get_bind().dialect.name == 'postgresql':
        db.execute(text('SELECT pg_advisory_xact_lock(783017211)'))
    cutoff = datetime.now(timezone.utc)-timedelta(days=7)
    expired = db.scalars(select(Asset).where(Asset.kind == PENDING, Asset.created_at < cutoff)
                         .limit(3).with_for_update(skip_locked=True)).all()
    for old in expired:
        discard(db, old)
    db.flush()
    candidates = db.scalars(select(Asset).where(Asset.kind == PENDING,
        Asset.workspace_id == body.workspace_id, Asset.module == body.module,
        Asset.author_id == user.id, Asset.size == body.size, Asset.mime == body.mime).with_for_update())
    for a in candidates:
        if json.loads(a.data)['fingerprint'] == body.fingerprint:
            uploaded = parts(a)
            done = [p['PartNumber'] for p in uploaded or [] if p['Size'] == expected(a, p['PartNumber'])]
            response = dict(id=a.id, done=done, part_size=PART, finalize=uploaded is None)
            db.commit()
            return response
    if body.size > quota(db)['free']:
        db.commit()
        raise HTTPException(413, 'تجاوزت مساحة الفيديو المتاحة. راجعي الحجوزات المعلّقة.')
    uid = str(uuid4())
    a = Asset(id=uid, author_id=user.id, workspace_id=body.workspace_id, module=body.module,
              filename=filename, kind=PENDING, mime=body.mime, size=body.size)
    created = s3.create_multipart_upload(**obj(a), ContentType=a.mime, CacheControl='private, no-store')
    a.data = json.dumps(dict(upload=created['UploadId'], fingerprint=body.fingerprint)).encode()
    cleanup = multipart(a)
    try:
        db.add(a)
        db.commit()
    except Exception:
        db.rollback()
        s3.abort_multipart_upload(**cleanup)
        raise
    return dict(id=uid, done=[], part_size=PART, finalize=False)


@router.post('/{uid}/part/{number}')
@storage_errors
def sign(uid: str, number: int, user=Depends(staff), db=Depends(get_db)):
    a = owned(db, user, uid)
    size = expected(a, number)
    if a.kind != PENDING or number < 1 or size <= 0:
        raise HTTPException(409, 'الجزء المطلوب غير متاح')
    url = client().generate_presigned_url('upload_part', ExpiresIn=900,
        Params=dict(**multipart(a), PartNumber=number, ContentLength=size))
    return JSONResponse({'url':url}, headers={'Cache-Control':'no-store'})


@router.post('/{uid}/complete')
@storage_errors
def complete(uid: str, user=Depends(staff), db=Depends(get_db)):
    a = owned(db, user, uid)
    if a.kind == 'video':
        return result(a)
    s3 = client()
    uploaded = parts(a)
    if uploaded is not None:
        if len(uploaded) != (a.size+PART-1)//PART or any(
                p['PartNumber'] != i or p['Size'] != expected(a, i) for i,p in enumerate(uploaded,1)):
            raise HTTPException(409, 'لم تكتمل أجزاء الفيديو. اختاري الملف نفسه لاستكماله.')
        s3.complete_multipart_upload(**multipart(a), MultipartUpload={'Parts':[
            dict(PartNumber=p['PartNumber'], ETag=p['ETag']) for p in uploaded]})
    meta = s3.head_object(**obj(a))
    stream = s3.get_object(**obj(a), Range='bytes=0-4095')['Body']
    try:
        header = stream.read(4096)
    finally:
        stream.close()
    from .media import identify
    try:
        if meta['ContentLength'] != a.size or identify(header) != ('video',a.mime):
            raise HTTPException(415)
    except HTTPException:
        s3.delete_object(**obj(a))
        db.delete(a)
        db.commit()
        raise HTTPException(415, 'تعذر التحقق من الفيديو. استخدمي MP4 أو WebM صالحًا.') from None
    if settings.MEDIA_SCAN_REQUIRED:
        stream = s3.get_object(**obj(a))['Body']
        try:
            antivirus.scan(stream.iter_chunks(chunk_size=antivirus.CHUNK), a.size)
        finally:
            stream.close()
    a.kind, a.data = 'video', MARKER
    service.audit(db, user, 'media.upload', a.id)
    response = result(a)
    db.commit()
    return response


@router.delete('/{uid}', status_code=204)
@storage_errors
def cancel(uid: str, user=Depends(staff), db=Depends(get_db)):
    a = owned(db, user, uid)
    if a.kind != PENDING:
        raise HTTPException(409, 'اكتمل الرفع مسبقًا')
    discard(db, a)
    db.commit()
    return Response(status_code=204)


@storage_errors
def playback(a, request):
    url = client().generate_presigned_url('get_object', Params=obj(a), ExpiresIn=settings.R2_PLAYBACK_SECONDS)
    headers = {'Cache-Control':'private, no-store', 'Referrer-Policy':'no-referrer'}
    if request.headers.get('x-wemath-preview') == 'url' and request.url.path.startswith('/api/cms/media/'):
        return JSONResponse({'url':url}, headers=headers)
    return RedirectResponse(url, status_code=307, headers=headers)
