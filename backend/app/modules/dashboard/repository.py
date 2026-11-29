from sqlalchemy import select, func

def count_records(db, model, business_id):
    return db.scalar(select(func.count()).select_from(model).where(model.business_id == business_id))
