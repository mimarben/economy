-- Seed de la Cartera Red de MyInvestor (composición analítica)
-- =============================================================
-- Crea (de forma idempotente):
--   1. Categorías "Carteras" (padre) y "Fondos Indexados" (hijos)
--   2. Instrumento padre  MANAGED_PORTFOLIO "MyInvestor Cartera Red"
--   3. 7 instrumentos hijos FUND con su ISIN como identificador primario
--   4. 7 filas de investment_compositions vinculadas a la inversión real
--   5. Enlace investments.instrument_id -> padre para "MyI: Cartera Red"
--
-- La composición es EXPOSICIÓN ANALÍTICA: no suma patrimonio (regla FASE2).
-- El valor de la cartera sigue viniendo de la valoración manual del log.
--
-- Ejecutar (ojo: docker exec necesita -i para stdin):
--   docker exec -i economy_db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1' \
--     < api/scripts/seed_cartera_red.sql
-- Reejecutable sin duplicar nada (WHERE NOT EXISTS por todas partes).

BEGIN;

-- ============ 1. Categorías ============
INSERT INTO investments_categories (name, description, active, created_at, updated_at)
SELECT 'Carteras', 'Carteras gestionadas (robo-advisor)', true, now(), now()
WHERE NOT EXISTS (SELECT 1 FROM investments_categories WHERE name = 'Carteras');

INSERT INTO investments_categories (name, description, active, created_at, updated_at)
SELECT 'Fondos Indexados', 'Fondos de inversión indexados', true, now(), now()
WHERE NOT EXISTS (SELECT 1 FROM investments_categories WHERE name = 'Fondos Indexados');

-- ============ 2. Instrumento padre ============
INSERT INTO instruments (name, description, asset_class, category_id, instrument_type, currency, is_active, created_at, updated_at)
SELECT 'MyInvestor Cartera Red',
       'Cartera indexada gestionada por MyInvestor (robo-advisor)',
       'MANAGED_PORTFOLIO',
       (SELECT id FROM investments_categories WHERE name = 'Carteras'),
       'MANAGED_PORTFOLIO', 'EUR', true, now(), now()
WHERE NOT EXISTS (SELECT 1 FROM instruments WHERE name = 'MyInvestor Cartera Red' AND deleted_at IS NULL);

-- ============ 3. Instrumentos hijos (fondos) ============
-- (name, descripción de exposición, ISIN, peso %)
INSERT INTO instruments (name, description, asset_class, category_id, instrument_type, currency, is_active, created_at, updated_at)
SELECT d.name, d.exposure, 'FUND',
       (SELECT id FROM investments_categories WHERE name = 'Fondos Indexados'),
       'FUND', 'EUR', true, now(), now()
FROM (VALUES
    ('iShares Developed Real Estate Index Fund (IE) Institutional', '5% Renta variable inmobiliario indirecto', 'IE00B83YJG36'),
    ('Vanguard U.S. 500 Stock Index Fund EUR Acc',                   '31% Renta variable USA',                    'IE0032126645'),
    ('iShares Japan Index (IE) Instl Acc EUR',                       '5% Renta variable Japón',                   'IE00B6RVWW34'),
    ('Schroder ISF Frontier Markets Equity C Acc EUR',               '6% Renta variable Frontera',                'LU0968301142'),
    ('Amundi Index MSCI Emerging Markets IE-C',                      '20% Renta variable países emergentes',      'LU0996175948'),
    ('Amundi Index MSCI Europe IE-C',                                '27% Renta variable Europa',                 'LU0389811539'),
    ('Vanguard Global Small-Cap Index Fund',                         '6% Renta variable Small Caps',              'IE00B42W4L06')
) AS d(name, exposure, isin)
WHERE NOT EXISTS (
    SELECT 1 FROM instruments i
    JOIN instrument_identifiers idf ON idf.instrument_id = i.id
    WHERE idf.identifier_type = 'ISIN' AND idf.value = d.isin AND i.deleted_at IS NULL
);

-- Identificadores ISIN de los hijos (primario, uno por fondo que no lo tenga aún)
INSERT INTO instrument_identifiers (instrument_id, identifier_type, value, is_primary, created_at, updated_at)
SELECT i.id, 'ISIN', d.isin, true, now(), now()
FROM (VALUES
    ('iShares Developed Real Estate Index Fund (IE) Institutional', 'IE00B83YJG36'),
    ('Vanguard U.S. 500 Stock Index Fund EUR Acc',                   'IE0032126645'),
    ('iShares Japan Index (IE) Instl Acc EUR',                       'IE00B6RVWW34'),
    ('Schroder ISF Frontier Markets Equity C Acc EUR',               'LU0968301142'),
    ('Amundi Index MSCI Emerging Markets IE-C',                      'LU0996175948'),
    ('Amundi Index MSCI Europe IE-C',                                'LU0389811539'),
    ('Vanguard Global Small-Cap Index Fund',                         'IE00B42W4L06')
) AS d(name, isin)
JOIN instruments i ON i.name = d.name AND i.deleted_at IS NULL
WHERE NOT EXISTS (
    SELECT 1 FROM instrument_identifiers idf
    WHERE idf.instrument_id = i.id AND idf.identifier_type = 'ISIN' AND idf.value = d.isin
);

-- ============ 4. Composición (pesos) ============
INSERT INTO investment_compositions (
    parent_investment_id, component_instrument_id, weight, valid_from,
    note, source, created_at, updated_at
)
SELECT parent.id, child.id, d.weight, CURRENT_DATE,
       'Composición inicial de MyInvestor Cartera Red',
       'manual', now(), now()
FROM (VALUES
    ('IE00B83YJG36', 5.0),
    ('IE0032126645', 31.0),
    ('IE00B6RVWW34', 5.0),
    ('LU0968301142', 6.0),
    ('LU0996175948', 20.0),
    ('LU0389811539', 27.0),
    ('IE00B42W4L06', 6.0)
) AS d(isin, weight)
JOIN investments parent
  ON parent.description = 'MyI: Cartera Red'
 AND parent.deleted_at IS NULL
JOIN instrument_identifiers child_idf
     ON child_idf.identifier_type = 'ISIN' AND child_idf.value = d.isin
JOIN instruments child ON child.id = child_idf.instrument_id AND child.deleted_at IS NULL
WHERE NOT EXISTS (
    SELECT 1 FROM investment_compositions ic
    WHERE ic.parent_investment_id = parent.id
      AND ic.component_instrument_id = child.id
      AND ic.valid_to IS NULL
      AND ic.deleted_at IS NULL
);

-- ============ 5. Enlace con la inversión existente ============
UPDATE investments
SET instrument_id = (SELECT id FROM instruments WHERE name = 'MyInvestor Cartera Red' AND deleted_at IS NULL LIMIT 1),
    updated_at = now()
WHERE description = 'MyI: Cartera Red'
  AND deleted_at IS NULL
  AND instrument_id IS NULL;

-- Verificación
SELECT 'categories' AS what, count(*) FROM investments_categories WHERE name IN ('Carteras', 'Fondos Indexados')
UNION ALL
SELECT 'parent', count(*) FROM instruments WHERE name = 'MyInvestor Cartera Red' AND deleted_at IS NULL
UNION ALL
SELECT 'children', count(*) FROM instrument_identifiers WHERE identifier_type = 'ISIN' AND value IN
    ('IE00B83YJG36','IE0032126645','IE00B6RVWW34','LU0968301142','LU0996175948','LU0389811539','IE00B42W4L06')
UNION ALL
SELECT 'compositions', count(*) FROM investment_compositions ic
    JOIN investments p ON p.id = ic.parent_investment_id
    WHERE p.description = 'MyI: Cartera Red'
      AND ic.deleted_at IS NULL
      AND ic.valid_to IS NULL
UNION ALL
SELECT 'linked_investment', count(*) FROM investments WHERE description = 'MyI: Cartera Red' AND instrument_id IS NOT NULL AND deleted_at IS NULL;

COMMIT;
