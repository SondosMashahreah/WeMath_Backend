from io import BytesIO
from zipfile import ZipFile
from app.exams.word import parse_docx


def test_word_equations_keep_limits_and_logical_matrix_columns():
    contents = BytesIO()
    with ZipFile(contents, 'w') as doc:
        doc.writestr('word/document.xml', '''<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
          xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"><w:body>
          <w:p><w:r><w:t>1. احسب التكامل </w:t></w:r><m:oMath><m:nary>
           <m:naryPr><m:chr m:val="∫"/></m:naryPr>
           <m:sub><m:r><m:t>12</m:t></m:r></m:sub><m:sup><m:r><m:t>٣٤</m:t></m:r></m:sup>
           <m:e><m:r><m:t>س</m:t></m:r></m:e>
          </m:nary></m:oMath></w:p>
          <w:p><w:r><w:t>2. أوجد المحدد </w:t></w:r><m:oMath><m:d>
           <m:dPr><m:begChr m:val="["/><m:endChr m:val="]"/></m:dPr><m:e><m:m>
           <m:mr><m:e><m:r><m:t>11</m:t></m:r></m:e><m:e><m:r><m:t>12</m:t></m:r></m:e></m:mr>
           <m:mr><m:e><m:r><m:t>21</m:t></m:r></m:e><m:e><m:r><m:t>22</m:t></m:r></m:e></m:mr>
          </m:m></m:e></m:d></m:oMath></w:p></w:body></w:document>'''.encode())
    a,b = parse_docx(contents.getvalue())['questions']
    assert r'\int_{12}^{٣٤} س' in a['prompt']
    assert r'\left[ \begin{matrix}11 & 12 \\ 21 & 22\end{matrix} \right]' in b['prompt']
