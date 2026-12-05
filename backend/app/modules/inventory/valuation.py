"""Stock account routing shared by posting and reconciliation."""

ASSET_FIELDS = {"raw_material": "raw_material_account_id", "finished_good": "finished_goods_account_id"}


def inventory_asset(policy, product_kind):
    field = ASSET_FIELDS.get(product_kind)
    return (getattr(policy, field) if field else None) or policy.asset_account_id


def inventory_assets(policy):
    return {inventory_asset(policy, kind) for kind in (None, *ASSET_FIELDS)}
