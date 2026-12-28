"""A4 WordprocessingML. Embedded drawings only, never fetch external URLs."""
from base64 import b64decode
from io import BytesIO
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED
import re

NS='http://schemas.openxmlformats.org/'
DOC=NS+'officeDocument/2006/relationships'
MIME='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
DIGITS=str.maketrans('0123456789','٠١٢٣٤٥٦٧٨٩')


def para(value, size=26, color='263F36', bold=False):
    txt=escape(re.sub(r'[\x00-\x08\x0b-\x1f]', '', str(value))).translate(DIGITS)
    txt=txt.replace('\n','</w:t><w:br/><w:t xml:space="preserve">')
    weight='<w:b/><w:bCs/>' if bold else ''
    return (f'<w:p><w:pPr><w:bidi/><w:spacing w:after="130"/></w:pPr><w:r><w:rPr>'
            f'<w:rFonts w:cs="Arial"/>{weight}<w:color w:val="{color}"/><w:sz w:val="{size}"/>'
            f'<w:szCs w:val="{size}"/><w:rtl/></w:rPr><w:t xml:space="preserve">{txt}</w:t></w:r></w:p>')


def word(row, answers):
    buf=BytesIO()
    with ZipFile(buf,'w',ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml',f'<Types xmlns="{NS}package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="png" ContentType="image/png"/><Default Extension="jpeg" ContentType="image/jpeg"/>'
            f'<Override PartName="/word/document.xml" ContentType="{MIME}.main+xml"/></Types>')
        rel=f'<Relationships xmlns="{NS}package/2006/relationships">'
        z.writestr('_rels/.rels',rel+f'<Relationship Id="doc" Type="{DOC}/officeDocument" Target="word/document.xml"/></Relationships>')
        d=row.payload
        body=[para('WE MATH   /   '+('مفتاح الإجابة' if answers else 'نسخة الطالب'),24,'AA521E',True),
              para(row.title,38,bold=True),para('الاسم  …………………………       الصف  ……………       التاريخ  ……………'),para(d.get('body',''))]
        section=''
        for i,q in enumerate(d['questions'],1):
            if q.get('section') and section!=q['section']:
                section=q['section']
                body.append(para(section,30,'A84710',True))
            points='' if row.module=='worksheet' else f"  ({q.get('points',1)} علامة)"
            body.append(para(f"{i}. {q['prompt']}{points}",28,bold=True))
            if q.get('drawing'):
                header,raw=q['drawing'].split(',',1)
                ext=header.split('/')[1].split(';')[0]
                z.writestr(f'word/media/q{i}.{ext}',b64decode(raw))
                rel+=f'<Relationship Id="q{i}" Type="{DOC}/image" Target="media/q{i}.{ext}"/>'
                body.append(f'<w:p><w:r><w:pict><v:shape id="image{i}" style="width:230pt;height:145pt"><v:imagedata r:id="q{i}"/></v:shape></w:pict></w:r></w:p>')
            if q.get('image_alt'):
                body.append(para(q['image_alt']))
            for j,opt in enumerate(q['options']):
                body.append(para(('✓  ' if answers and j==q['correct'] else '○  ')+opt))
            if q.get('grid'):
                body.append('<w:tbl><w:tblPr><w:bidiVisual/></w:tblPr>'+''.join('<w:tr>'+''.join(
                    '<w:tc>'+para(c or '………')+'</w:tc>' for c in r)+'</w:tr>' for r in q['grid'])+'</w:tbl>')
            elif q.get('type')=='line':
                body.append(para(' ─ '.join(map(str,range(q['line_start'],q['line_end']+1)))))
            elif not q['options'] or q.get('correction'):
                body.append(para('…'*32))
            if answers:
                for k in ('solution','explanation'):
                    if q.get(k):
                        body.append(para(q[k],26,'127455'))
        body.append('<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="900" w:bottom="900" w:left="960" w:right="960"/></w:sectPr>')
        z.writestr('word/_rels/document.xml.rels',rel+'</Relationships>')
        z.writestr('word/document.xml',f'<w:document xmlns:w="{NS}wordprocessingml/2006/main" xmlns:r="{DOC}" xmlns:v="urn:schemas-microsoft-com:vml"><w:body>'+''.join(body)+'</w:body></w:document>')
    return buf.getvalue()
