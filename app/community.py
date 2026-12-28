"""Platform publishing and member services."""
from datetime import date, datetime
from zoneinfo import ZoneInfo
from uuid import uuid4
from urllib.parse import urlsplit
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request, Response, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Column, Integer, String, ForeignKey, JSON, Boolean, select, func
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool
from app.db.base import Base
from app.db.database import get_db
from app.auth.dependencies import get_current_user, require_roles
from app.services.auth_service import get_user_roles
from app.models import User
from app.models.learning import LessonProgress
from app.models.activity import ActivityAttempt
from app.platform.auth import teacher_required, bearer
from app.platform.models import PlatformEntry
from app.cms.api import main_workspace
from app.cms.models import MediaAsset, Workspace
from app.cms.media import identify, media_response
from app.cms.service import audit
from app.cms import storage, r2_video
from app.core.config import settings


class Post(Base):
    __tablename__='community_posts'
    id=Column(Integer,primary_key=True)
    kind=Column(String(15),nullable=False,index=True)
    state=Column(String(15),nullable=False)
    owner=Column(Integer,ForeignKey('users.id',ondelete='CASCADE'),index=True)
    role=Column(String(15))
    asset=Column(String(36),ForeignKey('cms_media_assets.id'))
    data=Column(JSON,nullable=False)
    reply=Column(String(4000),default='',nullable=False)
    version=Column(Integer,default=1,nullable=False)


class Receipt(Base):
    __tablename__='community_receipts'
    ref=Column(String(90),primary_key=True)
    member=Column(Integer,ForeignKey('users.id',ondelete='CASCADE'),primary_key=True)
    role=Column(String(15),primary_key=True)
    attended=Column(Boolean,default=False,nullable=False)
    result=Column(String(600),default='',nullable=False)
    version=Column(Integer,default=1,nullable=False)


def private(response:Response):
    response.headers['Cache-Control']='private, no-store'


router=APIRouter(prefix='/api/community',dependencies=[Depends(private)])
admin=require_roles('admin')
kinds={'home','news','ad','notice','award','faq','partner','event'}
types={'image','audio','video','document','html'}


def today():
    return datetime.now(ZoneInfo('Asia/Hebron')).date().isoformat()


def check(ok,message='تحقق من البيانات',code=422):
    if not ok:
        raise HTTPException(code,message)


def save(db,user,action,target):
    audit(db,user,'content.'+action,str(target))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,'سبق التسجيل أو تغيّرت البيانات') from None
    return {'ok':True}


def viewer(role:Literal['guest','teacher','student','parent']='guest',token=Depends(bearer),db=Depends(get_db)):
    if role=='guest':
        return role,None
    check(token,'سجّل الدخول',401)
    if role=='teacher':
        return role,teacher_required(token,db)
    u=get_current_user(token.credentials,db)
    check(role in get_user_roles(db,u.id),'غير مسموح',403)
    return role,u


def member(v=Depends(viewer)):
    check(v[1],'سجّل الدخول',401)
    return v


class Input(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)


class Content(Input):
    title:str=Field(min_length=2,max_length=180)
    body:str=Field(default='',max_length=10000)
    category:str=Field(default='',max_length=40)
    asset:str|None=Field(default=None,max_length=36)
    kind:str


class Edit(Content):
    state:Literal['published','draft','archived']
    audience:Literal['all','student','teacher','parent']='all'
    starts:date|None=None
    ends:date|None=None
    event_date:date|None=None
    threshold:int=Field(default=1,ge=1,le=100000)
    url:str=Field(default='',max_length=1200)
    version:int=0


class Decision(Input):
    state:Literal['published','rejected','archived','answered']
    reply:str=Field(default='',max_length=4000)
    version:int


class Mark(Input):
    attended:bool
    result:str=Field(default='',max_length=600)
    version:int


def visible(p,role):
    if not p or p.kind=='ticket' or p.state!='published':
        return False
    d=p.data
    return (d.get('audience','all') in ('all',role)
            and (role!='guest' or p.kind not in ('notice','award'))
            and (not d.get('starts') or d['starts']<=today())
            and (not d.get('ends') or d['ends']>=today()))


def locked(db,pid,version):
    p=db.get(Post,pid,with_for_update=True)
    check(p and p.version==version,'حدّث الصفحة قبل الحفظ',409)
    return p


def media(a):
    return dict(id=a.id,filename=a.filename,kind=a.kind,size=a.size)


def serialize(db,rows,internal=False):
    assets={a.id:a for a in db.scalars(select(MediaAsset).where(MediaAsset.id.in_({p.asset for p in rows if p.asset})))}
    owners={u.id:u.full_name for u in db.scalars(select(User).where(User.id.in_({p.owner for p in rows if p.owner})))} if internal else {}
    items=[]
    for p in rows:
        d=dict(p.data,id=p.id,ref='h'+str(p.id),kind=p.kind,version=p.version)
        if internal:
            d.update(state=p.state,author=owners.get(p.owner),role=p.role,reply=p.reply)
        if p.asset in assets:
            a=assets[p.asset]
            d['file']=media(a) if internal else dict(kind=a.kind,filename='WeMath.'+a.filename.split('.')[-1][:8])
        items.append(d)
    return items


def events(db):
    return [dict(kind='event',category=p.section,ref='p'+p.id,event_date=p.event_date.isoformat(),
                 title=p.title,body=p.summary,external=True,state='published')
            for p in db.scalars(select(PlatformEntry).where(PlatformEntry.section.in_(['workshops','competitions']),
                PlatformEntry.published.is_(True),PlatformEntry.archived.is_(False),
                PlatformEntry.is_demo.is_(False),PlatformEntry.event_date.is_not(None)))]


@router.get('/admin/posts')
def manage(kind:str,user=Depends(admin),db=Depends(get_db)):
    check(kind in kinds|{'work','ticket'})
    rows=list(db.scalars(select(Post).where(Post.kind==kind).order_by(Post.id.desc())))
    return dict(items=serialize(db,rows,True)+(events(db) if kind=='event' else []),today=today())


@router.post('/admin/posts')
def write(d:Edit,pid:int|None=None,user=Depends(admin),db=Depends(get_db)):
    check(d.kind in kinds)
    check(not d.starts or not d.ends or d.starts<=d.ends,'نهاية العرض تسبق بدايته')
    if d.kind=='ad':
        check(d.starts and d.ends,'حددي فترة الإعلان')
    if d.kind in ('notice','faq','news'):
        check(d.body,'التفاصيل مطلوبة')
    if d.kind=='event':
        check(d.event_date,'حددي موعد الفعالية')
    if d.kind=='award':
        check(d.category in ('lessons','activities','attendance','works'))
        if d.category in ('lessons','activities'):
            check(d.audience=='student','شرط التعلم خاص بالطلاب')
    if d.url:
        try:
            url=urlsplit(d.url)
            check(url.scheme=='https' and url.hostname and not url.username,'استخدمي رابط HTTPS')
        except ValueError:
            raise HTTPException(422,'رابط غير صالح') from None
    if d.kind=='partner' or (d.kind=='home' and d.category=='image'):
        check(d.asset,'اختاري صورة')
    if d.asset:
        a=db.get(MediaAsset,d.asset)
        check(a and a.module!='member_work' and a.kind in types)
        if d.kind in ('award','partner','home'):
            check(a.kind=='image','اختاري صورة')
    p=locked(db,pid,d.version) if pid is not None else Post(kind=d.kind,version=0)
    check(p.kind==d.kind)
    if pid and d.kind=='event' and p.data['audience']!=d.audience:
        check(not db.scalar(select(Receipt.member).where(Receipt.ref=='h'+str(pid)).limit(1)),'يوجد مسجلون لهذه الفئة')
    p.data=d.model_dump(mode='json',exclude={'version','asset','kind','state'})
    p.asset=d.asset
    p.state=d.state
    p.version+=1
    db.add(p)
    db.flush()
    return save(db,user,'community',f'{p.kind}/{p.id}/{p.state}')


@router.post('/send')
def send(d:Content,v=Depends(member),db=Depends(get_db)):
    role,user=v
    if d.kind=='work':
        check(role in ('student','teacher'),'للطلبة والمعلمين فقط',403)
        check(d.body or d.asset,'أضف نصًا أو ملفًا')
        if d.asset:
            a=db.get(MediaAsset,d.asset)
            check(a and a.author_id==user.id and a.module=='member_work','ملف غير متاح',403)
        d.category=''
    else:
        check(d.kind=='ticket' and d.category in ('complaint','suggestion') and d.body and not d.asset)
    p=Post(kind=d.kind,state='pending',owner=user.id,role=role,asset=d.asset,
           data=d.model_dump(exclude={'kind','asset'}))
    db.add(p)
    db.flush()
    return save(db,user,'submit',p.id)


@router.post('/admin/review/{pid}')
def review(pid:int,d:Decision,user=Depends(admin),db=Depends(get_db)):
    p=locked(db,pid,d.version)
    if p.kind=='ticket':
        check(d.state=='answered' and d.reply,'الرد مطلوب')
    else:
        check(p.kind=='work' and d.state!='answered')
        check(d.state!='rejected' or d.reply,'اذكري سبب الرفض')
    p.state=d.state
    p.reply=d.reply
    p.version+=1
    return save(db,user,'review',f'{pid}/{p.state}')


@router.get('/feed')
def feed(v=Depends(viewer),db=Depends(get_db)):
    role,u=v
    rows=[p for p in db.scalars(select(Post).where(Post.state=='published').order_by(Post.id.desc())) if visible(p,role)]
    items=serialize(db,rows)+events(db)
    mine=[]
    if u:
        own=list(db.scalars(select(Post).where(Post.owner==u.id,Post.role==role).order_by(Post.id.desc())))
        mine=serialize(db,own,True)
        regs={r.ref:r for r in db.scalars(select(Receipt).where(Receipt.member==u.id,Receipt.role==role))}
        counts={'attendance':sum(r.attended for r in regs.values()),'works':sum(p.state=='published' for p in own)}
        for key,model in [('lessons',LessonProgress),('activities',ActivityAttempt)]:
            if role=='student' and any(p.kind=='award' and p.data['category']==key for p in rows):
                counts[key]=db.scalar(select(func.count()).select_from(model).where(model.student_id==u.id,model.status=='completed'))
        for d in items:
            r=regs.get(d['ref'])
            if d['kind']=='award':
                d['count']=counts.get(d['category'],0)
                d['earned']=d['count']>=d['threshold']
            elif d['kind']=='notice':
                d['read']=bool(r and r.version==d['version'])
            elif d['kind']=='event' and r:
                d.update(registered=True,attended=r.attended,result=r.result)
    return dict(items=items,mine=mine,today=today())


@router.post('/read/{pid}')
def read(pid:int,version:int,v=Depends(member),db=Depends(get_db)):
    role,u=v
    p=locked(db,pid,version)
    check(visible(p,role) and p.kind=='notice')
    db.merge(Receipt(ref='h'+str(pid),role=role,member=u.id,version=version))
    db.commit()
    return {'ok':True}


def event(db,ref,role=None):
    if ref.startswith('p'):
        return next((p['event_date'] for p in events(db) if p['ref']==ref),None)
    if ref.startswith('h') and ref[1:].isascii() and ref[1:].isdigit() and len(ref)<=10:
        p=db.get(Post,int(ref[1:]),with_for_update=True)
        if p and p.kind=='event' and ref=='h'+str(p.id) and (not role or visible(p,role)):
            return p.data['event_date']


@router.post('/register')
def register(ref:str,v=Depends(member),db=Depends(get_db)):
    role,u=v
    day=event(db,ref,role)
    check(day and day>=today(),'التسجيل غير متاح',409)
    db.add(Receipt(ref=ref,member=u.id,role=role))
    return save(db,u,'register',ref)


@router.get('/admin/roster')
def roster(ref:str,user=Depends(admin),db=Depends(get_db)):
    check(event(db,ref))
    rows=db.execute(select(Receipt,User.full_name).join(User,User.id==Receipt.member).where(Receipt.ref==ref))
    return [dict(name=name,member=r.member,role=r.role,attended=r.attended,result=r.result,version=r.version) for r,name in rows]


@router.post('/admin/mark')
def mark(ref:str,member:int,role:str,d:Mark,user=Depends(admin),db=Depends(get_db)):
    check(event(db,ref))
    r=db.get(Receipt,(ref,member,role),with_for_update=True)
    check(r and d.version==r.version,'حدّث القائمة',409)
    r.version+=1
    r.attended=d.attended
    r.result=d.result
    return save(db,user,'attendance',f'{ref}/{member}/{role}')


@router.get('/admin/media')
def library(q:str=Query('',max_length=120),offset:int=Query(0,ge=0),user=Depends(admin),db=Depends(get_db)):
    query=select(MediaAsset).where(MediaAsset.kind.in_(types),MediaAsset.module!='member_work',
                                   MediaAsset.filename.icontains(q,autoescape=True))
    return [media(a) for a in db.scalars(query.order_by(MediaAsset.created_at.desc(),MediaAsset.id).offset(offset).limit(25))]


async def upload(request,filename,user,db,work):
    if work:
        from app.cms.catalog import MAIN
        ws=db.scalar(select(Workspace.id).where(Workspace.team_type==MAIN))
        check(ws,'على الإدارة فتح لوحتي أولًا',409)
    else:
        ws=main_workspace(user,db)['id']
    buf=bytearray()
    async for part in request.stream():
        check(len(buf)+len(part)<=(8 if work else 25)*1024**2,'ملف كبير',413)
        buf.extend(part)
    raw=bytes(buf)
    kind,mime=identify(raw,filename)
    check(kind in types and (not work or kind=='image' or mime=='application/pdf'),'اختر صورة أو PDF')
    check(kind!='image' or len(raw)<=8*1024**2,'حد الصورة ٨ ميغابايت')
    db.get(Workspace,ws,with_for_update=True)
    used=select(func.coalesce(func.sum(MediaAsset.size),0)).where(MediaAsset.workspace_id==ws,~r2_video.in_r2())
    check(db.scalar(used)+len(raw)<=settings.CMS_MEDIA_WORKSPACE_MB*1024**2,'المساحة ممتلئة',413)
    if work:
        check(db.scalar(used.where(MediaAsset.author_id==user.id,MediaAsset.module=='member_work'))+len(raw)<=32*1024**2,'مساحة المشاركات ممتلئة',413)
    a=MediaAsset(id=str(uuid4()),workspace_id=ws,module='member_work' if work else 'community',
                 author_id=user.id,filename=filename.split('/')[-1],kind=kind,mime=mime,size=len(raw),data=raw)
    if settings.CMS_STORAGE=='supabase':
        await run_in_threadpool(storage.store,a,raw)
        a.data=b''
    db.add(a)
    save(db,user,'upload',a.id)
    return media(a)


@router.post('/admin/media')
async def add(request:Request,filename:str=Query(min_length=1,max_length=180),user=Depends(admin),db=Depends(get_db)):
    return await upload(request,filename,user,db,False)


@router.post('/work-file')
async def attach(request:Request,filename:str=Query(min_length=1,max_length=180),v=Depends(member),db=Depends(get_db)):
    check(v[0] in ('student','teacher'),'غير مسموح',403)
    return await upload(request,filename,v[1],db,True)


@router.get('/file/{pid}')
def file(pid:int,request:Request,v=Depends(viewer),db=Depends(get_db)):
    role,u=v
    p=db.get(Post,pid)
    check(p and p.asset and (visible(p,role) or (u and p.owner==u.id and p.role==role)),'غير متاح',404)
    return media_response(db.get(MediaAsset,p.asset),request)
