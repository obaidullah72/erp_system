from fastapi import APIRouter
from app.api.v1.health import router as health_router
from app.auth.routes import router as auth_router
from app.modules.users.routes import router as users_router
from app.modules.roles.routes import router as roles_router
from app.modules.settings.routes import router as settings_router, alias_router as settings_alias_router
from app.modules.dashboard.routes import router as dashboard_router
from app.modules.master_data.routes import router as master_router
from app.modules.products.routes import router as products_router
from app.modules.categories.routes import router as categories_router
from app.modules.brands.routes import router as brands_router
from app.modules.manufacturers.routes import router as manufacturers_router
from app.modules.units.routes import router as units_router
from app.modules.warehouses.routes import router as warehouses_router
from app.modules.customers.routes import router as customers_router
from app.modules.suppliers.routes import router as suppliers_router
from app.modules.vendors.routes import router as vendors_router
from app.modules.product_unit_conversions.routes import router as product_unit_conversions_router
from app.modules.opening_balances.routes import router as opening_balances_router

from app.modules.purchases.routes import router as purchase_router, supplier_router as supplier_transactions_router
from app.modules.inventory.routes import router as inventory_router, batch_router, account_router

from app.modules.sales.routes import router as sales_router, payments, customers as customer_transactions

from app.modules.accounting.routes import (
    router as accounting_router, expenses as expense_router,
    customers as customer_ledger_router, suppliers as supplier_ledger_router,
)

from app.modules.credit_debit.routes import router as commercial_note_router

from app.modules.manufacturing.routes import router as manufacturing_router, batches as manufacturing_batches

router = APIRouter(prefix="/api/v1")
for module in (health_router, auth_router, users_router, roles_router, settings_router, settings_alias_router, dashboard_router, master_router, products_router, categories_router, brands_router, manufacturers_router, units_router, warehouses_router, customers_router, suppliers_router, vendors_router, product_unit_conversions_router, opening_balances_router, inventory_router, batch_router, account_router, purchase_router, supplier_transactions_router, sales_router, payments, customer_transactions, accounting_router, expense_router, customer_ledger_router, supplier_ledger_router, commercial_note_router, manufacturing_router, manufacturing_batches):
    router.include_router(module)
