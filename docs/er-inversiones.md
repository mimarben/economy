# ER — Módulo de Inversiones

```mermaid
erDiagram
    INVESTMENTS_CATEGORIES {
        int id PK
        string name UK "Nombre"
        string description "Descripción"
        bool active "Activo/Inactivo"
        datetime created_at
        datetime updated_at
        datetime deleted_at
    }

    INSTRUMENTS {
        int id PK
        string name "Nombre del producto"
        string description
        string issuer "Emisor / gestora"
        enum asset_class "ETF | FUND | STOCK | CRYPTO | BOND | MANAGED_PORTFOLIO | OTHER"
        string instrument_type "Tipo específico"
        enum currency "Divisa"
        string isin UK "ISIN (activos, opcional)"
        string ticker "Ticker en el bróker"
        string exchange "Código MIC del mercado"
        string quote_currency "Divisa de cotización"
        int category_id FK "Categoría (opcional)"
        bool is_active
        datetime created_at
        datetime updated_at
        datetime deleted_at
    }

    INVESTMENTS {
        int id PK
        string description "Nombre de la posición"
        date date "Fecha de apertura"
        enum currency "Divisa"
        string dedup_hash UK
        int parent_investment_id FK "Inversión padre (agrupación)"
        int account_id FK "Cuenta"
        int category_id FK "Categoría"
        int source_id FK "Origen importación"
        datetime created_at
        datetime updated_at
        datetime deleted_at
    }

    INVESTMENT_INSTRUMENTS {
        int id PK
        int investment_id FK "Inversión"
        int instrument_id FK "Instrumento catálogo (opcional)"
        string isin "ISIN denormalizado"
        string ticker "Ticker (opcional)"
        enum market "XETR, XNAS, XLON, XPAR…"
        numeric units "Unidades iniciales"
        numeric price_per_unit "Precio por unidad"
        datetime created_at
        datetime updated_at
        datetime deleted_at
    }

    INVESTMENTS_LOGS {
        int id PK
        date date "Fecha del movimiento"
        enum action "BUY | SELL | TRANSFER | DEPOSIT | DIVIDEND | FEE | HOLD"
        numeric quantity
        numeric price_per_unit
        numeric fees
        numeric invested_amount "Importe efectivo"
        numeric current_value "Valoración bancaria (HOLD)"
        string external_ref
        string note
        enum origin "manual | provider"
        string currency
        int investment_id FK "Inversión"
        int investment_instrument_id FK "Instrumento de inversión (opcional)"
        datetime created_at
        datetime updated_at
        datetime deleted_at
    }

    MARKET_QUOTES {
        int id PK
        int instrument_id FK UK
        string isin
        numeric last_price
        string currency
        string symbol
        numeric previous_close
        string source
        string status
        datetime quoted_at
        datetime fetched_at
    }

    ACCOUNTS {
        int id PK
        string name "Nombre de la cuenta"
    }

    %% Relaciones
    INVESTMENTS_CATEGORIES ||--o{ INVESTMENTS : "categoriza"
    INVESTMENTS_CATEGORIES ||--o{ INSTRUMENTS : "clasifica"

    INVESTMENTS ||--o{ INVESTMENT_INSTRUMENTS : "tiene"
    INSTRUMENTS ||--o{ INVESTMENT_INSTRUMENTS : "asignado a"

    INVESTMENTS ||--o{ INVESTMENTS_LOGS : "movimientos"
    INVESTMENT_INSTRUMENTS ||--o{ INVESTMENTS_LOGS : "logs del instrumento"

    INVESTMENTS }o--|| ACCOUNTS : "pertenece a"
    INVESTMENTS }o--|| INVESTMENTS_CATEGORIES : "categoría"

    INSTRUMENTS ||--o| MARKET_QUOTES : "cotización actual"
```

## Flujo de datos

1. **Investment** = posición en una cuenta. Sin dinero almacenado directamente.
2. **InvestmentInstrument** = cada producto que compone la inversión, con ISIN/ticker/mercado + uds/precio inicial.
3. **%** calculado dinámicamente: `total_instrumento / suma_total_inversión × 100`.
4. **InvestmentsLogs** = movimientos (compras, ventas, dividendos…). Opcionalmente apuntan al `investment_instrument_id` concreto.
5. **Cotizaciones** = precios de mercado por instrumento del catálogo.