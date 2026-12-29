"""One commit for each relationship change and its audit entry."""
from contextlib import contextmanager

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.cms.service import audit
from app.domain.learning import DomainError
from app.models import User
from app.schemas.api import AccountView
from app.services import family_service as family
from app.services.auth_service import user_payload


@contextmanager
def transaction(db, parent):
    try:
        version = parent.token_version
        current = db.scalar(select(User).where(User.id == parent.id).with_for_update()
                            .execution_options(populate_existing=True))
        if not current or not current.is_active or current.token_version != version:
            raise DomainError("انتهت الجلسة", 401)
        yield
        db.commit()
    except IntegrityError:
        db.rollback()
        raise DomainError("تعذر حفظ التغيير. تحققي من الحساب والارتباطات الحالية.", 409) from None
    except Exception:
        db.rollback()
        raise


def change(db, parent, operation, data, child_id=None, *, ensure=False):
    with transaction(db, parent):
        changed = True
        if operation == "create":
            child = family.add_child(db, parent.id, data)
        elif operation == "link":
            child, changed = family.attach(db, parent.id, data, ensure=ensure)
        elif operation == "edit":
            child = family.update_child(db, parent.id, child_id, data)
        elif operation == "password":
            family.reset_child_password(db, parent.id, child_id, data.password)
            audit(db, parent, "family.password", child_id)
            return None
        else:
            raise ValueError("Unknown family operation")
        if changed:
            audit(db, parent, "family." + operation, child.id)
        db.flush()
        return AccountView.model_validate(user_payload(db, child))
