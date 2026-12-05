from uuid import UUID

from fastapi import Depends

from app.auth.dependencies import require
from app.modules.accounting.openings import post_opening
from app.modules.inventory.routes import Inventory, Key, view
from app.modules.master_data.models import OpeningBalanceDraft
from app.modules.master_data.routes import build_router

router = build_router("opening-balance-drafts")


@router.post("/{record_id}/post", dependencies=[Depends(require("accounting:post")), Depends(require("accounting:approve"))])
def post_party_opening(record_id: UUID, inv: Inventory, key: Key):
    row = inv.execute(f"accounting.party.opening.{record_id}", key, None, OpeningBalanceDraft,
                      lambda: post_opening(inv, inv.record(OpeningBalanceDraft, record_id)))
    return view(row)
