from io import BytesIO
from zipfile import ZipFile, BadZipFile
from urllib.parse import quote
from starlette.concurrency import run_in_threadpool
from app.auth.dependencies import require_roles
from . import storage, r2_video
from .catalog import MODULES, PARENT_MODULES, TEACHER_LIBRARY
from .models import Content
import re
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from sqlalchemy import delete, func, select
from app.core.config import settings
from app.db.database import get_db
from .api import staff
from . import service
from .models import MediaAsset, PublishedMedia, Workspace, PublishedResource
from .catalog import TEACHER_TYPES
from app.platform.auth import teacher_required

router = APIRouter(tags=['Content media'])
router.include_router(r2_video.router)
MEDIA_MODULES = set(MODULES)
MAX_VIDEO = 64 * 1024 * 1024
HTML_MODULES = {"parent_games", "student_library", "game", "activity", "story_video"}
MAX_HTML = 10 * 1024 * 1024
MAX_IMAGE = 8 * 1024 * 1024


OFFICE = {'docx':'word/document.xml', 'xlsx':'xl/workbook.xml', 'pptx':'ppt/presentation.xml'}


def mp3_frame(data, offset):
    # ISO MPEG Layer III header. Verify a second frame at the computed boundary.
    if offset + 4 > len(data):
        return 0
    a, b, c, _ = data[offset:offset + 4]
    version, rate, frequency = (b >> 3) & 3, c >> 4, (c >> 2) & 3
    if a != 255 or b & 0xE6 != 0xE2 or version == 1 or rate in (0, 15) or frequency == 3:
        return 0
    rates = (0,32,40,48,56,64,80,96,112,128,160,192,224,256,320) if version == 3 else (
        0,8,16,24,32,40,48,56,64,80,96,112,128,144,160)
    hz = (44100,48000,32000)[frequency] // {3:1, 2:2, 0:4}[version]
    return (144000 if version == 3 else 72000) * rates[rate] // hz + ((c >> 1) & 1)


def valid_mp3(data):
    offset = 0
    if data.startswith(b'ID3') and len(data) >= 10:
        for byte in data[6:10]:
            if byte > 127:
                return False
            offset = offset * 128 + byte
        offset += 10
    for _ in range(2):
        length = mp3_frame(data, offset)
        if not length:
            return False
        offset += length
    return offset <= len(data)


def identify(data, filename=''):
    if filename.lower().endswith('.mp3'):
        if not valid_mp3(data):
            raise HTTPException(415, 'ملف MP3 غير صالح')
        return 'audio', 'audio/mpeg'
    suffix = filename.rsplit('.', 1)[-1].lower()
    if filename.lower().endswith(('.html', '.htm')):
        if len(data) > MAX_HTML:
            raise HTTPException(413, 'حد ملف HTML هو 10 ميغابايت')
        try:
            source = data.decode('utf-8-sig')
        except UnicodeDecodeError:
            raise HTTPException(422, 'احفظ ملف HTML بترميز UTF-8') from None
        if '\x00' in source or not re.search(r'<(?:html|head|body|main|section|div|p|h[1-6]|article|canvas|svg|script|img|button)\b[^>]*>', source, re.I):
            raise HTTPException(422, 'اختر ملف HTML يحتوي على عناصر الصفحة')
        # Serve as inert bytes. Only the isolated frontend player runs the document.
        return 'html', 'application/octet-stream'
    if data.startswith(b'PK\x03\x04') and suffix in OFFICE and len(data) <= 25*1024*1024:
        try:
            with ZipFile(BytesIO(data)) as z:
                names = z.namelist()
                if ('[Content_Types].xml' in names and OFFICE[suffix] in names and
                    len(names) <= 5000 and sum(i.file_size for i in z.infolist()) <= 200*1024*1024 and
                    not any(i.flag_bits & 1 or i.filename.lower().endswith('vbaproject.bin') for i in z.infolist())):
                    return 'document', 'application/octet-stream'
        except (BadZipFile, ValueError):
            pass
    if data.startswith(b'%PDF-') and b'%%EOF' in data[-2048:]:
        return 'document', 'application/pdf'
    if data.startswith(b'\x89PNG\r\n\x1a\n'): return 'image', 'image/png'
    if data.startswith(b'\xff\xd8\xff'): return 'image', 'image/jpeg'
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP': return 'image', 'image/webp'
    if len(data) >= 12 and data[4:8] == b'ftyp' and data[8:12] in (b'isom', b'iso2', b'mp41', b'mp42', b'avc1', b'M4V '): return 'video', 'video/mp4'
    if data.startswith(b'\x1a\x45\xdf\xa3') and b'webm' in data[:4096]: return 'video', 'video/webm'
    raise HTTPException(415, 'الملفات المدعومة: PDF، DOCX، XLSX، PPTX، PNG، JPEG، WebP، MP4، WebM')


def validate_media(db, workspace_id, module, payload, publishing=False):
    for key in payload.get('word_sources', []):
        if not re.fullmatch(r'[a-f0-9-]{36}', key):
            raise HTTPException(422, 'معرّف المستند غير صالح')
        asset = db.get(MediaAsset, key)
        if not asset or (asset.workspace_id, asset.module) != (workspace_id,module) or not asset.filename.lower().endswith('.docx'):
            raise HTTPException(422, 'مستند المصدر غير متاح لهذه اللوحة')
    refs = payload.get('media', [])
    if refs and module not in MEDIA_MODULES: raise HTTPException(422, 'الوسائط غير متاحة لهذا القسم')
    ids = [ref['asset_id'] for ref in refs]
    if len(ids) != len(set(ids)): raise HTTPException(422, 'لا تكرر نفس الملف داخل المادة')
    for ref in refs:
        asset = db.get(MediaAsset, ref['asset_id'])
        if not asset or (asset.workspace_id, asset.module, asset.kind) != (workspace_id, module, ref['kind']):
            raise HTTPException(422, 'الملف غير موجود أو لا ينتمي إلى لوحة وقسم المادة')
        if asset.kind == 'html' and module not in HTML_MODULES:
            raise HTTPException(422, 'هذا القسم لا يدعم HTML')
        if asset.kind == 'document':
            ref['extension'] = 'pdf' if asset.mime == 'application/pdf' else asset.filename.rsplit('.', 1)[-1].lower()
        if publishing and asset.kind == 'image' and not ref['alt'].strip():
            raise HTTPException(422, 'أضف وصفًا بديلًا لكل صورة قبل النشر')


@router.post('/api/cms/media', status_code=201)
async def upload(request: Request, workspace_id: int, module: str, filename: str = Query(max_length=180), user=Depends(staff), db=Depends(get_db)):
    service.workspace_access(db, user, workspace_id, module)
    if module not in MEDIA_MODULES: raise HTTPException(422, 'القسم لا يدعم رفع الوسائط')
    audio = filename.lower().endswith('.mp3')
    if audio and module != 'student_library':
        raise HTTPException(422, 'الصوت متاح في مكتبة الطالب فقط')
    html = filename.lower().endswith(('.html', '.htm'))
    if html and module not in HTML_MODULES:
        raise HTTPException(422, 'هذا القسم لا يدعم ملفات HTML')
    content = bytearray()
    async for chunk in request.stream():
        if audio and len(content) + len(chunk) > 25*1024*1024:
            raise HTTPException(413, 'حد الصوت 25 ميغابايت')
        if html and len(content) + len(chunk) > MAX_HTML:
            raise HTTPException(413, 'حد ملف HTML هو 10 ميغابايت')
        if len(content) + len(chunk) > MAX_VIDEO: raise HTTPException(413, 'الحد الأقصى للفيديو 64 ميغابايت والصورة 8 ميغابايت')
        content.extend(chunk)
    kind, mime = identify(content, filename)
    if (module == 'student_library' or module in TEACHER_LIBRARY) and kind == 'video':
        raise HTTPException(422, 'ارفعي الفيديو في قسم الفيديو')
    if kind == 'document' and not ((module == 'student_library' or module in TEACHER_LIBRARY) and mime == 'application/pdf') and len(content) > 25*1024*1024: raise HTTPException(413, 'حد المستند 25 ميغابايت')
    if module == 'film' and kind != 'video': raise HTTPException(422, 'اختر ملف فيديو')
    if module == 'worksheet' and kind == 'video': raise HTTPException(422, 'اختر صورة أو مستندًا')
    if kind == 'image' and len(content) > MAX_IMAGE: raise HTTPException(413, 'الحد الأقصى للصورة 8 ميغابايت')
    # Serialize quota checks per workspace; uploaded files remain private until publication.
    db.scalar(select(Workspace).where(Workspace.id == workspace_id).with_for_update())
    used = db.scalar(select(func.coalesce(func.sum(MediaAsset.size), 0)).where(MediaAsset.workspace_id == workspace_id, ~r2_video.in_r2()))
    if used + len(content) > settings.CMS_MEDIA_WORKSPACE_MB * 1024 * 1024:
        raise HTTPException(413, 'مساحة ملفات هذه اللوحة ممتلئة. تواصل مع الأدمن.')
    asset = MediaAsset(id=str(uuid4()), workspace_id=workspace_id, module=module, author_id=user.id,
                       filename=filename.replace('\\', '/').split('/')[-1], kind=kind, mime=mime, size=len(content), data=bytes(content))
    if module in TEACHER_LIBRARY and r2_video.configured():
        await run_in_threadpool(store_teacher_file, asset)
        asset.data = TEACHER_MARKER
    elif settings.CMS_STORAGE == 'supabase':
        await run_in_threadpool(storage.store, asset, bytes(content))
        asset.data = b''
    db.add(asset)
    service.audit(db, user, 'media.upload', asset.id)
    db.commit()
    return {'asset_id': asset.id, 'kind': kind, 'filename': asset.filename, 'size': asset.size, 'alt': '', 'caption': '', 'extension': (('pdf' if mime == 'application/pdf' else filename.rsplit('.',1)[-1].lower()) if kind=='document' else '')}


def media_response(asset, request):
    if asset.kind == r2_video.PENDING:
        raise HTTPException(404, 'لم يكتمل رفع الفيديو')
    if asset.kind == 'video' and asset.data == r2_video.MARKER:
        return r2_video.playback(asset, request)
    size = asset.size
    start, end, status = 0, size - 1, 200
    headers = {'Accept-Ranges': 'bytes', 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', 'Content-Security-Policy': "default-src 'none'"}
    if asset.kind == 'html':
        headers['Content-Disposition'] = 'attachment; filename=lesson.txt'
    if asset.kind == 'document':
        name = asset.filename.rsplit('.', 1)[0] + '.pdf' if asset.mime == 'application/pdf' else asset.filename
        headers['Content-Disposition'] = "attachment; filename*=UTF-8''" + quote(name, safe='')
    range_value = request.headers.get('range')
    if range_value:
        match = re.fullmatch(r'bytes=(\d*)-(\d*)', range_value)
        if not match or not any(match.groups()): return Response(status_code=416, headers={**headers, 'Content-Range': f'bytes */{size}'})
        left, right = match.groups()
        if left: start, end = int(left), min(int(right), size - 1) if right else size - 1
        else: start = max(0, size - int(right))
        if start > end or start >= size or (not left and int(right) == 0): return Response(status_code=416, headers={**headers, 'Content-Range': f'bytes */{size}'})
        status = 206
        headers['Content-Range'] = f'bytes {start}-{end}/{size}'
    headers['Content-Length'] = str(end - start + 1)
    reader = read_teacher_file if asset.module in TEACHER_LIBRARY and asset.data == TEACHER_MARKER else storage.read
    return Response(content=reader(asset, start, end), status_code=status, media_type=asset.mime, headers=headers)


@router.get('/api/cms/media/{asset_id}')
def private_media(asset_id: str, request: Request, user=Depends(staff), db=Depends(get_db)):
    asset = db.get(MediaAsset, asset_id)
    if not asset: raise HTTPException(404, 'الملف غير موجود')
    service.workspace_access(db, user, asset.workspace_id, asset.module)
    return media_response(asset, request)


@router.get('/api/learning/library/media/{asset_id}')
def library_file(asset_id: str, request: Request, user=Depends(require_roles('student')), db=Depends(get_db)):
    from .student_library import authorize_file
    authorize_file(db, user.id, asset_id)
    asset = db.get(MediaAsset, asset_id)
    if not asset or asset.module != 'student_library':
        raise HTTPException(404, 'الملف غير موجود')
    return media_response(asset, request)


@router.get('/api/media/{asset_id}')
def public_media(asset_id: str, request: Request, db=Depends(get_db)):
    teacher_ids = select(PublishedResource.content_id).where(PublishedResource.resource_type.in_((*TEACHER_TYPES, "class_activity")))
    private_ids = select(Content.id).where(Content.module.in_((*PARENT_MODULES, *TEACHER_LIBRARY, 'student_library')))
    if not db.scalar(select(PublishedMedia.asset_id).where(
            ~PublishedMedia.content_id.in_(private_ids),
            PublishedMedia.asset_id == asset_id, ~PublishedMedia.content_id.in_(teacher_ids)).limit(1)):
        raise HTTPException(404, 'الملف غير منشور')
    asset = db.get(MediaAsset, asset_id)
    if not asset: raise HTTPException(404, 'الملف غير موجود')
    return media_response(asset, request)


def publish_media(db, row):
    db.execute(delete(PublishedMedia).where(PublishedMedia.content_id == row.id))
    for ref in row.payload.get('media', []): db.add(PublishedMedia(content_id=row.id, asset_id=ref['asset_id']))


@router.get('/api/platform/teachers/lesson-media/{asset_id}')
def lesson_media(asset_id: str, request: Request, user=Depends(teacher_required), db=Depends(get_db)):
    allowed = db.scalar(select(PublishedMedia.asset_id).join(
        PublishedResource, PublishedResource.content_id == PublishedMedia.content_id
    ).where(PublishedMedia.asset_id == asset_id, PublishedResource.resource_type.in_(TEACHER_TYPES)).limit(1))
    asset = db.get(MediaAsset, asset_id) if allowed else None
    if not asset:
        raise HTTPException(404, 'الملف غير منشور')
    return media_response(asset, request)


@router.get('/api/parents/material-media/{asset_id}')
def family_file(asset_id: str, request: Request, user=Depends(require_roles('parent')), db=Depends(get_db)):
    allowed = db.scalar(select(PublishedMedia.asset_id).join(Content, Content.id == PublishedMedia.content_id)
                        .where(PublishedMedia.asset_id == asset_id, Content.module.in_(PARENT_MODULES)).limit(1))
    asset = db.get(MediaAsset, asset_id) if allowed else None
    if not asset:
        raise HTTPException(404, 'الملف غير منشور')
    return media_response(asset, request)


# Two bytes cannot be a valid image or office document.
TEACHER_MARKER = b'T2'


def teacher_object(asset):
    return dict(Bucket=settings.R2_BUCKET, Key='teacher/' + storage.object_key(asset))


@r2_video.storage_errors
def store_teacher_file(asset):
    r2_video.client().put_object(**teacher_object(asset), Body=asset.data, ContentType=asset.mime)


@r2_video.storage_errors
def read_teacher_file(asset, start, end):
    response = r2_video.client().get_object(**teacher_object(asset), Range=f'bytes={start}-{end}')
    stream = response['Body']
    try:
        data = stream.read()
    finally:
        stream.close()
    if len(data) != end - start + 1:
        raise HTTPException(502, 'الملف غير مكتمل')
    return data


@router.get('/api/platform/teachers/materials')
def teacher_materials(book: str, unit: str = '', lesson: str = '',
                      user=Depends(teacher_required), db=Depends(get_db)):
    from .teacher_library import listing
    return listing(db, book, unit, lesson)


@router.get('/api/platform/teachers/materials/media/{asset_id}')
def teacher_file(asset_id: str, request: Request, user=Depends(teacher_required), db=Depends(get_db)):
    from .teacher_library import has_file
    asset = db.get(MediaAsset, asset_id)
    if not asset or asset.module not in TEACHER_LIBRARY or not has_file(db, asset):
        raise HTTPException(404, 'الملف غير متاح')
    return media_response(asset, request)
