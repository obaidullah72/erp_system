from app.db.model_registry import User, Role, BusinessSettings, now
from app.modules.dashboard.repository import count_records

def summary(db, identity):
    bid = identity.user.business_id
    counts = {}
    for label, model, permission in [('users', User, 'users:read'), ('roles', Role, 'roles:read')]:
        if permission in identity.permissions:
            counts[label] = count_records(db, model, bid)
    from app.modules.master_data.service import RESOURCES
    for name, spec in RESOURCES.items():
        if spec.permission+':read' in identity.permissions:
            if spec.profile:
                counts[name]=count_records(db,spec.profile,bid)
            else:
                counts[name]=count_records(db,spec.model,bid)
    return dict(as_of=now(), currency=db.get(BusinessSettings, bid).currency, counts=counts,
                transactions_available=False, transaction_message='No transaction services are connected yet.')
