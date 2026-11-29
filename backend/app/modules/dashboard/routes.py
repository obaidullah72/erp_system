from fastapi import APIRouter, Depends
from app.auth.dependencies import require
from app.db.session import get_db
from app.modules.dashboard.schemas import Summary
from app.modules.dashboard.service import summary

router = APIRouter(prefix='/dashboard', tags=['Dashboard'])

@router.get('/summary', response_model=Summary)
def read_summary(identity=Depends(require('dashboard:read')), db=Depends(get_db, scope='function')):
    return summary(db, identity)
