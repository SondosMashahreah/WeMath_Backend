"""Generate development docs from the FastAPI contract and ORM. No DB queries."""
import argparse
import json
from pathlib import Path

from app.main import app
from app.db.base import Base
from sqlalchemy.dialects.postgresql import dialect

ROOT = Path(__file__).resolve().parents[1] / "docs"


def generate():
    schema = app.openapi()
    paths = schema["paths"]
    ids = set()
    api = ["# مرجع العمليات", "", "المصادقة هنا كما يصفها OpenAPI. الرمز — يعني أن المخطط لم يعلن آلية. قد يكون التحقق اختياريًا أو داخل الدالة. راجع التبعيات والملكية قبل منح الوصول. رموز الأخطاء الإضافية موضحة في [دليل الربط](API.md).", "",
           "| Method | Path | Operation | Auth | Body | Responses |", "|---|---|---|---|---|---|"]
    for path, operations in sorted(paths.items()):
        for method, op in sorted(operations.items()):
            if method not in {"get","post","put","patch","delete","head","options"}:
                continue
            oid = op["operationId"]
            if oid in ids:
                raise ValueError(oid)
            ids.add(oid)
            auth = ", ".join(k for row in op.get("security", []) for k in row) or "—"
            body = ", ".join(op.get("requestBody", {}).get("content", {})) or "—"
            codes = ", ".join(op["responses"])
            api.append(f'| {method.upper()} | `{path}` | {op["summary"].replace("|", "/")} | {auth} | {body} | {codes} |')
    api.insert(2, f"{len(ids)} عملية على {len(paths)} مسارًا. [التعريف الكامل](openapi.json)\n")
    tables = sorted(Base.metadata.tables.values(), key=lambda t: t.fullname)
    erd = ["# مخطط البيانات", "", f"يعرض {len(tables)} جدولًا من نماذج SQLAlchemy المحمّلة في التطبيق. لا يتصل بقاعدة الإنتاج ولا يحصر الجداول القديمة أو الخاصة بالمزوّد. مصدر تغييرات المخطط هو Alembic. يشير السهم من الجدول الحامل للمفتاح الأجنبي إلى المرجع. يبين القاموس المفاتيح والحقول الإلزامية. لا تستنتج التفرّد من السهم.", ""]
    groups = {}
    for table in tables:
        name = table.name
        area = next((label for prefix, label in [
            ("cms_", "المحتوى"), ("studio_", "الصفوف"), ("security_", "الحماية"),
            ("daily_", "التحدي اليومي"), ("platform_", "المنصة العامة"),
            ("teacher_", "المعلم")] if name.startswith(prefix)), "التعلّم والحسابات")
        groups.setdefault(area, []).append(table)
    def key(t):
        return "n" + str(tables.index(t))
    for label, members in groups.items():
        erd.extend(["## "+label, "", "```mermaid", "flowchart LR"])
        for t in members:
            erd.append(f'  {key(t)}["{t.fullname}"]')
            for fk in sorted(t.foreign_keys, key=lambda f:f.parent.name):
                b = fk.column.table
                erd.append(f'  {key(t)} -->|{fk.parent.name}| {key(b)}["{b.fullname}"]')
        erd.extend(["```", ""])
    for t in tables:
        erd.extend(["## "+t.fullname, "", "| Column | PostgreSQL | Required (NOT NULL) | Key |", "|---|---|---|---|"])
        for c in t.columns:
            keys = (["PK"] if c.primary_key else []) + (["UNIQUE"] if c.unique else [])
            keys.extend("FK → "+fk.target_fullname for fk in sorted(c.foreign_keys,key=lambda f:f.target_fullname))
            erd.append(f'| `{c.name}` | {c.type.compile(dialect=dialect())} | {"yes" if not c.nullable else "no"} | {", ".join(keys)} |')
        erd.append("")
    return {"openapi.json":json.dumps(schema,ensure_ascii=False,sort_keys=True,indent=2)+"\n",
            "ENDPOINTS.md":"\n".join(api)+"\n","ERD.md":"\n".join(erd).rstrip()+"\n"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    changed = []
    for filename, body in generate().items():
        path = ROOT / filename
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != body:
                changed.append(filename)
        else:
            ROOT.mkdir(exist_ok=True)
            path.write_text(body, encoding="utf-8", newline="\n")
    if changed:
        raise SystemExit("Regenerate docs: " + ", ".join(changed))
    print("Documentation OK")
