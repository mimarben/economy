# Configuración de Categorización con IA

## Estado actual

✅ **AI funcionando correctamente** con:
- Modelo: `Qwen2.5 7B Q4_K_M` (~4.7GB)
- Hardware: AMD Ryzen 7 5800X (8 cores)
- Backend: FastAPI (economy-backend)
- Base de datos: PostgreSQL

## Arquitectura

```
┌─────────────────────────────────────────────────────────────┐
│                    Proxmox VM                                │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐          │
│  │  economy-ai │  │economy-back │  │economy-db   │          │
│  │  (Qwen2.5)  │  │  (FastAPI)  │  │  (Postgres) │          │
│  │  Port 8181  │  │  Port 5001  │  │  Port 5432  │          │
│  └─────────────┘  └─────────────┘  └─────────────┘          │
│         │              │              │                      │
│         └──────────────┴──────────────┘                      │
│                        │                                      │
│              ┌─────────▼───────────┐                         │
│              │    economy-net      │                         │
│              │   (Docker network)  │                         │
│              └─────────────────────┘                         │
└─────────────────────────────────────────────────────────────┘
```

## Servicios

### 1. FastCategorizationService (`api/services/ai/fast_categorization_service.py`)

**Características:**
- **Reglas predefinidas** (90% de transacciones):
  - Patrones regex para transacciones comunes
  - Match instantáneo sin llamada a IA
  - Cubre: supermercados, gasolina, farmacia, suscripciones, etc.

- **IA (10% de transacciones)**:
  - Solo se usa cuando no hay regla predefinida
  - Prompt optimizado para categorización financiera
  - Cache de resultados para evitar re-procesamiento

**Rendimiento:**
- Promedio: **386ms por transacción**
- Reglas predefinidas: **<1ms** (sin IA)
- IA fallback: **~1-2s** (categorías desconocidas)

### 2. CategorizationService (`api/services/rules/categorization_service.py`)

**Flujo:**
1. Obtener reglas activas ordenadas por prioridad
2. Aplicar regex matching (reglas de usuario)
3. Si no matchea → `FastCategorizationService` (IA)
4. Si IA falla → devuelve `None` (requiere revisión manual)

## Uso

### Aprendizaje por correcciones

La aplicación no reentrena Qwen ni modifica sus pesos. Al corregir manualmente la
categoría de un gasto o ingreso, el servicio puede guardar una regla regex en la
tabla `category_rules` (categoría, tipo y prioridad baja). Es una regla de la
aplicación que se vuelve a consultar en importaciones posteriores, no un cambio
permanente del modelo.

Hay una limitación importante: antes de crear la regla, el código actual consulta
el clasificador completo, incluida la IA. Si la IA ya devuelve cualquier categoría
para esa descripción, la corrección no crea una regla nueva. Además, la caché de
predicciones de `FastCategorizationService` solo vive en memoria mientras existe
esa instancia; no es el almacenamiento de lo aprendido.

Para obtener resultados más fiables hoy, conviene crear reglas explícitas desde
Categorías/Reglas para patrones estables del comercio o concepto, y corregir las
transacciones ambiguas antes de importarlas. A futuro, lo más útil sería guardar
las correcciones como reglas de alta confianza y permitir revisar/actualizar una
regla existente, en vez de entrenar un modelo nuevo con cada corrección.

### Desde el código

```python
from services.rules.categorization_service import CategorizationService

# Auto-inicializa FastCategorizationService por defecto
categorizer = CategorizationService(db, use_fast_ai=True)

# Categorizar transacción
category_id = categorizer.categorize_transaction(
    description="COMPRA EN MERCADONA",
    transaction_type="expense"
)
```

### Endpoints API

```bash
# Probar categorización
curl -X POST http://localhost:5001/api/v1/ai/categorize \
  -H "Content-Type: application/json" \
  -d '{"description": "COMPRA EN MERCADONA", "transaction_type": "expense"}'
```

## Configuración de Proxmox

### Recursos recomendados
| Recurso | Mínimo | Recomendado | Actual |
|---------|--------|-------------|--------|
| CPU | 2 cores | 4 cores | 4 cores ✅ |
| RAM | 4GB | 8GB | 8GB ✅ |
| Storage | 10GB | 20GB | 50GB ✅ |

### VM Settings
```yaml
cores: 4
memory: 8192  # 8GB
swap: 4096    # 4GB
```

## Optimización

### Para mejorar rendimiento:

1. **Usar modelo más pequeño**
   - Qwen2.5 3B en vez de 7B (50% más rápido)
   - Q4_K_M cuantización (ya usado)

2. **GPU offload** (opcional)
   - Si Proxmox tiene GPU NVIDIA
   - `--n-gpu-layers 35` para offload completo

3. **Aumentar paralelismo**
   - `--parallel 4` (actual: 2)
   - Solo si tienes CPU free cores

### Para reducir uso de memoria:

1. **Reducir context size**
   - `--ctx-size 2048` (actual: 4096)
   - Menos memoria RAM

2. **Usar cuantización más agresiva**
   - Q3_K_M (menos precisión, más rápido)
   - Q2_K (mínimo, para hardware limitado)

## Mantenimiento

### Verificar IA funciona
```bash
docker logs economy-ai --tail 10
curl http://localhost:8181/v1/models
```

### Reiniciar IA
```bash
docker-compose restart ai
```

### Ver logs del backend
```bash
docker logs economy-backend -f
```

## Resumen

✅ **Recomendación: Usar el contenedor IA**
- Funciona correctamente
- Categoriza 90% de transacciones sin IA (reglas predefinidas)
- IA solo para transacciones desconocidas (~10%)
- Rendimiento aceptable para uso personal
- Recursos Proxmox suficientes (4CPU/8GB)
