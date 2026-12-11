# Schéma de données (ERD) — Caisse POS

Diagramme entité-association Mermaid du modèle de données global, valable pour la Phase 0 et les phases suivantes.

## Organisations et configuration

```mermaid
erDiagram
    GROUP ||--o{ COMPANY : "regroupe (optionnel)"
    COMPANY ||--o{ SITE : "possède"
    SITE ||--o{ WAREHOUSE : "possède"
    SITE ||--o{ CASH_REGISTER : "possède"
    SITE ||--o{ SITE_USER : "affecte utilisateurs (jointure implicite)"

    LEGALIZATION_COUNTRIES ||--o{ COMPANY : "pays de légalisation (optionnel)"
    CURRENCY ||--o{ COMPANY : "devise par défaut"
    CURRENCY ||--o{ CURRENCY_RATE : "taux de change"
    TAX_REGIME ||--o{ COMPANY : "régime de taxe par défaut"
    TAX_CODE ||--o{ COMPANY : "codes taxes utilisés"
    PAYMENT_METHOD ||--o{ COMPANY : "moyens de paiement"
    PAYMENT_METHOD ||--o{ CUSTOMER : "moyen par défaut"
    PAYMENT_METHOD ||--o{ SUPPLIER : "moyen par défaut"
    PAYMENT_METHOD ||--o{ SALE_PAYMENT : "paiement vente"
    PAYMENT_METHOD ||--o{ CASH_PAYMENT : "ventilation caisse"

    NUMBERING_SERIES }|--|| COMPANY : "série par société"
    NUMBERING_SERIES }|--|| SITE : "série par site (optionnel)"

    COMPANY {
        int id PK
        str code UK
        str name
        str legal_name
        str country_code FK
        str currency_code
        str tax_regime_code FK
        int fiscal_year_start_month
        int fiscal_year_end_month
        str addresses
        str phone
        str email
        str vat_number
        str sage_code
        str sage_sync_status
        timestamp sage_last_sync_at
        bool is_active
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    SITE {
        int id PK
        str code UK
        int company_id FK
        str name
        str description
        str address
        str phone
        str email
        bool is_active
        str sage_code
        str sage_sync_status
        timestamp sage_last_sync_at
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    WAREHOUSE {
        int id PK
        str code UK
        int site_id FK
        str name
        str description
        str address
        bool is_active
        str sage_code
        str sage_sync_status
        timestamp sage_last_sync_at
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    CASH_REGISTER {
        int id PK
        str code UK
        int site_id FK
        str name
        int default_warehouse_id FK
        decimal opening_balance
        bool is_active
        str receipt_printer_type
        int receipt_print_width_mm
        str logo_id
        str settings
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    LEGALIZATION_COUNTRIES {
        int id PK
        str code UK (ISO alpha-3)
        str name
        str currency_code
        str default_nif_format
        str default_rccm_format
        str fiscal_id_pattern
        str numbering_rules
        bool is_active
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    CURRENCY {
        int id PK
        str code UK (ISO 4217)
        str name
        str symbol
        int decimals
        str thousands_sep
        str decimal_sep
        bool is_active
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    CURRENCY_RATE {
        int id PK
        str currency_code FK
        str base_currency_code
        decimal rate
        date rate_date
        bool is_active
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    TAX_REGIME {
        int id PK
        str code UK
        str name
        str description
        str default_tax_codes
        bool applies_to_sales
        bool applies_to_purchases
        bool is_active
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    TAX_CODE {
        int id PK
        str code UK
        str name
        decimal rate
        str account_code
        date validity_start
        date validity_end
        bool is_active
        bool is_recoverable
        str type
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    PAYMENT_METHOD {
        int id PK
        str code UK
        str name
        str type
        str currency_code
        bool requires_reference
        bool is_active
        bool is_cash
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    NUMBERING_SERIES {
        int id PK
        str code UK
        int company_id FK
        int site_id FK
        str prefix
        str suffix
        int initial_value
        int current_value
        int step
        int padding
        str format_example
        bool is_active
        timestamp last_generated_at
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }
}
```

## Utilisateurs, rôles, permissions

```mermaid
erDiagram
    USER ||--o{ USER_ROLE : "rôles"
    USER_ROLE }|--|| COMPANY : "contexte société (optionnel)"
    USER_ROLE }|--|| SITE : "contexte site (optionnel)"
    USER_ROLE ||--o{ ROLE_PERMISSION : "permissions"

    USER {
        int id PK
        str username UK
        str email UK
        str hashed_password
        str full_name
        bool is_active
        bool is_locked
        timestamp locked_at
        int locked_by_id FK
        int failed_login_attempts
        timestamp last_login_at
        str last_login_ip
        str locale
        str theme
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    USER_ROLE {
        int id PK
        int user_id FK
        str role_type
        int company_id FK
        int site_id FK
        bool is_active
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    ROLE_PERMISSION {
        int id PK
        str role_type
        int company_id FK
        int site_id FK
        str resource
        str action
        bool is_active
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    REFRESH_TOKEN {
        int id PK
        int user_id FK
        str token UK
        timestamp expires_at
        timestamp used_at
        timestamp revoked_at
        str ip_address
        str user_agent
        timestamp created_at
        timestamp updated_at
    }
```

## Articles, catégories, stock

```mermaid
erDiagram
    COMPANY ||--o{ PRODUCT : "articles"
    COMPANY ||--o{ CATEGORY : "catégories"
    CATEGORY ||--o{ CATEGORY : "hiérarchie (parent/enfant)"
    CATEGORY ||--o{ PRODUCT : "catégorie par défaut"
    WAREHOUSE ||--o{ STOCK : "niveaux de stock"
    PRODUCT ||--o{ STOCK : "mouvements rattachés"
    PRODUCT ||--o{ STOCK_MOVEMENT : "mouvements"
    WAREHOUSE ||--o{ STOCK_MOVEMENT : "mouvements"

    PRODUCT {
        int id PK
        str code UK (SKU)
        int company_id FK
        int site_id FK
        int warehouse_id FK
        str name
        str description
        str category_code FK
        str barcode
        str qr_code
        str image_id
        str unit_of_measure
        decimal purchase_price
        decimal sale_price
        bool sale_price_incl_tax
        decimal cost_price (CMUP)
        str tax_code FK
        str tax_regime_code FK
        decimal stock_min
        decimal stock_max
        bool is_active
        bool is_sold_by_unit
        decimal weight
        decimal volume
        str notes
        str sage_code
        str sage_sync_status
        timestamp sage_last_sync_at
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    CATEGORY {
        int id PK
        str code UK
        int company_id FK
        str parent_code FK (self)
        str name
        str description
        str image_id
        int sort_order
        bool is_active
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    STOCK {
        int id PK
        int product_id FK
        int warehouse_id FK
        decimal quantity
        decimal quantity_reserved
        decimal quantity_available
        decimal valuation
        timestamp last_counted_at
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    STOCK_MOVEMENT {
        int id PK
        int product_id FK
        int warehouse_id FK
        str movement_type
        decimal quantity
        decimal quantity_before
        decimal quantity_after
        str reference_code
        str reference_type
        int user_id FK
        int company_id FK
        decimal cost_price (CMUP au moment)
        str notes
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }
```

## Clients, fournisseurs

```mermaid
erDiagram
    COMPANY ||--o{ CUSTOMER : "clients"
    COMPANY ||--o{ SUPPLIER : "fournisseurs"
    CUSTOMER ||--o{ SALE : "ventes client"
    CUSTOMER ||--o{ INVOICE : "factures client"
    CUSTOMER ||--o{ CUSTOMER_NOTE : "notes"
    CUSTOMER ||--o{ CUSTOMER_CREDIT_NOTE : "avoirs"
    CUSTOMER ||--o{ CUSTOMER_DEPOSIT : "acomptes"
    SUPPLIER ||--o{ PURCHASE_ORDER : "commandes"
    SUPPLIER ||--o{ PURCHASE_RECEIPT : "réceptions"
    SUPPLIER ||--o{ SUPPLIER_INVOICE : "factures"
    SUPPLIER ||--o{ SUPPLIER_CREDIT_NOTE : "avoirs"
    SUPPLIER ||--o{ SUPPLIER_PAYMENT : "paiements"

    CUSTOMER {
        int id PK
        str code UK
        int company_id FK
        int site_id FK
        str category_code FK
        str type
        str name
        str email
        str phone
        str mobile
        str address
        str city
        str country
        str postal_code
        str fiscal_id (NIF/RCCM)
        str notes
        str tax_regime_code FK
        str payment_method_code FK
        decimal credit_limit
        decimal outstanding_balance
        bool is_active
        str sage_code
        str sage_sync_status
        timestamp sage_last_sync_at
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    SUPPLIER {
        int id PK
        str code UK
        int company_id FK
        int site_id FK
        str category_code FK
        str name
        str contact_name
        str email
        str phone
        str mobile
        str address
        str city
        str country
        str postal_code
        str fiscal_id
        str bank_account
        str notes
        str tax_regime_code FK
        str payment_method_code FK
        str payment_terms
        decimal credit_limit
        decimal outstanding_balance
        bool is_active
        str sage_code
        str sage_sync_status
        timestamp sage_last_sync_at
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    CUSTOMER_CREDIT_NOTE {
        int id PK
        int customer_id FK
        int company_id FK
        int site_id FK
        str reference
        str reason
        decimal amount
        str status
        timestamp issued_at
        int issued_by_id FK
        str applied_to_invoice_code
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    CUSTOMER_DEPOSIT {
        int id PK
        int customer_id FK
        int company_id FK
        int site_id FK
        str reference
        decimal amount
        str payment_method_code FK
        str status
        timestamp received_at
        int received_by_id FK
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    PURCHASE_ORDER {
        int id PK
        str code UK
        int supplier_id FK
        int company_id FK
        int site_id FK
        int warehouse_id FK
        str reference (fournisseur)
        str status
        str notes
        decimal total_amount
        decimal total_tax
        timestamp ordered_at
        int ordered_by_id FK
        timestamp acknowledged_at
        timestamp due_date
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    PURCHASE_RECEIPT {
        int id PK
        str code UK
        int purchase_order_id FK
        int supplier_id FK
        int company_id FK
        int site_id FK
        int warehouse_id FK
        str status
        timestamp received_at
        int received_by_id FK
        str notes
        decimal total_quantity
        decimal total_amount
        decimal total_tax
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    SUPPLIER_INVOICE {
        int id PK
        str code UK
        int purchase_receipt_id FK
        int supplier_id FK
        int company_id FK
        int site_id FK
        str reference (fournisseur)
        str status
        timestamp issue_date
        timestamp due_date
        timestamp paid_date
        str notes
        decimal total_amount
        decimal total_tax
        decimal paid_amount
        decimal remaining_amount
        str aging_bucket
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    SUPPLIER_PAYMENT {
        int id PK
        int supplier_invoice_id FK
        int supplier_id FK
        int company_id FK
        int site_id FK
        str payment_method_code FK
        decimal amount
        str reference
        timestamp payment_date
        int paid_by_id FK
        str notes
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    SUPPLIER_CREDIT_NOTE {
        int id PK
        int supplier_id FK
        int company_id FK
        int site_id FK
        str reference
        str reason
        decimal amount
        str status
        timestamp issued_at
        int issued_by_id FK
        str applied_to_invoice_code
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }
```

## Ventes, facturation, caisse

```mermaid
erDiagram
    COMPANY ||--o{ CASH_SESSION : "sessions de caisse"
    SITE ||--o{ CASH_SESSION : "sessions par site"
    CASH_REGISTER ||--o{ CASH_SESSION : "sessions par caisse"
    USER ||--o{ CASH_SESSION : "sessions ouvertes par"
    CASH_SESSION ||--o{ CASH_PAYMENT : "ventilations"
    CASH_SESSION ||--o{ CASH_CLOSING_REPORT : "rapports de clôture"
    CASH_SESSION ||--o{ SALE : "ventes au comptoir"

    COMPANY ||--o{ SALE : "ventes"
    SITE ||--o{ SALE : "ventes"
    WAREHOUSE ||--o{ SALE : "dépôt de vente"
    USER ||--o{ SALE : "caissier"
    SALE ||--o{ SALE_LINE : "lignes"
    SALE ||--o{ SALE_PAYMENT : "paiements"

    COMPANY ||--o{ INVOICE : "factures"
    SITE ||--o{ INVOICE : "factures"
    CUSTOMER ||--o{ INVOICE : "factures"
    INVOICE ||--o{ INVOICE_LINE : "lignes"
    INVOICE ||--o{ INVOICE_PAYMENT : "paiements"

    COMPANY ||--o{ PROFORMA : "devis"
    SITE ||--o{ PROFORMA : "devis"
    CUSTOMER ||--o{ PROFORMA : "devis"
    PROFORMA ||--o{ PROFORMA_LINE : "lignes"

    COMPANY ||--o{ CASH_CLOSING_REPORT : "rapports"

    CASH_SESSION {
        int id PK
        str code UK
        int cash_register_id FK
        int user_id FK
        int company_id FK
        int site_id FK
        decimal opening_balance_expected
        decimal opening_balance_actual
        decimal closing_balance_expected
        decimal closing_balance_actual
        decimal cash_difference
        str notes
        str status (opened/closed)
        timestamp opened_at
        timestamp closed_at
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    CASH_PAYMENT {
        int id PK
        int session_id FK
        str payment_method_code
        decimal amount
        str reference
        str notes
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    CASH_CLOSING_REPORT {
        int id PK
        int session_id FK
        str report_type (summary/z_report/detailed)
        str report_data
        str file_path
        timestamp generated_at
        int generated_by_id FK
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    SALE {
        int id PK
        str code UK
        int cash_session_id FK
        int cash_register_id FK
        int company_id FK
        int site_id FK
        int warehouse_id FK
        int customer_id FK
        int user_id FK (caissier)
        str payment_method_code FK
        str status (completed/voided/refunded/pending)
        str sale_type (point_of_sale/invoice/proforma/quote/credit_note)
        decimal subtotal
        decimal tax_total
        decimal total_amount
        decimal total_paid
        decimal total_change
        str notes
        timestamp voided_at
        int voided_by_id
        str voided_reason
        timestamp created_at_pos
        timestamp completed_at
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    SALE_LINE {
        int id PK
        int sale_id FK
        str product_code
        str description
        decimal quantity
        decimal unit_price
        decimal discount
        decimal discount_percent
        str tax_code FK
        decimal tax_rate
        decimal tax_amount
        decimal line_total
        int warehouse_id FK
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    SALE_PAYMENT {
        int id PK
        int sale_id FK
        str payment_method_code
        decimal amount
        str reference
        decimal change
        str notes
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    INVOICE {
        int id PK
        str code UK (numéro facture)
        int customer_id FK
        int company_id FK
        int site_id FK
        str invoice_type (sales/proforma/debit_note)
        str status (draft/issued/paid/partially_paid/overdue/cancelled/voided)
        timestamp issue_date
        timestamp due_date
        timestamp paid_date
        str notes
        decimal subtotal
        decimal tax_total
        decimal total_amount
        decimal paid_amount
        decimal remaining_amount
        str payment_method_code FK
        str sage_code
        str sage_sync_status
        timestamp sage_last_sync_at
        timestamp voided_at
        int voided_by_id
        str voided_reason
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    INVOICE_LINE {
        int id PK
        int invoice_id FK
        str product_code
        str description
        decimal quantity
        decimal unit_price
        decimal discount
        decimal discount_percent
        str tax_code FK
        decimal tax_rate
        decimal tax_amount
        decimal line_total
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    INVOICE_PAYMENT {
        int id PK
        int invoice_id FK
        int customer_id FK
        int company_id FK
        int site_id FK
        str payment_method_code FK
        decimal amount
        str reference
        timestamp payment_date
        int paid_by_id FK
        str notes
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    PROFORMA {
        int id PK
        str code UK
        int customer_id FK
        int company_id FK
        int site_id FK
        str status (draft/sent/accepted/converted_to_invoice)
        timestamp issue_date
        timestamp due_date
        str notes
        decimal subtotal
        decimal tax_total
        decimal total_amount
        str converted_to_invoice_code
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    PROFORMA_LINE {
        int id PK
        int proforma_id FK
        str product_code
        str description
        decimal quantity
        decimal unit_price
        decimal discount
        decimal discount_percent
        str tax_code FK
        decimal tax_rate
        decimal tax_amount
        decimal line_total
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }
```

## Audit et intégration Sage

```mermaid
erDiagram
    USER ||--o{ AUDIT_ENTRY : "auteur d'action"
    COMPANY ||--o{ AUDIT_ENTRY : "entreprise contextuelle"
    SITE ||--o{ AUDIT_ENTRY : "site contextuel"
    COMPANY ||--o{ SAGE_MAPPING : "mapping"
    COMPANY ||--o{ SAGE_SYNC_JOB : "jobs de sync"
    SAGE_SYNC_JOB ||--o{ SAGE_EXPORT_FILE : "fichiers générés"

    AUDIT_ENTRY {
        int id PK
        int actor_user_id FK
        int company_id FK
        int site_id FK
        str action
        str resource_type
        int resource_id
        str description
        str details (JSON)
        str ip_address
        str user_agent
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    SAGE_MAPPING {
        int id PK
        str code UK
        int company_id FK
        str mapping_type (account/family/journal/tax/write_type)
        str external_code (code Sage)
        str internal_code
        str internal_name
        str direction (dr/cr)
        str account_code
        str notes
        bool is_active
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    SAGE_SYNC_JOB {
        int id PK
        int company_id FK
        str job_type (full_sync/incremental/close_caisse/retry)
        str resource_type
        int resource_id
        str status (queued/running/success/failed/cancelled)
        str payload (JSON)
        str result (JSON)
        int attempts
        int max_attempts
        timestamp scheduled_at
        timestamp started_at
        timestamp finished_at
        str error_message
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }

    SAGE_EXPORT_FILE {
        int id PK
        int company_id FK
        int job_id FK
        str export_type (journal/etat/ecriture/listing)
        str file_name
        str file_path
        str file_type (csv/txt/xml)
        str status (generated/uploaded/error)
        int records_count
        timestamp uploaded_at
        int uploaded_by_id
        str error_message
        timestamp created_at
        timestamp updated_at
        int created_by FK
        int updated_by FK
        timestamp deleted_at
    }
```

## Notes sur la structure

- **Soft delete** : tous les modèles métier portent `deleted_at` (indexé) ; les requêtes filtrent `deleted_at IS NULL` de manière standardisée dans les repositories/services. Les tables d'audit et certains journaux peuvent choisir la suppression physique.
- **Audit** : `created_at`, `updated_at`, `created_by`, `updated_by` sur toutes les tables métier ; `AuditEntry` pour les actions sensibles (caisse, stock, Sage…).
- **Multi-organisation** : `company_id` sur toutes les entités métier ; `site_id` et `warehouse_id` là où c'est métier (ventes, stock, factures, clients/fournisseurs paramétrage par site).
- **Numérotation** : `numbering_series` gère la séquence par société/site/type de document ; les générateurs de code (facture, ticket, BC…) utilisent ce modèle.
- **Sage** : champs `sage_code`, `sage_sync_status`, `sage_last_sync_at` sur les entités synchronisables ; `sage_mapping` pour le mapping configurable ; `sage_sync_job`/`sage_export_file` pour la file et les fichiers.
- **Taxes / devises** : modèles de référence centrés sur `companies` ; aucun code de taxe ni de devise n'est en dur dans le code applicatif.
