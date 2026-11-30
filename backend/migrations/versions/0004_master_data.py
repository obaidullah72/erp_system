"""Master catalog and shared parties. Frozen PostgreSQL DDL, never ORM create_all."""
from alembic import op

revision = '0004_master_data'
down_revision = '0003_foundation_completion'
branch_labels = depends_on = None

def upgrade():
    op.execute('\nCREATE TABLE brands (\n\tcode VARCHAR(80) NOT NULL, \n\tname VARCHAR(160) NOT NULL, \n\tid UUID NOT NULL, \n\tbusiness_id UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tcreated_by UUID NOT NULL, \n\tupdated_by UUID NOT NULL, \n\tversion INTEGER NOT NULL, \n\tactive BOOLEAN NOT NULL, \n\tarchived BOOLEAN NOT NULL, \n\tCONSTRAINT pk_brands PRIMARY KEY (id), \n\tCONSTRAINT uq_brands_business_id_code UNIQUE (business_id, code), \n\tCONSTRAINT uq_brands_business_id_id UNIQUE (business_id, id), \n\tCONSTRAINT fk_brands_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id), \n\tCONSTRAINT fk_brands_created_by_users FOREIGN KEY(created_by, business_id) REFERENCES users (id, business_id), \n\tCONSTRAINT fk_brands_updated_by_users FOREIGN KEY(updated_by, business_id) REFERENCES users (id, business_id), \n\tCONSTRAINT ck_brands_version_positive CHECK (version > 0), \n\tCONSTRAINT ck_brands_archive_inactive CHECK (NOT archived OR NOT active)\n)\n\n')
    op.execute('CREATE INDEX ix_brands_business_id ON brands (business_id)')
    op.execute('\nCREATE TABLE categories (\n\tparent_id UUID, \n\tcode VARCHAR(80) NOT NULL, \n\tname VARCHAR(160) NOT NULL, \n\tid UUID NOT NULL, \n\tbusiness_id UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tcreated_by UUID NOT NULL, \n\tupdated_by UUID NOT NULL, \n\tversion INTEGER NOT NULL, \n\tactive BOOLEAN NOT NULL, \n\tarchived BOOLEAN NOT NULL, \n\tCONSTRAINT pk_categories PRIMARY KEY (id), \n\tCONSTRAINT uq_categories_business_id_code UNIQUE (business_id, code), \n\tCONSTRAINT fk_categories_parent_id_categories FOREIGN KEY(parent_id, business_id) REFERENCES categories (id, business_id), \n\tCONSTRAINT ck_categories_not_own_parent CHECK (parent_id IS NULL OR parent_id <> id), \n\tCONSTRAINT uq_categories_business_id_id UNIQUE (business_id, id), \n\tCONSTRAINT fk_categories_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id), \n\tCONSTRAINT fk_categories_created_by_users FOREIGN KEY(created_by, business_id) REFERENCES users (id, business_id), \n\tCONSTRAINT fk_categories_updated_by_users FOREIGN KEY(updated_by, business_id) REFERENCES users (id, business_id), \n\tCONSTRAINT ck_categories_version_positive CHECK (version > 0), \n\tCONSTRAINT ck_categories_archive_inactive CHECK (NOT archived OR NOT active)\n)\n\n')
    op.execute('CREATE INDEX ix_categories_business_id ON categories (business_id)')
    op.execute('CREATE INDEX ix_categories_parent_id ON categories (parent_id)')
    op.execute('\nCREATE TABLE manufacturers (\n\tcode VARCHAR(80) NOT NULL, \n\tname VARCHAR(160) NOT NULL, \n\tid UUID NOT NULL, \n\tbusiness_id UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tcreated_by UUID NOT NULL, \n\tupdated_by UUID NOT NULL, \n\tversion INTEGER NOT NULL, \n\tactive BOOLEAN NOT NULL, \n\tarchived BOOLEAN NOT NULL, \n\tCONSTRAINT pk_manufacturers PRIMARY KEY (id), \n\tCONSTRAINT uq_manufacturers_business_id_code UNIQUE (business_id, code), \n\tCONSTRAINT uq_manufacturers_business_id_id UNIQUE (business_id, id), \n\tCONSTRAINT fk_manufacturers_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id), \n\tCONSTRAINT fk_manufacturers_created_by_users FOREIGN KEY(created_by, business_id) REFERENCES users (id, business_id), \n\tCONSTRAINT fk_manufacturers_updated_by_users FOREIGN KEY(updated_by, business_id) REFERENCES users (id, business_id), \n\tCONSTRAINT ck_manufacturers_version_positive CHECK (version > 0), \n\tCONSTRAINT ck_manufacturers_archive_inactive CHECK (NOT archived OR NOT active)\n)\n\n')
    op.execute('CREATE INDEX ix_manufacturers_business_id ON manufacturers (business_id)')
    op.execute('\nCREATE TABLE master_changes (\n\tid UUID NOT NULL, \n\tbusiness_id UUID NOT NULL, \n\tresource VARCHAR(50) NOT NULL, \n\tresource_id UUID NOT NULL, \n\tactor_id UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\taction VARCHAR(30) NOT NULL, \n\tchanges JSON NOT NULL, \n\tCONSTRAINT pk_master_changes PRIMARY KEY (id), \n\tCONSTRAINT fk_master_changes_actor_id_users FOREIGN KEY(actor_id, business_id) REFERENCES users (id, business_id)\n)\n\n')
    op.execute('CREATE INDEX ix_master_changes_resource ON master_changes (business_id, resource, resource_id, created_at)')
    op.execute('\nCREATE TABLE parties (\n\ttax_id VARCHAR(100) NOT NULL, \n\tcode VARCHAR(80) NOT NULL, \n\tname VARCHAR(160) NOT NULL, \n\tid UUID NOT NULL, \n\tbusiness_id UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tcreated_by UUID NOT NULL, \n\tupdated_by UUID NOT NULL, \n\tversion INTEGER NOT NULL, \n\tactive BOOLEAN NOT NULL, \n\tarchived BOOLEAN NOT NULL, \n\tCONSTRAINT pk_parties PRIMARY KEY (id), \n\tCONSTRAINT uq_parties_business_id_code UNIQUE (business_id, code), \n\tCONSTRAINT uq_parties_business_id_id UNIQUE (business_id, id), \n\tCONSTRAINT fk_parties_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id), \n\tCONSTRAINT fk_parties_created_by_users FOREIGN KEY(created_by, business_id) REFERENCES users (id, business_id), \n\tCONSTRAINT fk_parties_updated_by_users FOREIGN KEY(updated_by, business_id) REFERENCES users (id, business_id), \n\tCONSTRAINT ck_parties_version_positive CHECK (version > 0), \n\tCONSTRAINT ck_parties_archive_inactive CHECK (NOT archived OR NOT active)\n)\n\n')
    op.execute('CREATE INDEX ix_parties_business_id ON parties (business_id)')
    op.execute('\nCREATE TABLE units (\n\tfractional BOOLEAN NOT NULL, \n\tprecision INTEGER NOT NULL, \n\tcode VARCHAR(80) NOT NULL, \n\tname VARCHAR(160) NOT NULL, \n\tid UUID NOT NULL, \n\tbusiness_id UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tcreated_by UUID NOT NULL, \n\tupdated_by UUID NOT NULL, \n\tversion INTEGER NOT NULL, \n\tactive BOOLEAN NOT NULL, \n\tarchived BOOLEAN NOT NULL, \n\tCONSTRAINT pk_units PRIMARY KEY (id), \n\tCONSTRAINT uq_units_business_id_code UNIQUE (business_id, code), \n\tCONSTRAINT ck_units_quantity_precision CHECK (precision BETWEEN 0 AND 6 AND (fractional OR precision=0)), \n\tCONSTRAINT uq_units_business_id_id UNIQUE (business_id, id), \n\tCONSTRAINT fk_units_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id), \n\tCONSTRAINT fk_units_created_by_users FOREIGN KEY(created_by, business_id) REFERENCES users (id, business_id), \n\tCONSTRAINT fk_units_updated_by_users FOREIGN KEY(updated_by, business_id) REFERENCES users (id, business_id), \n\tCONSTRAINT ck_units_version_positive CHECK (version > 0), \n\tCONSTRAINT ck_units_archive_inactive CHECK (NOT archived OR NOT active)\n)\n\n')
    op.execute('CREATE INDEX ix_units_business_id ON units (business_id)')
    op.execute('\nCREATE TABLE warehouses (\n\taddress VARCHAR(1000) NOT NULL, \n\tcode VARCHAR(80) NOT NULL, \n\tname VARCHAR(160) NOT NULL, \n\tid UUID NOT NULL, \n\tbusiness_id UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tcreated_by UUID NOT NULL, \n\tupdated_by UUID NOT NULL, \n\tversion INTEGER NOT NULL, \n\tactive BOOLEAN NOT NULL, \n\tarchived BOOLEAN NOT NULL, \n\tCONSTRAINT pk_warehouses PRIMARY KEY (id), \n\tCONSTRAINT uq_warehouses_business_id_code UNIQUE (business_id, code), \n\tCONSTRAINT uq_warehouses_business_id_id UNIQUE (business_id, id), \n\tCONSTRAINT fk_warehouses_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id), \n\tCONSTRAINT fk_warehouses_created_by_users FOREIGN KEY(created_by, business_id) REFERENCES users (id, business_id), \n\tCONSTRAINT fk_warehouses_updated_by_users FOREIGN KEY(updated_by, business_id) REFERENCES users (id, business_id), \n\tCONSTRAINT ck_warehouses_version_positive CHECK (version > 0), \n\tCONSTRAINT ck_warehouses_archive_inactive CHECK (NOT archived OR NOT active)\n)\n\n')
    op.execute('CREATE INDEX ix_warehouses_business_id ON warehouses (business_id)')
    op.execute('\nCREATE TABLE customer_profiles (\n\tbusiness_id UUID NOT NULL, \n\tparty_id UUID NOT NULL, \n\tcredit_limit NUMERIC(20, 6) NOT NULL, \n\tpayment_terms_days INTEGER NOT NULL, \n\tactive BOOLEAN NOT NULL, \n\tarchived BOOLEAN NOT NULL, \n\tCONSTRAINT pk_customer_profiles PRIMARY KEY (business_id, party_id), \n\tCONSTRAINT fk_customer_profiles_party_id_parties FOREIGN KEY(party_id, business_id) REFERENCES parties (id, business_id), \n\tCONSTRAINT ck_customer_profiles_valid_terms CHECK (credit_limit >= 0 AND credit_limit < 100000000000000 AND payment_terms_days BETWEEN 0 AND 3650), \n\tCONSTRAINT ck_customer_profiles_archive_inactive CHECK (NOT archived OR NOT active)\n)\n\n')
    op.execute("\nCREATE TABLE party_addresses (\n\tid UUID NOT NULL, \n\tbusiness_id UUID NOT NULL, \n\tparty_id UUID NOT NULL, \n\tkind VARCHAR(20) NOT NULL, \n\taddress VARCHAR(1000) NOT NULL, \n\tCONSTRAINT pk_party_addresses PRIMARY KEY (id), \n\tCONSTRAINT fk_party_addresses_party_id_parties FOREIGN KEY(party_id, business_id) REFERENCES parties (id, business_id), \n\tCONSTRAINT ck_party_addresses_address_kind CHECK (kind IN ('billing','shipping','office'))\n)\n\n")
    op.execute('CREATE INDEX ix_party_addresses_party_id ON party_addresses (party_id)')
    op.execute('\nCREATE TABLE party_contacts (\n\tid UUID NOT NULL, \n\tbusiness_id UUID NOT NULL, \n\tparty_id UUID NOT NULL, \n\tname VARCHAR(160) NOT NULL, \n\temail VARCHAR(254) NOT NULL, \n\tphone VARCHAR(50) NOT NULL, \n\tCONSTRAINT pk_party_contacts PRIMARY KEY (id), \n\tCONSTRAINT fk_party_contacts_party_id_parties FOREIGN KEY(party_id, business_id) REFERENCES parties (id, business_id)\n)\n\n')
    op.execute('CREATE INDEX ix_party_contacts_party_id ON party_contacts (party_id)')
    op.execute("\nCREATE TABLE party_roles (\n\tbusiness_id UUID NOT NULL, \n\tparty_id UUID NOT NULL, \n\trole VARCHAR(20) NOT NULL, \n\tCONSTRAINT pk_party_roles PRIMARY KEY (business_id, party_id, role), \n\tCONSTRAINT fk_party_roles_party_id_parties FOREIGN KEY(party_id, business_id) REFERENCES parties (id, business_id), \n\tCONSTRAINT ck_party_roles_party_role CHECK (role IN ('customer','supplier','vendor'))\n)\n\n")
    op.execute("\nCREATE TABLE products (\n\tsku VARCHAR(80) NOT NULL, \n\tname VARCHAR(160) NOT NULL, \n\tbarcode VARCHAR(120), \n\tqr_code VARCHAR(250), \n\tcategory_id UUID, \n\tbrand_id UUID, \n\tmanufacturer_id UUID, \n\tbase_unit_id UUID NOT NULL, \n\tclassification VARCHAR(80) NOT NULL, \n\tkind VARCHAR(20) NOT NULL, \n\tdescription VARCHAR(4000) NOT NULL, \n\tpurchase_price NUMERIC(20, 6) NOT NULL, \n\twholesale_price NUMERIC(20, 6) NOT NULL, \n\tretail_price NUMERIC(20, 6) NOT NULL, \n\tminimum_selling_price NUMERIC(20, 6) NOT NULL, \n\tminimum_stock NUMERIC(20, 6) NOT NULL, \n\tattributes JSON NOT NULL, \n\tid UUID NOT NULL, \n\tbusiness_id UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tcreated_by UUID NOT NULL, \n\tupdated_by UUID NOT NULL, \n\tversion INTEGER NOT NULL, \n\tactive BOOLEAN NOT NULL, \n\tarchived BOOLEAN NOT NULL, \n\tCONSTRAINT pk_products PRIMARY KEY (id), \n\tCONSTRAINT uq_products_business_id_sku UNIQUE (business_id, sku), \n\tCONSTRAINT uq_products_business_id_barcode UNIQUE (business_id, barcode), \n\tCONSTRAINT uq_products_business_id_qr_code UNIQUE (business_id, qr_code), \n\tCONSTRAINT fk_products_category_id_categories FOREIGN KEY(category_id, business_id) REFERENCES categories (id, business_id), \n\tCONSTRAINT fk_products_brand_id_brands FOREIGN KEY(brand_id, business_id) REFERENCES brands (id, business_id), \n\tCONSTRAINT fk_products_manufacturer_id_manufacturers FOREIGN KEY(manufacturer_id, business_id) REFERENCES manufacturers (id, business_id), \n\tCONSTRAINT fk_products_base_unit_id_units FOREIGN KEY(base_unit_id, business_id) REFERENCES units (id, business_id), \n\tCONSTRAINT ck_products_product_kind CHECK (kind IN ('stock','service','raw_material','finished_good')), \n\tCONSTRAINT ck_products_valid_prices CHECK (purchase_price >= 0 AND wholesale_price >= 0 AND retail_price >= 0 AND minimum_selling_price >= 0 AND minimum_stock >= 0 AND purchase_price < 100000000000000 AND wholesale_price < 100000000000000 AND retail_price < 100000000000000 AND minimum_selling_price < 100000000000000 AND minimum_stock < 100000000000000), \n\tCONSTRAINT uq_products_business_id_id UNIQUE (business_id, id), \n\tCONSTRAINT fk_products_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id), \n\tCONSTRAINT fk_products_created_by_users FOREIGN KEY(created_by, business_id) REFERENCES users (id, business_id), \n\tCONSTRAINT fk_products_updated_by_users FOREIGN KEY(updated_by, business_id) REFERENCES users (id, business_id), \n\tCONSTRAINT ck_products_version_positive CHECK (version > 0), \n\tCONSTRAINT ck_products_archive_inactive CHECK (NOT archived OR NOT active)\n)\n\n")
    op.execute('CREATE INDEX ix_products_base_unit_id ON products (base_unit_id)')
    op.execute('CREATE INDEX ix_products_brand_id ON products (brand_id)')
    op.execute('CREATE INDEX ix_products_business_id ON products (business_id)')
    op.execute('CREATE INDEX ix_products_category_id ON products (category_id)')
    op.execute('CREATE INDEX ix_products_manufacturer_id ON products (manufacturer_id)')
    op.execute('CREATE INDEX ix_products_name ON products (name)')
    op.execute('\nCREATE TABLE supplier_profiles (\n\tbusiness_id UUID NOT NULL, \n\tparty_id UUID NOT NULL, \n\tcredit_limit NUMERIC(20, 6) NOT NULL, \n\tpayment_terms_days INTEGER NOT NULL, \n\tactive BOOLEAN NOT NULL, \n\tarchived BOOLEAN NOT NULL, \n\tCONSTRAINT pk_supplier_profiles PRIMARY KEY (business_id, party_id), \n\tCONSTRAINT fk_supplier_profiles_party_id_parties FOREIGN KEY(party_id, business_id) REFERENCES parties (id, business_id), \n\tCONSTRAINT ck_supplier_profiles_valid_terms CHECK (credit_limit >= 0 AND credit_limit < 100000000000000 AND payment_terms_days BETWEEN 0 AND 3650), \n\tCONSTRAINT ck_supplier_profiles_archive_inactive CHECK (NOT archived OR NOT active)\n)\n\n')
    op.execute('\nCREATE TABLE vendor_profiles (\n\tbusiness_id UUID NOT NULL, \n\tparty_id UUID NOT NULL, \n\tcredit_limit NUMERIC(20, 6) NOT NULL, \n\tpayment_terms_days INTEGER NOT NULL, \n\tactive BOOLEAN NOT NULL, \n\tarchived BOOLEAN NOT NULL, \n\tCONSTRAINT pk_vendor_profiles PRIMARY KEY (business_id, party_id), \n\tCONSTRAINT fk_vendor_profiles_party_id_parties FOREIGN KEY(party_id, business_id) REFERENCES parties (id, business_id), \n\tCONSTRAINT ck_vendor_profiles_valid_terms CHECK (credit_limit >= 0 AND credit_limit < 100000000000000 AND payment_terms_days BETWEEN 0 AND 3650), \n\tCONSTRAINT ck_vendor_profiles_archive_inactive CHECK (NOT archived OR NOT active)\n)\n\n')
    op.execute("\nCREATE TABLE opening_balance_drafts (\n\tparty_id UUID NOT NULL, \n\trole VARCHAR(20) NOT NULL, \n\treference VARCHAR(80) NOT NULL, \n\taccounting_date DATE NOT NULL, \n\tamount NUMERIC(20, 6) NOT NULL, \n\tcurrency VARCHAR(3) NOT NULL, \n\taccount_id UUID, \n\toffset_account_id UUID, \n\tstatus VARCHAR(20) NOT NULL, \n\tid UUID NOT NULL, \n\tbusiness_id UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tcreated_by UUID NOT NULL, \n\tupdated_by UUID NOT NULL, \n\tversion INTEGER NOT NULL, \n\tactive BOOLEAN NOT NULL, \n\tarchived BOOLEAN NOT NULL, \n\tCONSTRAINT pk_opening_balance_drafts PRIMARY KEY (id), \n\tCONSTRAINT fk_opening_balance_drafts_party_id_parties FOREIGN KEY(party_id, business_id) REFERENCES parties (id, business_id), \n\tCONSTRAINT fk_opening_balance_drafts_account_id_accounts FOREIGN KEY(account_id, business_id) REFERENCES accounts (id, business_id), \n\tCONSTRAINT fk_opening_balance_drafts_offset_account_id_accounts FOREIGN KEY(offset_account_id, business_id) REFERENCES accounts (id, business_id), \n\tCONSTRAINT fk_opening_balance_drafts_business_id_party_roles FOREIGN KEY(business_id, party_id, role) REFERENCES party_roles (business_id, party_id, role), \n\tCONSTRAINT uq_opening_balance_drafts_business_id_party_id_role_reference UNIQUE (business_id, party_id, role, reference), \n\tCONSTRAINT ck_opening_balance_drafts_draft_only CHECK (status='draft'), \n\tCONSTRAINT ck_opening_balance_drafts_opening_amount CHECK (amount > 0 AND amount < 100000000000000 AND amount=round(amount,2)), \n\tCONSTRAINT ck_opening_balance_drafts_distinct_accounts CHECK (account_id IS NULL OR offset_account_id IS NULL OR account_id <> offset_account_id), \n\tCONSTRAINT uq_opening_balance_drafts_business_id_id UNIQUE (business_id, id), \n\tCONSTRAINT fk_opening_balance_drafts_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id), \n\tCONSTRAINT fk_opening_balance_drafts_created_by_users FOREIGN KEY(created_by, business_id) REFERENCES users (id, business_id), \n\tCONSTRAINT fk_opening_balance_drafts_updated_by_users FOREIGN KEY(updated_by, business_id) REFERENCES users (id, business_id), \n\tCONSTRAINT ck_opening_balance_drafts_version_positive CHECK (version > 0), \n\tCONSTRAINT ck_opening_balance_drafts_archive_inactive CHECK (NOT archived OR NOT active)\n)\n\n")
    op.execute('CREATE INDEX ix_opening_balance_drafts_account_id ON opening_balance_drafts (account_id)')
    op.execute('CREATE INDEX ix_opening_balance_drafts_business_id ON opening_balance_drafts (business_id)')
    op.execute('CREATE INDEX ix_opening_balance_drafts_offset_account_id ON opening_balance_drafts (offset_account_id)')
    op.execute('CREATE INDEX ix_opening_balance_drafts_party_id ON opening_balance_drafts (party_id)')
    op.execute('\nCREATE TABLE product_images (\n\tproduct_id UUID NOT NULL, \n\tstorage_key VARCHAR(100) NOT NULL, \n\tbackend VARCHAR(20) NOT NULL, \n\tcontent BYTEA, \n\tmedia_type VARCHAR(40) NOT NULL, \n\tsize INTEGER NOT NULL, \n\tid UUID NOT NULL, \n\tbusiness_id UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tcreated_by UUID NOT NULL, \n\tupdated_by UUID NOT NULL, \n\tversion INTEGER NOT NULL, \n\tactive BOOLEAN NOT NULL, \n\tarchived BOOLEAN NOT NULL, \n\tCONSTRAINT pk_product_images PRIMARY KEY (id), \n\tCONSTRAINT fk_product_images_product_id_products FOREIGN KEY(product_id, business_id) REFERENCES products (id, business_id), \n\tCONSTRAINT ck_product_images_image_size CHECK (size > 0 AND size <= 5242880), \n\tCONSTRAINT uq_product_images_business_id_id UNIQUE (business_id, id), \n\tCONSTRAINT fk_product_images_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id), \n\tCONSTRAINT fk_product_images_created_by_users FOREIGN KEY(created_by, business_id) REFERENCES users (id, business_id), \n\tCONSTRAINT fk_product_images_updated_by_users FOREIGN KEY(updated_by, business_id) REFERENCES users (id, business_id), \n\tCONSTRAINT ck_product_images_version_positive CHECK (version > 0), \n\tCONSTRAINT ck_product_images_archive_inactive CHECK (NOT archived OR NOT active), \n\tCONSTRAINT uq_product_images_storage_key UNIQUE (storage_key)\n)\n\n')
    op.execute('CREATE INDEX ix_product_images_business_id ON product_images (business_id)')
    op.execute('CREATE INDEX ix_product_images_product_id ON product_images (product_id)')
    op.execute('\nCREATE TABLE product_suppliers (\n\tbusiness_id UUID NOT NULL, \n\tproduct_id UUID NOT NULL, \n\tparty_id UUID NOT NULL, \n\tCONSTRAINT pk_product_suppliers PRIMARY KEY (business_id, product_id, party_id), \n\tCONSTRAINT fk_product_suppliers_product_id_products FOREIGN KEY(product_id, business_id) REFERENCES products (id, business_id), \n\tCONSTRAINT fk_product_suppliers_party_id_supplier_profiles FOREIGN KEY(party_id, business_id) REFERENCES supplier_profiles (party_id, business_id)\n)\n\n')
    op.execute('CREATE INDEX ix_product_suppliers_party ON product_suppliers (business_id, party_id)')
    op.execute('\nCREATE TABLE product_unit_conversions (\n\tproduct_id UUID NOT NULL, \n\tunit_id UUID NOT NULL, \n\tfactor NUMERIC(20, 6) NOT NULL, \n\tid UUID NOT NULL, \n\tbusiness_id UUID NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tcreated_by UUID NOT NULL, \n\tupdated_by UUID NOT NULL, \n\tversion INTEGER NOT NULL, \n\tactive BOOLEAN NOT NULL, \n\tarchived BOOLEAN NOT NULL, \n\tCONSTRAINT pk_product_unit_conversions PRIMARY KEY (id), \n\tCONSTRAINT fk_product_unit_conversions_product_id_products FOREIGN KEY(product_id, business_id) REFERENCES products (id, business_id), \n\tCONSTRAINT fk_product_unit_conversions_unit_id_units FOREIGN KEY(unit_id, business_id) REFERENCES units (id, business_id), \n\tCONSTRAINT uq_product_unit_conversions_business_id_product_id_unit_id UNIQUE (business_id, product_id, unit_id), \n\tCONSTRAINT ck_product_unit_conversions_positive_factor CHECK (factor > 0 AND factor < 100000000000000), \n\tCONSTRAINT uq_product_unit_conversions_business_id_id UNIQUE (business_id, id), \n\tCONSTRAINT fk_product_unit_conversions_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id), \n\tCONSTRAINT fk_product_unit_conversions_created_by_users FOREIGN KEY(created_by, business_id) REFERENCES users (id, business_id), \n\tCONSTRAINT fk_product_unit_conversions_updated_by_users FOREIGN KEY(updated_by, business_id) REFERENCES users (id, business_id), \n\tCONSTRAINT ck_product_unit_conversions_version_positive CHECK (version > 0), \n\tCONSTRAINT ck_product_unit_conversions_archive_inactive CHECK (NOT archived OR NOT active)\n)\n\n')
    op.execute('CREATE INDEX ix_product_unit_conversions_business_id ON product_unit_conversions (business_id)')
    op.execute('CREATE INDEX ix_product_unit_conversions_product_id ON product_unit_conversions (product_id)')
    op.execute('CREATE INDEX ix_product_unit_conversions_unit_id ON product_unit_conversions (unit_id)')
    install_guards()

def downgrade():
    op.drop_table('product_unit_conversions')
    op.drop_table('product_suppliers')
    op.drop_table('product_images')
    op.drop_table('opening_balance_drafts')
    op.drop_table('vendor_profiles')
    op.drop_table('supplier_profiles')
    op.drop_table('products')
    op.drop_table('party_roles')
    op.drop_table('party_contacts')
    op.drop_table('party_addresses')
    op.drop_table('customer_profiles')
    op.drop_table('warehouses')
    op.drop_table('units')
    op.drop_table('parties')
    op.drop_table('master_changes')
    op.drop_table('manufacturers')
    op.drop_table('categories')
    op.drop_table('brands')
    for name in ('erp_master_lock','erp_category_guard','erp_product_guard','erp_conversion_guard','erp_opening_guard','erp_master_archive_guard'):
        op.execute(f'DROP FUNCTION IF EXISTS {name}() CASCADE')

def install_guards():
    op.execute('''CREATE FUNCTION erp_master_lock() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Archive master records instead of deleting them' USING ERRCODE='23514'; END IF;
      PERFORM 1 FROM business_settings WHERE business_id=NEW.business_id FOR UPDATE;
      IF TG_OP='UPDATE' AND (NEW.business_id<>OLD.business_id OR NEW.id<>OLD.id OR OLD.archived) THEN
        RAISE EXCEPTION 'Master identity or archived record is immutable' USING ERRCODE='23514';
      END IF;
      RETURN NEW;
    END $$''')
    for table in ('units','categories','brands','manufacturers','warehouses','products','parties','product_unit_conversions','opening_balance_drafts','product_images'):
        op.execute(f'CREATE TRIGGER a_master_lock BEFORE INSERT OR UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION erp_master_lock()')
    op.execute('''CREATE FUNCTION erp_category_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NEW.parent_id IS NOT NULL THEN
        IF NOT EXISTS (SELECT 1 FROM categories WHERE id=NEW.parent_id AND business_id=NEW.business_id AND active AND NOT archived) THEN
          RAISE EXCEPTION 'Invalid category parent' USING ERRCODE='23514';
        END IF;
        IF EXISTS (WITH RECURSIVE ancestors AS (
          SELECT id,parent_id FROM categories WHERE id=NEW.parent_id AND business_id=NEW.business_id
          UNION SELECT c.id,c.parent_id FROM categories c JOIN ancestors a ON c.id=a.parent_id
          WHERE c.business_id=NEW.business_id) SELECT 1 FROM ancestors WHERE id=NEW.id) THEN
          RAISE EXCEPTION 'Category cycle' USING ERRCODE='23514';
        END IF;
      END IF;
      RETURN NEW;
    END $$''')
    op.execute('CREATE TRIGGER category_guard BEFORE INSERT OR UPDATE OF parent_id ON categories FOR EACH ROW EXECUTE FUNCTION erp_category_guard()')
    op.execute('''CREATE FUNCTION erp_product_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE scale integer;
    BEGIN
      IF TG_OP='UPDATE' AND NEW.base_unit_id<>OLD.base_unit_id THEN
        RAISE EXCEPTION 'Base unit is immutable' USING ERRCODE='23514';
      END IF;
      SELECT precision INTO scale FROM units WHERE id=NEW.base_unit_id AND business_id=NEW.business_id;
      IF scale IS NULL OR NEW.minimum_stock<>round(NEW.minimum_stock,scale) THEN
        RAISE EXCEPTION 'Invalid quantity precision' USING ERRCODE='23514';
      END IF;
      IF TG_OP='INSERT' OR NEW.active THEN
        IF NOT EXISTS (SELECT 1 FROM units WHERE id=NEW.base_unit_id AND business_id=NEW.business_id AND active AND NOT archived)
          OR (NEW.category_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM categories WHERE id=NEW.category_id AND business_id=NEW.business_id AND active AND NOT archived))
          OR (NEW.brand_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM brands WHERE id=NEW.brand_id AND business_id=NEW.business_id AND active AND NOT archived))
          OR (NEW.manufacturer_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM manufacturers WHERE id=NEW.manufacturer_id AND business_id=NEW.business_id AND active AND NOT archived)) THEN
          RAISE EXCEPTION 'Product references must be active' USING ERRCODE='23514';
        END IF;
      END IF;
      RETURN NEW;
    END $$''')
    op.execute('CREATE TRIGGER product_guard BEFORE INSERT OR UPDATE ON products FOR EACH ROW EXECUTE FUNCTION erp_product_guard()')
    op.execute('''CREATE FUNCTION erp_conversion_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF TG_OP='UPDATE' AND (NEW.factor<>OLD.factor OR NEW.product_id<>OLD.product_id OR NEW.unit_id<>OLD.unit_id) THEN
        RAISE EXCEPTION 'Conversion meaning is immutable' USING ERRCODE='23514';
      END IF;
      IF NOT EXISTS (SELECT 1 FROM products p JOIN units u ON u.id=NEW.unit_id AND u.business_id=p.business_id
        WHERE p.id=NEW.product_id AND p.business_id=NEW.business_id AND p.base_unit_id<>NEW.unit_id AND p.active AND NOT p.archived AND u.active AND NOT u.archived) THEN
        RAISE EXCEPTION 'Invalid conversion reference' USING ERRCODE='23514';
      END IF;
      RETURN NEW;
    END $$''')
    op.execute('CREATE TRIGGER conversion_guard BEFORE INSERT OR UPDATE OF factor,product_id,unit_id ON product_unit_conversions FOR EACH ROW EXECUTE FUNCTION erp_conversion_guard()')
    op.execute('''CREATE FUNCTION erp_opening_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE base text; kind text; profile_table text; allowed boolean;
    BEGIN
      SELECT currency INTO base FROM business_settings WHERE business_id=NEW.business_id;
      IF base<>NEW.currency THEN RAISE EXCEPTION 'Opening currency mismatch' USING ERRCODE='23514'; END IF;
      IF NOT EXISTS (SELECT 1 FROM parties WHERE id=NEW.party_id AND business_id=NEW.business_id AND active AND NOT archived) THEN
        RAISE EXCEPTION 'Inactive party' USING ERRCODE='23514';
      END IF;
      profile_table := CASE NEW.role WHEN 'customer' THEN 'customer_profiles' WHEN 'supplier' THEN 'supplier_profiles' WHEN 'vendor' THEN 'vendor_profiles' END;
      IF profile_table IS NULL THEN RAISE EXCEPTION 'Invalid party role' USING ERRCODE='23514'; END IF;
      EXECUTE format('SELECT active AND NOT archived FROM %I WHERE business_id=$1 AND party_id=$2',profile_table) INTO allowed USING NEW.business_id,NEW.party_id;
      IF allowed IS DISTINCT FROM TRUE THEN RAISE EXCEPTION 'Inactive party role' USING ERRCODE='23514'; END IF;
      IF NEW.account_id IS NOT NULL THEN
        SELECT a.kind INTO kind FROM accounts a WHERE a.id=NEW.account_id AND a.business_id=NEW.business_id AND a.active;
        IF kind IS NULL OR kind<>(CASE WHEN NEW.role='customer' THEN 'asset' ELSE 'liability' END) THEN
          RAISE EXCEPTION 'Invalid opening account' USING ERRCODE='23514';
        END IF;
      END IF;
      IF NEW.offset_account_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM accounts WHERE id=NEW.offset_account_id AND business_id=NEW.business_id AND active) THEN
        RAISE EXCEPTION 'Invalid offset account' USING ERRCODE='23514';
      END IF;
      RETURN NEW;
    END $$''')
    op.execute('CREATE TRIGGER opening_guard BEFORE INSERT OR UPDATE ON opening_balance_drafts FOR EACH ROW EXECUTE FUNCTION erp_opening_guard()')
    op.execute('''CREATE FUNCTION erp_master_archive_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE used boolean; column_name text;
    BEGIN
      IF TG_TABLE_NAME='units' THEN
      IF (NEW.precision<>OLD.precision OR NEW.fractional<>OLD.fractional) AND (
        EXISTS (SELECT 1 FROM products WHERE base_unit_id=NEW.id) OR EXISTS (SELECT 1 FROM product_unit_conversions WHERE unit_id=NEW.id)) THEN
        RAISE EXCEPTION 'Unit precision is in use' USING ERRCODE='23514';
      END IF; END IF;
      IF NEW.archived AND NOT OLD.archived THEN
        column_name := CASE TG_TABLE_NAME WHEN 'units' THEN 'base_unit_id' WHEN 'categories' THEN 'category_id' WHEN 'brands' THEN 'brand_id' WHEN 'manufacturers' THEN 'manufacturer_id' END;
        EXECUTE format('SELECT EXISTS (SELECT 1 FROM products WHERE %I=$1 AND NOT archived)',column_name) INTO used USING NEW.id;
        IF used OR (TG_TABLE_NAME='categories' AND EXISTS (SELECT 1 FROM categories WHERE parent_id=NEW.id AND NOT archived))
         OR (TG_TABLE_NAME='units' AND EXISTS (SELECT 1 FROM product_unit_conversions WHERE unit_id=NEW.id AND NOT archived)) THEN
          RAISE EXCEPTION 'Master record is in use' USING ERRCODE='23514';
        END IF;
      END IF;
      RETURN NEW;
    END $$''')
    # Separate unit-only precision access avoids referencing fields absent on other tables.
    for table in ('units','categories','brands','manufacturers'):
        op.execute(f'CREATE TRIGGER master_archive_guard BEFORE UPDATE ON {table} FOR EACH ROW EXECUTE FUNCTION erp_master_archive_guard()')
    op.execute('CREATE TRIGGER immutable_record BEFORE UPDATE OR DELETE ON master_changes FOR EACH ROW EXECUTE FUNCTION erp_immutable()')
