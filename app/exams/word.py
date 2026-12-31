"""Read a bounded DOCX locally. No macros, external fetches or disk extraction."""
import base64
import io
import posixpath
import re
import zipfile
from xml.etree import ElementTree as ET

from app.cms.upload_policy import office_members_allowed
from .schemas import DraftQuestion

LIMIT = 10 * 1024 * 1024
HEAD = re.compile(r'^(?:السؤال|سؤال|س(?=\s*\d)|Question|Q(?=\s*\d))\s*(?:[\d]+|ال[ء-ي]+(?:\s+عشر)?)?\s*[:.\-–)؟]*\s*', re.I)
MARK = re.compile(r'[(（]?\s*(\d+)\s*(?:علامات|علامة|درجات|درجة|marks?|points?)\s*[)）]?', re.I)
NUM = re.compile(r'^\s*[(（]?\s*\d+\s*[).:،\-–）]\s*')
LETTER = re.compile(r'^\s*[(（]?\s*[أاإبجدهوزحa-h]ـ?\s*[).:،\-–）]\s*', re.I)
CHOICE = re.compile(r'(?:^|\s+)\(?([أاإبجدهوa-f])ـ?[).:：]\s*', re.I)
TRUE = re.compile(r'صح\s*(?:أو|او|/|و)\s*خط[أا]|✓.*[✗×]|true\s*[/ ]\s*false',re.I)
END = re.compile(r'^(?:انتهت|مع تمنيات|نهاية الأسئلة|الإجابات النموذجية|مفتاح الإجابات|answer key)',re.I)


def xml(z, path):
    raw = z.read(path)
    if b'\0' in raw or b'<!DOCTYPE' in raw or b'<!ENTITY' in raw:
        raise ValueError
    root = ET.fromstring(raw)
    stack = [(root, 0)]
    count = 0
    while stack:
        node, depth = stack.pop()
        count += 1
        if depth > 70 or count > 100000:
            raise ValueError
        stack.extend((c, depth+1) for c in node)
    return root


def tag(n):
    return n.tag.split('}')[-1]


def read_text(n, warnings):
    name = tag(n)
    if name == 't':
        return n.text or ''
    if name in ('tab','br','cr'):
        return ' '
    if name in ('drawing','del','instrText','pPr','rPr'):
        return ''
    parts = {tag(c): c for c in n}
    # Preserve the logical order from Office Math. The renderer handles RTL layout.
    def content(key):
        return read_text(parts[key], warnings) if key in parts else ''

    def setting(group, key, default=''):
        prop = parts.get(group)
        if prop is not None:
            for child in prop:
                if tag(child) == key:
                    return next((v for k, v in child.attrib.items() if k.split('}')[-1] == 'val'), default)
        return default

    if name == 'nary':
        symbol = setting('naryPr', 'chr', '∫')
        operators = {'∫': r'\int', '∬': r'\iint', '∭': r'\iiint', '∮': r'\oint',
                     '∑': r'\sum', '∏': r'\prod', '⋃': r'\bigcup', '⋂': r'\bigcap'}
        op = operators.get(symbol, symbol)
        for key, marker in [('sub', '_'), ('sup', '^')]:
            limit = content(key)
            if limit and setting('naryPr', key+'Hide') not in ('1', 'true', 'on'):
                op += marker+'{'+limit+'}'
        return op+' '+content('e')
    if name == 'm':
        rows = [' & '.join(read_text(cell, warnings) for cell in row if tag(cell) == 'e')
                for row in n if tag(row) == 'mr']
        return r'\begin{matrix}'+r' \\ '.join(rows)+r'\end{matrix}'
    if name == 'd':
        delimiters = {'(': '(', ')': ')', '[': '[', ']': ']', '{': r'\{', '}': r'\}',
                      '|': '|', '‖': r'\Vert', '': '.', '⟨': r'\langle', '⟩': r'\rangle'}
        left = delimiters.get(setting('dPr', 'begChr', '('), '(')
        right = delimiters.get(setting('dPr', 'endChr', ')'), ')')
        body = r' \middle| '.join(read_text(c, warnings) for c in n if tag(c) == 'e')
        return r'\left'+left+' '+body+r' \right'+right+' '
    if name == 'sSubSup':
        return '{'+content('e')+'}_{'+content('sub')+'}^{'+content('sup')+'}'
    if name in ('f','sSup','sSub','rad'):
        def arg(k):
            return '{' + (read_text(parts[k], warnings) if k in parts else '') + '}'
        if name == 'f':
            return r'\frac'+arg('num')+arg('den')
        if name == 'rad':
            deg = arg('deg')[1:-1]
            return r'\sqrt'+('['+deg+']' if deg else '')+arg('e')
        return arg('e')+('^'+arg('sup') if name=='sSup' else '_'+arg('sub'))
    s = ''.join(read_text(c, warnings) for c in n)
    if name == 'oMath':
        warnings.add('راجعي تنسيق معادلات Word، خصوصًا الرموز المركّبة.')
        return '$'+s+'$'
    return s+(' ' if name=='p' else '')


def blocks(z, warnings):
    root = xml(z, 'word/document.xml')
    rel = 'word/_rels/document.xml.rels'
    links = {n.get('Id'): n.get('Target','') for n in xml(z,rel)
             if n.get('TargetMode')!='External'} if rel in z.namelist() else {}
    used = 0
    body = root.find('{*}body')
    if body is None:
        raise ValueError
    for el in body:
        rows = []
        if tag(el)=='tbl':
            rows = [[read_text(c,warnings).strip() for c in r.findall('{*}tc')]
                    for r in el.findall('{*}tr')]
        if tag(el) not in ('tbl','p','sectPr'):
            warnings.add('يوجد عنصر غير معتاد، قارني المعاينة بالملف الأصلي.')
        text = ' '.join(read_text(el,warnings).split())
        if text:
            yield text, rows, ''
        if el.find('.//{*}pict') is not None:
            warnings.add('رسم قديم يحتاج إلى إدراج يدوي.')
        for img in el.findall('.//{*}blip'):
            rid = next((v for k,v in img.attrib.items() if k.endswith('}embed')), '')
            path = posixpath.normpath(posixpath.join('word',links.get(rid,'')))
            if path.startswith('word/media/') and path in z.namelist():
                data = z.read(path)
                mime = 'png' if data.startswith(b'\x89PNG\r\n\x1a\n') else 'jpeg' if data.startswith(b'\xff\xd8\xff') else ''
                if mime and len(data)<=180000 and used+len(data)<=700000:
                    used += len(data)
                    yield '', [], f'data:image/{mime};base64,'+base64.b64encode(data).decode()
                    continue
            warnings.add('صورة خارجية أو كبيرة أو غير مدعومة، أضيفيها يدويًا.')


def split_options(s):
    hits = list(CHOICE.finditer(s))
    if len(hits)<2 or hits[0][1].lower() not in 'أاaإ' or hits[1][1].lower() not in 'بb':
        return None
    return s[:hits[0].start()].strip(), [s[m.end():hits[i+1].start() if i+1<len(hits) else None].strip()
                                         for i,m in enumerate(hits)]


def parse_group(heading, items, warnings):
    title = HEAD.sub('', heading)
    marks = MARK.search(title)
    total = int(marks[1]) if marks else 0
    title = MARK.sub('', title).strip(' :')
    binary = bool(TRUE.search(title))
    multiple = bool(re.search('اختر|اختيار|choose|multiple choice', title, re.I))
    context = title if not multiple else ''
    qs = []

    def add(prompt, kind='written', opts=None, grid=None):
        prompt = NUM.sub('',prompt).strip()
        q = dict(prompt=prompt, type=kind, options=opts or [], correct=-1, section=heading,
                 points=0, grid=grid or [])
        if kind=='true_false':
            q.update(options=['صح','خطأ'], correction='صحّح' in title or 'صحح' in title or 'تصحيح' in title)
        if 'علامة واحدة' in prompt:
            q['points']=1
        elif 'علامتان' in prompt or 'علامتين' in prompt:
            q['points']=2
        elif m:=MARK.search(prompt):
            q['points']=int(m[1])
        qs.append(q)
        return q

    def choices(opts):
        if not qs:
            add(context or title)
        q = qs[-1]
        q.update(type='mcq', options=q['options']+opts)

    for s, rows, picture in items:
        if picture:
            if not qs:
                add(context)
            if qs[-1].get('drawing'):
                warnings.add('يوجد أكثر من رسم لنفس السؤال، راجعي الملف الأصلي.')
            else:
                qs[-1].update(drawing=picture,image_alt=qs[-1]['prompt'][:250])
            continue
        if rows and not binary and len(rows)>1 and all(len(r)>=3 and NUM.match(r[0]) for r in rows):
            for row in rows:
                add(row[0], 'mcq', [LETTER.sub('',opt) for opt in row[1:]])
            continue
        if rows and (binary or TRUE.search(rows[0][1] if len(rows[0])>1 else '')):
            for row in rows:
                if row and row[0] and not re.search('العبارة|الجملة',row[0]):
                    add(row[0], 'true_false')
            continue
        if rows and len(rows)>1 and all(len(r)==2 and re.search(r'\.{2,}|…',r[1]) for r in rows):
            for row in rows:
                add(row[0]+' '+row[1], 'numeric')
            continue
        parts = split_options(s)
        if parts and (not rows or len(rows)==1 or multiple):
            if parts[0]:
                add(parts[0])
            choices(parts[1])
        elif rows and all(len(row)==1 and LETTER.match(row[0]) for row in rows):
            choices([LETTER.sub('',row[0]) for row in rows])
        elif rows:
            if qs and qs[-1].get('drawing'):
                qs[-1]['prompt']+='\n'+s
            else:
                add(context or 'أكمل الجدول', 'table', grid=rows)
                if not any(not c for r in rows for c in r):
                    warnings.add('جدول بلا خلايا فارغة، راجعي مواضع الإجابة.')
        elif TRUE.search(s) and not binary:
            add(TRUE.sub('',s).strip(' :؟()') or s, 'true_false')
        elif binary:
            add(s,'true_false')
        elif LETTER.match(s) and not qs and multiple:
            add(title)
            choices([LETTER.sub('',s)])
        elif LETTER.match(s) and qs and (multiple or not heading or qs[-1]['type']=='mcq'):
            choices([LETTER.sub('',s)])
        elif NUM.match(s) or LETTER.match(s) or not qs:
            line = 'خط الأعداد' in s and bool(re.search('(?:أ|ا)مثّ?ل|^مثّ?ل', LETTER.sub('',s)))
            add(s,'line' if line else 'written')
        else:
            qs[-1]['prompt']+='\n'+s
    if not qs and title:
        add(title,'true_false' if binary else 'written')
    if qs and title and multiple and qs[0]['type']=='written' and not qs[0]['options']:
        warnings.add('راجعي تقسيم الأسئلة والخيارات في المعاينة.')
    remaining = total - sum(q['points'] for q in qs)
    unset = [q for q in qs if not q['points']]
    if unset:
        equal = remaining>=len(unset) and remaining%len(unset)==0
        if not equal or len(unset)>1:
            warnings.add('راجعي العلامات الموزعة تلقائيًا على الفروع.')
        for q in unset:
            q['points']=remaining//len(unset) if equal else 1
    if total and sum(q['points'] for q in qs)!=total:
        warnings.add('مجموع الفروع مختلف عن العنوان، عدّلي العلامات.')
    for q in qs:
        if q['type']=='mcq' and not 2<=len(q['options'])<=6:
            warnings.add('خيارات غير مكتملة، حُفظ النص كسؤال كتابي.')
            q.update(type='written',prompt=q['prompt']+'\n'+' | '.join(q['options']),options=[])
    return qs


def parse_docx(data):
    warnings = set()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        files = z.infolist()
        if len(files)>1000 or not office_members_allowed(z) or sum(f.file_size for f in files)>32*1024*1024 or any(
                f.flag_bits & 1 or f.filename.lower().endswith('vbaproject.bin')
                or (f.filename.endswith('.xml') and f.file_size>3000000) for f in files):
            raise ValueError
        content = list(blocks(z,warnings))
    groups, intro = [], []
    if sum(len(s) for s,_,_ in content)>200000 or len(content)>3000 or any(len(s)>30000 for s,_,_ in content):
        raise ValueError
    structured = any(HEAD.match(s) for s,_,_ in content)
    numbered = any(NUM.match(t) for t,_,_ in content)
    for s, rows, pic in content:
        if END.match(s):
            if re.search('الإجابات|answer key',s,re.I):
                warnings.add('وُجد مفتاح إجابات في نهاية الملف. راجعيه وأدخليه في حقل المفتاح.')
            break
        if HEAD.match(s):
            rest=HEAD.sub('',s)
            # A question heading may itself contain the entire stem.
            if rest and not re.search(r'اختر|اختيار|أجب|أكمل الجدول|خط الأعداد|عن كل حالة|العبارات|فيما يأتي',rest) and not TRUE.search(rest):
                groups.append(('',[(MARK.sub('',rest).strip(),[],pic)]))
                if MARK.search(rest):
                    groups[-1]=(MARK.search(rest)[0],groups[-1][1])
            else:
                groups.append((s,[]))
        elif groups:
            groups[-1][1].append((s,rows,pic))
        elif not structured and (NUM.match(s) or (not numbered and s)):
            groups.append(('',[(s,rows,pic)]))
        elif s and not rows:
            intro.append(s)
    questions = [DraftQuestion.model_validate(q).model_dump() for title,items in groups
                 for q in parse_group(title,items,warnings)]
    if not structured and not numbered:
        warnings.add('لم يظهر ترقيم واضح. راجعي فصل الأسئلة واستبعدي العناوين الزائدة.')
    if not questions or sum(len(q['prompt']) for q in questions)>150000:
        raise ValueError
    return dict(title=next((s for s in intro if re.search('اختبار|امتحان|ورقة عمل|exam',s,re.I)), '')[:180],
                instructions='\n'.join(s for s in intro if 'تعليمات' in s)[:30000],
                questions=questions, warnings=sorted(warnings))
