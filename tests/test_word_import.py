from io import BytesIO
from zipfile import ZipFile

import pytest
from pydantic import ValidationError

from app.exams.schemas import Exam
from app.exams.word import parse_docx
from test_cms import setup


def docx(*lines):
    buf = BytesIO()
    with ZipFile(buf,'w') as z:
        body = ''.join(s if s.startswith('<') else '<p><r><t>'+s+'</t></r></p>' for s in lines)
        z.writestr('word/document.xml','<document><body>'+body+'</body></document>')
    return buf.getvalue()


def test_options_and_marks():
    paper = parse_docx(docx('اختبار الصف السابع','السؤال الأول: اختر (٢ علامات)',
                            '١) اختر العدد الصحيح','أ) ٠٫٧ ب) -٣ ج) ½',
                            '٢) اختر الأكبر','أ) ١','ب) ٠'))
    assert paper['title']=='اختبار الصف السابع'
    first, second = paper['questions']
    assert first['options']==['٠٫٧','-٣','½']
    assert second['options']==['١','٠']
    assert first['correct']==second['correct']==-1
    with pytest.raises(ValidationError):
        Exam(questions=[first,second])
    first['correct'],second['correct']=1,0
    assert sum(q.points for q in Exam(questions=[first,second]).questions)==2


def test_table_and_equation():
    q = parse_docx(docx('السؤال الأول: أكمل الجدول (٣ علامات)',
                         '<tbl><tr><tc><p><oMath><f><num><t>1</t></num><den><t>2</t></den></f></oMath></p></tc><tc/></tr></tbl>'))['questions'][0]
    assert q['grid']==[[r'$\frac{1}{2}$','']]
    assert Exam(questions=[q]).questions[0].points==3


def test_plain_numbered():
    rows=parse_docx(docx('1. Two plus two?', 'A) 4 B) 2', '2. Describe the solution'))['questions']
    assert [q['type'] for q in rows]==['mcq','written']


def test_import_permissions_and_invalid_files(client):
    admin, editor, board, _ = setup(client, ['quiz'])
    url=f"/api/cms/exams/import-word?workspace_id={board['id']}&filename=a.docx&module="
    data=docx('١) أي الأعداد أكبر؟','أ) ١ ب) ٢')
    assert client.post(url+'quiz',content=data).status_code in (401,403)
    assert client.post(url+'worksheet',content=data,headers=editor).status_code==403
    assert client.post(url+'quiz',content=b'corrupt',headers=admin).status_code==422
    assert client.post(url+'quiz',content=data,headers=editor).json()['questions'][0]['options']==['١','٢']
