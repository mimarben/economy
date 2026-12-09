# Despliegue de Economy en Ubuntu (Proxmox) con Nginx Proxy Manager

> Guía específica para el servidor `economy` (**192.168.1.203/24**), el dominio
> **`economy.mimarben.duckdns.org`** y el flujo de imágenes por `docker save/load`.
>
> La base de datos vive en un share de **TrueNAS** montado en `/mnt/database`.
> El `docker-compose.yml` de la raíz sigue siendo el de **desarrollo** y no se
> toca. El de producción es `docker-compose.prod.yml`.
>
> No levantes el compose de producción en el mismo host que el de desarrollo:
> ambos usan el proyecto `economy` y colisionarían contenedores y redes. En el
> servidor solo va el de producción; en tu PC, el de desarrollo.

---

## 0. Estado verificado del servidor (8-dic-2026)

| Elemento | Valor comprobado |
|---|---|
| Hostname | `economy` |
| IP | `192.168.1.203/24` en `enp6s18` (netplan, interfaz `primary` por MAC) |
| Puerta de enlace | `192.168.1.1` |
| DNS del host | `1.1.1.1`, `8.8.8.8` |
| SO | Ubuntu 24.04.5 LTS, kernel 6.8.0-147 |
| CPU / RAM | 4 vCPU / 11 GiB |
| Disco | 58 GB, ~55 GB libres |
| Docker | 29.10.1, Compose v5.8.1 |
| Usuario `miguel` | UID/GID 1000, en el grupo `docker` (988); `docker ps` funciona |
| UFW | inactivo |
| `/mnt` | vacío; no hay share de TrueNAS montado |
| NPM | `192.168.1.102` (openresty, puertos 80/81) |
| DNS del dominio | DuckDNS devuelve **192.168.1.102** (IP privada de NPM) |
| IP pública | `81.32.139.174` |
| HTTPS del dominio | todavía no responde; HTTP devuelve la página por defecto de NPM |

En desarrollo existen `economy-api:1.2` y `economy-client:1.2`, pero
`economy-client` es la imagen de **dev** (`ng serve`, 4,87 GB). Para producción
se construye `economy-web`, estática y mucho más ligera. La base de desarrollo
ocupa ~12 MB (33 tablas, `alembic_version = transfer_sides_20261207`); el dump
comprimido son ~190 KB.

---

## 1. Dimensionar la VM (respuesta corta)

| Escenario | vCPU | RAM | Disco local | Comentario |
|---|---|---|---|---|
| **3 contenedores sin IA** (web + backend + postgres) | 2 | **4 GB** | 20-32 GB | Es lo que necesitas si no usas la IA |
| 3 contenedores + IA 7B | 4 | 8-12 GB | 32-40 GB | llama.cpp 7B Q4 pide ~5-6 GB solo para el modelo |
| 3 contenedores + IA, mínimo ajustado | 4 | 8 GB | 32 GB | Justo; mejor 12 GB |

- **La base en TrueNAS no cambia la RAM**: cambia el disco. En local solo quedan
  el SO, las imágenes, los logs y el modelo de IA si lo usas.
- El disco de 60 GB de Proxmox es **thin-provisioned**: no ocupa 60 GB reales.
  No merece la pena reducirlo; si quieres, recrea la VM con 32 GB, pero no es
  necesario.
- La RAM sí se cambia en Proxmox sin reinstalar. **Si no vas a usar IA, baja a
  4 GB**; los 11-12 GB actuales solo tienen sentido con el contenedor `ai`.
- El compose deja la IA **opcional** con `profiles: ["ai"]`. Un `up -d` normal
  arranca solo web, backend y postgres.

---

## 2. Arquitectura final

```
Internet / LAN
      │  80/443
      ▼
Nginx Proxy Manager  192.168.1.102  (TLS, dominio)
      │  http://192.168.1.203:8080
      ▼
VM Ubuntu 192.168.1.203 ───────────────────────────────────────┐
│                                                              │
│  web (nginx + Angular estático)                              │
│    ├── /            → dist/economy-app/browser               │
│    ├── /health      → backend:5001/health                    │
│    └── /api/        → backend:5001/api/                      │
│                                                              │
│  backend (FastAPI) ──────────────► postgres:5432             │
│        │                                │                    │
│        └──► ai:8180 (opcional)          └──► /mnt/database/postgres
│                                              (TrueNAS)       │
└──────────────────────────────────────────────────────────────┘
```

Decisiones:

- **NPM termina el TLS**. La VM solo publica el **8080** en su IP de LAN.
- El frontend es un **build estático**; no se usa `ng serve` en producción.
- PostgreSQL, el backend y la IA **no se publican** en el host.
- El mismo origen sirve la SPA y `/api`, así que no hay CORS ni cookies cruzadas.
- La base de datos es un **bind mount** al share de TrueNAS, no un volumen Docker.

---

## 3. Preparar el servidor

### 3.1 Entrar y comprobar Docker

```bash
ssh economy

# Debe funcionar sin sudo (miguel está en el grupo docker)
docker ps
docker compose version
```

Si en algún momento ves `permission denied ... docker.sock`:

```bash
sudo usermod -aG docker miguel
# Sal y vuelve a entrar para que el grupo se aplique
exit
ssh economy
docker ps
```

Limpia los contenedores `hello-world` de las pruebas si siguen ahí:

```bash
docker container prune -f
```

### 3.2 Paquetes base

```bash
sudo apt update
sudo apt install -y nfs-common curl ca-certificates
# Solo si vas a usar iSCSI en vez de NFS:
# sudo apt install -y open-iscsi
```

Comprueba la zona horaria (los resúmenes usan `date.today()`):

```bash
timedatectl | grep "Time zone"
sudo timedatectl set-timezone Europe/Madrid
```

No toques netplan: la IP estática ya está bien configurada en
`/etc/netplan/*.yaml` con la interfaz `primary`.

### 3.3 Crear el directorio de despliegue

```bash
sudo mkdir -p /opt/economy
sudo chown miguel:miguel /opt/economy
mkdir -p /opt/economy/logs /opt/economy/backups /opt/economy/deploy
chmod 700 /opt/economy/backups
```

El backend corre como UID 1000 dentro del contenedor; `logs` debe ser suyo:

```bash
sudo chown 1000:1000 /opt/economy/logs
```

---

## 4. TrueNAS: la base de datos en `/mnt/database`

### 4.1 Qué opción usar

| Opción | Para PGDATA | Comentario |
|---|---|---|
| **iSCSI (zvol + ext4)** | **Recomendada** | Es un disco de bloque; PostgreSQL no nota la red. Más robusto. |
| **NFSv4** | Válida con cuidado | Más cómoda de montar, pero un corte de red puede corromper PGDATA. |
| **SMB/CIFS** | **No** | Semántica de locking/fsync poco fiable para PostgreSQL. Úsalo solo para backups. |

Si ya tienes un share NFS y quieres empezar rápido, usa NFS. Si quieres dormir
tranquilo, crea un zvol iSCSI para la base y deja el share NFS/SMB para backups.

### 4.2 Opción NFS (la más rápida)

**En TrueNAS** (UI o shell):

1. Crea un dataset, por ejemplo `tank/economy` (registro 128K, compresión LZ4,
   `atime` off).
2. Crea el subdirectorio de PostgreSQL y dale el UID/GID del usuario `postgres`
   de la imagen oficial (999):

   ```bash
   # Shell de TrueNAS, como root
   mkdir -p /mnt/tank/economy/postgres
   chown -R 999:999 /mnt/tank/economy/postgres
   chmod 700 /mnt/tank/economy/postgres
   ```

3. Crea un **NFS share** apuntando a `/mnt/tank/economy`.
   - Access: la IP `192.168.1.203`.
   - **Maproot User / Group: `root`** (o `no_root_squash`). Si dejas
     `root_squash`, el entrypoint de PostgreSQL no podrá hacer `chown` y el
     contenedor fallará con `Operation not permitted`.
   - Sync: `Standard` o `Always` (para PGDATA, `Always` es más seguro y más
     lento).
   - Habilita el servicio NFS.

**En el servidor Ubuntu**:

```bash
sudo mkdir -p /mnt/database

# Añade esta línea a /etc/fstab (sustituye IP y ruta del dataset)
echo '192.168.1.XXX:/mnt/tank/economy /mnt/database nfs4 _netdev,hard,proto=tcp,vers=4.2,noatime,rsize=1048576,wsize=1048576 0 0' | sudo tee -a /etc/fstab

sudo mount -a
mountpoint /mnt/database
df -hT /mnt/database

sudo mkdir -p /mnt/database/postgres
sudo chown 999:999 /mnt/database/postgres
sudo chmod 700 /mnt/database/postgres

# Verifica que el UID 999 puede escribir
sudo -u '#999' touch /mnt/database/postgres/.write-test
sudo rm /mnt/database/postgres/.write-test
```

> `hard` es intencionado: si el NAS se cae, las operaciones esperan en vez de
> devolver errores que puedan corromper la base. Un `soft` con PostgreSQL es
> una mala idea.

### 4.3 Opción iSCSI (recomendada para PGDATA)

**En TrueNAS**:

1. Crea un zvol, por ejemplo `tank/economy-db`, de 20-30 GiB, block size 16K,
   `sync=standard`.
2. Crea un target iSCSI, un extent sobre el zvol y asocia la IP
   `192.168.1.203` como initiator.
3. Habilita el servicio iSCSI.

**En el servidor Ubuntu**:

```bash
sudo apt install -y open-iscsi
sudo systemctl enable --now iscsid

sudo iscsiadm -m discovery -t sendtargets -p 192.168.1.XXX
sudo iscsiadm -m node -T iqn.2005-10.org.freenas.ctl:economy-db -p 192.168.1.XXX -l
sudo iscsiadm -m node -T iqn.2005-10.org.freenas.ctl:economy-db -p 192.168.1.XXX \
  --op update -n node.startup -v automatic

lsblk                      # localiza el nuevo disco, p. ej. /dev/sdb
# ¡OJO! Verifica dos veces el dispositivo: mkfs.ext4 borra el disco.
sudo mkfs.ext4 -L economy-db /dev/sdb
sudo mkdir -p /mnt/database
echo 'UUID=REEMPLAZA-CON-blkid /mnt/database ext4 _netdev,noatime 0 2' | sudo tee -a /etc/fstab
sudo mount -a

sudo mkdir -p /mnt/database/postgres
sudo chown 999:999 /mnt/database/postgres
sudo chmod 700 /mnt/database/postgres
```

> Con iSCSI, el `chown` funciona porque es un ext4 local. Las snapshots del zvol
> en TrueNAS son a nivel de bloque; para backups lógicos sigue usando `pg_dump`.

### 4.4 Que Docker no arranque sin el montaje

Si el share no está montado, Docker crearía `/mnt/database/postgres` en el disco
local y PostgreSQL inicializaría una base **vacía**. El compose ya usa
`create_host_path: false` para que el contenedor falle en vez de crear ese
directorio. Además, haz que Docker dependa del montaje:

```bash
sudo systemctl edit docker.service
```

Añade:

```ini
[Unit]
RequiresMountsFor=/mnt/database
After=remote-fs.target
```

Guarda y aplica:

```bash
sudo systemctl daemon-reload
sudo systemctl restart docker

mountpoint /mnt/database
docker ps
```

Si el NAS está apagado, Docker no arrancará. Es preferible a arrancar con una
base vacía; cuando vuelva el NAS, `sudo systemctl start docker`.

---

## 5. Construir y guardar las imágenes en desarrollo

### 5.1 Qué imágenes se usan en producción

| Imagen | Origen | Tamaño aprox. | Uso |
|---|---|---|---|
| `economy-api:1.2` | `api/Dockerfile` | ~382 MB | Backend FastAPI |
| `economy-web:1.2` | `client/Dockerfile.prod` | ~114 MB | Angular estático + nginx |
| `postgres:18` | Docker Hub | ~647 MB | Base de datos |
| `ghcr.io/ggml-org/llama.cpp:server-b8067` | ghcr.io | ~165 MB | IA opcional |

No uses `economy-client:1.2` en producción: es la imagen de desarrollo con
`ng serve` (4,87 GB, necesita el código montado y consume más RAM). Para
producción se construye `economy-web` con `client/Dockerfile.prod`.

### 5.2 Construir y empaquetar

Desde la raíz del repo en tu equipo:

```bash
cd /mnt/SRC/dev/economy
VERSION=$(cat VERSION)          # 1.2

docker build -t economy-api:$VERSION ./api
docker build -f client/Dockerfile.prod -t economy-web:$VERSION ./client

mkdir -p deploy/images
docker save economy-api:$VERSION economy-web:$VERSION \
  | gzip > deploy/images/economy-$VERSION-images.tar.gz

ls -lh deploy/images/economy-$VERSION-images.tar.gz
# ~118 MB comprimido
```

Si el servidor no tiene salida a Internet, guarda también las imágenes base:

```bash
docker save postgres:18 ghcr.io/ggml-org/llama.cpp:server-b8067 \
  | gzip > deploy/images/economy-$VERSION-base.tar.gz
```

### 5.3 Preparar el dump de la base de desarrollo

El contenedor de desarrollo puede estar parado. Arráncalo solo para el dump:

```bash
docker start economy_db
# Si no existe el contenedor:
# APP_VERSION=1.2 docker compose up -d postgres

docker exec economy_db pg_dump -U miguel -d economy -Fc \
  > /tmp/economy-$(date +%F).dump

ls -lh /tmp/economy-*.dump    # ~190 KB con los datos actuales
chmod 600 /tmp/economy-*.dump
```

> El dump contiene datos personales. No lo dejes en `/tmp` ni lo subas a Git;
> bórralo cuando termines.

### 5.4 Copiar al servidor

```bash
scp deploy/images/economy-1.2-images.tar.gz economy:/tmp/
scp docker-compose.prod.yml economy:/tmp/
scp /tmp/economy-$(date +%F).dump economy:/tmp/

# Solo si vas a usar la IA (4,4 GB)
rsync -avP ./model/ economy:/opt/economy/model/
```

En el servidor:

```bash
cd /opt/economy
mv /tmp/docker-compose.prod.yml .
gunzip -c /tmp/economy-1.2-images.tar.gz | docker load
docker images | grep -E 'economy|postgres'
```

Si guardaste las imágenes base:

```bash
gunzip -c /tmp/economy-1.2-base.tar.gz | docker load
```

---

## 6. Primer despliegue y migración de la base

### 6.1 Crear el `.env` de producción

No copies el `.env` de desarrollo: tiene claves reales de Eulerpool y GitHub y
credenciales de pruebas. La plantilla `.env.prod` de la raíz del repo ya apunta
al dominio correcto. Desde tu equipo:

```bash
scp .env.prod economy:/opt/economy/.env
```

En el servidor:

```bash
cd /opt/economy
chmod 600 .env
nano .env
```

Contenido mínimo (cambia todos los `REEMPLAZA`):

```dotenv
APP_ENV=production
APP_VERSION=1.2
LOG_LEVEL=INFO

# Genera con: python3 -c "import secrets; print(secrets.token_urlsafe(48))"
JWT_SECRET_KEY=REEMPLAZA_ESTO

DB_ENGINE=postgres
POSTGRES_USER=economy
POSTGRES_DB=economy
POSTGRES_HOST=postgres
POSTGRES_PORT=5432

# SOLO hexadecimal: se inserta en una URL sin escapar.
# Genera con: python3 -c "import secrets; print(secrets.token_hex(32))"
POSTGRES_PASSWORD=REEMPLAZA_ESTO

# Solo para una instalación limpia; si restauras el dump, el admin ya existe.
POSTGRES_ADMIN_EMAIL=tu_email@example.com
POSTGRES_ADMIN_PASSWORD=REEMPLAZA_ESTO

ALLOWED_ORIGINS=https://economy.mimarben.duckdns.org
EULERPOOL_API_URL=https://api.eulerpool.com
EULERPOOL_API_KEY=REEMPLAZA_ESTO

INIT_DB_ON_STARTUP=false
SEED_DB_ON_STARTUP=false
SCHEMA_INIT_STRATEGY=migrations
```

Genera los secretos:

```bash
python3 -c "import secrets; print('JWT_SECRET_KEY=' + secrets.token_urlsafe(48))"
python3 -c "import secrets; print('POSTGRES_PASSWORD=' + secrets.token_hex(32))"
python3 -c "import secrets; print('POSTGRES_ADMIN_PASSWORD=' + secrets.token_hex(24))"
```

> `APP_VERSION=1.2` es obligatorio: `docker-compose.prod.yml` lo usa para las
> etiquetas de las imágenes. Compose lee el `.env` automáticamente.
>
> `POSTGRES_PASSWORD` no debe llevar `@`, `:`, `/`, `#`, `%` ni `$`: el código la
> mete en `postgresql+psycopg2://...` sin URL-encode. El hex evita el problema.

### 6.2 Arrancar PostgreSQL sobre TrueNAS

```bash
cd /opt/economy
docker compose -f docker-compose.prod.yml config   # valida el compose
docker compose -f docker-compose.prod.yml up -d postgres
docker compose -f docker-compose.prod.yml ps
docker compose -f docker-compose.prod.yml logs --tail=50 postgres
```

Comprueba que la base se ha creado en el NAS, no en el disco local:

```bash
ls -la /mnt/database/postgres/18/docker/PG_VERSION
mountpoint /mnt/database
```

Si `PG_VERSION` no aparece, para y revisa el montaje antes de seguir. Si
PostgreSQL arrancó con el disco local vacío, habrá creado una base nueva; bórrala
solo si estás seguro de que no hay datos:

```bash
docker compose -f docker-compose.prod.yml down
sudo rm -rf /mnt/database/postgres/18   # ¡solo si es una base vacía y el montaje estaba mal!
```

### 6.3 Restaurar el dump de desarrollo

Con PostgreSQL arriba y el backend/web aún parados:

```bash
cd /opt/economy
docker compose -f docker-compose.prod.yml stop backend web 2>/dev/null || true

docker compose -f docker-compose.prod.yml exec -T postgres \
  sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner --no-privileges --single-transaction' \
  < /tmp/economy-2026-12-08.dump   # ajusta al nombre real del dump
```

`pg_restore` puede mostrar avisos de propietarios o de objetos que no existen;
son normales en un restore sobre una base recién creada. Lo importante es que
termine sin errores graves. Si es una base totalmente vacía y `--clean` se
queja, repite el comando sin `--clean`.

Verifica:

```bash
docker compose -f docker-compose.prod.yml exec -T postgres \
  sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "\dt"'

docker compose -f docker-compose.prod.yml exec -T postgres \
  sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "select * from alembic_version;"'

docker compose -f docker-compose.prod.yml exec -T postgres \
  sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "select count(*) from expenses;"'
```

Deberías ver las 33 tablas, `transfer_sides_20261207` y las ~552 filas de
`expenses` del entorno de desarrollo.

### 6.4 Alembic después de restaurar

El dump ya trae `alembic_version`. Si el código es el mismo que el de desarrollo,
no hay nada que hacer. Si has desplegado una versión posterior:

```bash
docker compose -f docker-compose.prod.yml run --rm backend alembic current
docker compose -f docker-compose.prod.yml run --rm backend alembic upgrade head
```

> La salida de `alembic` incluye la URL con la contraseña. No la compartas.

Si el dump **no** tuviera `alembic_version` (no es el caso), se marcaría con
`alembic stamp head` solo si el esquema coincide con los modelos actuales.

### 6.5 Instalación limpia (alternativa sin dump)

Si prefieres empezar de cero en vez de restaurar desarrollo:

```bash
docker compose -f docker-compose.prod.yml up -d postgres

# El chain de Alembic no tiene baseline completo: create_all + stamp.
docker compose -f docker-compose.prod.yml run --rm backend python -c "
from db.database import engine
from models import Base
Base.metadata.create_all(engine)
print(f'{len(Base.metadata.tables)} tablas creadas')
"

docker compose -f docker-compose.prod.yml run --rm backend alembic stamp head

docker compose -f docker-compose.prod.yml run --rm backend python -c "
from db.database import get_db_session
from db.users_seed import seed_admin
with get_db_session() as db:
    seed_admin(db)
print('admin creado')
"
```

### 6.6 Arrancar el stack

```bash
cd /opt/economy
docker compose -f docker-compose.prod.yml up -d
docker compose -f docker-compose.prod.yml ps

curl -fsS http://127.0.0.1:8080/health
# {"status":"ok"}

docker compose -f docker-compose.prod.yml logs --tail=100 backend
```

Prueba el login con el usuario que venía en el dump de desarrollo:

```bash
curl -fsS -H 'Content-Type: application/json' \
  -d '{"email":"TU_EMAIL","password":"TU_PASSWORD"}' \
  http://127.0.0.1:8080/api/auth/login
```

Debería devolver `access_token` y `refresh_token`. La app se abre en
`http://192.168.1.203:8080`.

### 6.7 IA opcional

```bash
# Solo si quieres arrancar llama.cpp
docker compose -f docker-compose.prod.yml --profile ai up -d ai
docker compose -f docker-compose.prod.yml logs -f ai
```

La primera carga del modelo tarda. Si no arrancas la IA, la app funciona igual;
las sugerencias de categorías devuelven vacío porque el backend captura el
`URLError` contra `http://ai:8180`.

---

## 7. Dominio y Nginx Proxy Manager

### 7.1 Proxy Host

En NPM (`http://192.168.1.102:81`): **Hosts → Proxy Hosts → Add Proxy Host**.

Pestaña **Details**:

| Campo | Valor |
|---|---|
| Domain Names | `economy.mimarben.duckdns.org` |
| Scheme | `http` |
| Forward Hostname / IP | `192.168.1.203` |
| Forward Port | `8080` |
| Cache Assets | OFF (el nginx de la app ya cachea) |
| Block Common Exploits | ON |
| Websockets Support | ON |
| Access List | **ninguna** |

Pestaña **Advanced**:

```nginx
client_max_body_size 25m;
proxy_read_timeout 300s;
proxy_send_timeout 300s;
```

> **No pongas una Access List con Basic Auth.** La SPA envía
> `Authorization: Bearer <JWT>`; el Basic de NPM pisaría el header y la API
> devolvería 401. Usa el login propio de la app, una VPN o reglas de IP.
>
> **No crees un location separado para `/api`.** El nginx de la app ya enruta
> `/api/` al backend. Un solo proxy host a `192.168.1.203:8080` es suficiente.

Antes de tocar NPM, comprueba desde otra máquina de la LAN:

```bash
curl -I http://192.168.1.203:8080/
curl -fsS http://192.168.1.203:8080/health
```

Si eso falla, el problema es la VM, no NPM.

### 7.2 HTTPS: la situación de DuckDNS

El DNS público de DuckDNS devuelve **192.168.1.102** (la IP privada de NPM), no
la IP pública `81.32.139.174`. Eso significa:

- `http://economy.mimarben.duckdns.org` funciona en la LAN (llega a NPM).
- El desafío **HTTP-01 de Let's Encrypt no puede funcionar**: Let's Encrypt no
  puede entrar a una IP privada. Si en NPM pides el certificado por HTTP-01,
  fallará.
- DuckDNS **sí** soporta un registro TXT (limitado), así que **DNS-01 sí es
  posible**, aunque NPM no trae el proveedor DuckDNS en su lista por defecto.

Tienes tres caminos:

**A. HTTPS válido solo en LAN, con DNS-01 y `acme.sh` (recomendado).**

En el host de NPM (o en otro Linux con `acme.sh`):

```bash
curl https://get.acme.sh | sh -s email=tu_email@example.com
export DuckDNS_Token="TU_TOKEN_DE_DUCKDNS"

~/.acme.sh/acme.sh --issue --dns dns_duckdns \
  -d economy.mimarben.duckdns.org

~/.acme.sh/acme.sh --install-cert -d economy.mimarben.duckdns.org \
  --key-file /root/economy.key \
  --fullchain-file /root/economy.crt
```

Luego en NPM: **SSL Certificates → Add SSL Certificate → Custom**, pega el
contenido de `/root/economy.crt` y `/root/economy.key`, y selecciona ese
certificado en la pestaña **SSL** del proxy host. Activa **Force SSL** y
**HTTP/2**. `acme.sh` renueva cada ~60 días; vuelve a importar el certificado o
automatiza la importación con la API de NPM.

**B. HTTPS válido desde Internet, con HTTP-01.**

Actualiza DuckDNS a la IP pública `81.32.139.174` y redirige TCP 80 y 443 del
router a `192.168.1.102` (NPM). Después pide el certificado en NPM por HTTP-01.
Ventaja: funciona desde cualquier sitio. Riesgo: expones la app a Internet; para
finanzas personales, valora Tailscale o Cloudflare Tunnel en vez de abrir puertos.

**C. Certificado autofirmado.**

En NPM: **SSL Certificates → Add SSL Certificate → Custom** con un certificado
autofirmado. Funciona en LAN, pero el navegador avisa. Es aceptable para un home
lab, no para uso diario.

> Si actualizas DuckDNS a la IP pública, los clientes de la LAN pueden necesitar
> NAT loopback o un DNS local que resuelva el dominio a `192.168.1.102`. Si no,
> usa Tailscale para el acceso remoto y deja el dominio en la IP privada.

### 7.3 Comprobaciones

- `https://economy.mimarben.duckdns.org/` carga la SPA.
- Recargar en `/investments` no da 404 (`try_files`).
- El login funciona.
- `/health` responde `{"status":"ok"}`.
- La primera petición a la IA puede tardar; el resto deben ser rápidas.

---

## 8. Firewall y seguridad

### 8.1 Puertos

| Servicio | Puerto en el host | Acceso permitido |
|---|---|---|
| `web` (nginx) | `192.168.1.203:8080` | solo NPM (`192.168.1.102`) |
| `backend` | ninguno | interno |
| `postgres` | ninguno | interno |
| `ai` | ninguno | interno |
| SSH | `22` | LAN / administrador |
| NPM UI | `81` (en 192.168.1.102) | solo LAN/VPN |

### 8.2 UFW

```bash
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow from 192.168.1.0/24 to any port 22 proto tcp
sudo ufw allow from 192.168.1.102 to any port 8080 proto tcp
sudo ufw enable
sudo ufw status verbose
```

**Aviso**: Docker publica los puertos saltándose UFW (inserta sus reglas antes).
El compose ya ata el 8080 a `192.168.1.203`, así que no queda expuesto en otras
interfaces. Si quieres restringirlo de verdad a NPM, usa el firewall de Proxmox
o una regla en la cadena `DOCKER-USER`. No publiques 5432, 5001 ni 8181.

### 8.3 SSH y registro

- Ya entras con clave (`ssh economy`). Si quieres endurecer SSH, desactiva
  `PasswordAuthentication` solo después de comprobar una sesión nueva.
- `POST /api/auth/register` es público. Si expones la app a Internet y no quieres
  registro abierto, bloquéalo en NPM:

  ```nginx
  location = /api/auth/register {
      return 403;
  }
  ```

- Rota la clave de Eulerpool y el PAT de GitHub si el `.env` de desarrollo se ha
  compartido fuera de tu equipo. No los copies al `.env` de producción si la app
  no los necesita.

---

## 9. Backups

### 9.1 Backup lógico con `pg_dump`

Crea `/opt/economy/deploy/backup.sh`:

```bash
#!/usr/bin/env bash
set -euo pipefail
umask 077

cd /opt/economy
set -a
# shellcheck disable=SC1091
source ./.env
set +a

mkdir -p backups
STAMP="$(date +%F-%H%M)"

docker compose -f docker-compose.prod.yml exec -T postgres \
  pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc \
  > "backups/economy-${STAMP}.dump"

find backups -type f -name 'economy-*.dump' -mtime +14 -delete
echo "Backup creado: backups/economy-${STAMP}.dump"
```

```bash
chmod +x /opt/economy/deploy/backup.sh
/opt/economy/deploy/backup.sh
ls -lh /opt/economy/backups/
```

Cron diario a las 03:30:

```cron
30 3 * * * /opt/economy/deploy/backup.sh >> /var/log/economy-backup.log 2>&1
```

- Las snapshots de TrueNAS del dataset/zvol son un complemento, no un backup
  lógico: una snapshot con PostgreSQL en marcha es crash-consistent.
- Copia los dumps fuera del NAS (otro equipo, rclone, Backblaze...). Un backup en
  el mismo TrueNAS no protege de un fallo del pool.
- Prueba una restauración de vez en cuando.

### 9.2 Restaurar

```bash
cd /opt/economy
docker compose -f docker-compose.prod.yml stop backend web

docker compose -f docker-compose.prod.yml exec -T postgres \
  sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner --no-privileges --single-transaction' \
  < backups/economy-2026-12-08-0330.dump

docker compose -f docker-compose.prod.yml start backend web
```

No uses `docker compose down -v` en producción. Aunque la base es un bind mount,
la costumbre de `-v` es peligrosa y no aporta nada aquí.

---

## 10. Actualizaciones

En desarrollo:

```bash
cd /mnt/SRC/dev/economy
VERSION=$(cat VERSION)
docker build -t economy-api:$VERSION ./api
docker build -f client/Dockerfile.prod -t economy-web:$VERSION ./client
docker save economy-api:$VERSION economy-web:$VERSION \
  | gzip > deploy/images/economy-$VERSION-images.tar.gz
scp deploy/images/economy-$VERSION-images.tar.gz economy:/tmp/
```

En el servidor:

```bash
cd /opt/economy

# 0. Backup previo
./deploy/backup.sh

# 1. Cargar la imagen nueva
gunzip -c /tmp/economy-1.3-images.tar.gz | docker load

# 2. Actualizar APP_VERSION en .env (1.3)

# 3. Migraciones (si la versión las trae)
docker compose -f docker-compose.prod.yml run --rm backend alembic upgrade head

# 4. Recrear contenedores
docker compose -f docker-compose.prod.yml up -d

# 5. Comprobar
docker compose -f docker-compose.prod.yml ps
curl -fsS http://127.0.0.1:8080/health
docker compose -f docker-compose.prod.yml logs --tail=100 backend

# 6. Limpiar imágenes viejas
docker image prune -f
```

Rollback:

```bash
# Volver a cargar la imagen anterior (misma etiqueta o una etiqueta nueva)
gunzip -c /tmp/economy-1.2-images.tar.gz | docker load
# Ajustar APP_VERSION=1.2 en .env
docker compose -f docker-compose.prod.yml up -d
```

Si la migración cambió datos y no es reversible, restaura el dump previo antes
de volver al código anterior. Toma una snapshot de la VM en Proxmox antes de
actualizar; no es un backup, pero permite volver rápido.

---

## 11. Operación y diagnóstico

### 11.1 Comandos útiles

```bash
cd /opt/economy

docker compose -f docker-compose.prod.yml ps
docker compose -f docker-compose.prod.yml logs -f --tail=100 backend
docker compose -f docker-compose.prod.yml logs -f --tail=100 postgres
docker compose -f docker-compose.prod.yml logs -f --tail=100 ai

docker stats
df -h
free -h
mountpoint /mnt/database

docker compose -f docker-compose.prod.yml exec -T postgres \
  sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "\dt"'

docker compose -f docker-compose.prod.yml run --rm backend alembic current
docker compose -f docker-compose.prod.yml run --rm backend alembic heads
```

### 11.2 Troubleshooting

| Síntoma | Causa probable | Solución |
|---|---|---|
| `permission denied ... docker.sock` | `miguel` no está en el grupo `docker` | `sudo usermod -aG docker miguel`, sal y entra |
| PostgreSQL reinicia con `chown: Operation not permitted` | NFS con `root_squash` | Maproot User `root` en el share, o pre-crear `/mnt/database/postgres` como 999:999 y usar `user: "999:999"` en el compose |
| PostgreSQL arranca con una base vacía tras reiniciar | El montaje de TrueNAS no estaba listo | `mountpoint /mnt/database`, `RequiresMountsFor` en `docker.service`, revisar `fstab` |
| `password authentication failed for user` | Cambiaste `POSTGRES_PASSWORD` después de inicializar el volumen | `ALTER USER` o restaurar el dump/volumen |
| `alembic upgrade head` falla con `relation "accounts" does not exist` | El chain de Alembic no tiene baseline | En una base vacía: `create_all` + `alembic stamp head` (sección 6.5) |
| `ModuleNotFoundError: No module named 'services.logs'` | `.dockerignore` con `logs` sin `/` | Usa `/logs` y reconstruye |
| NPM devuelve 502 | `web` caído, IP/puerto mal, firewall | `docker compose ps`, `curl http://192.168.1.203:8080/health` |
| 413 al importar | `client_max_body_size` bajo | Súbelo en `client/nginx.prod.conf` y en NPM |
| 504 en la IA | Modelo cargando, RAM insuficiente, timeout | `docker compose logs ai`, sube RAM, baja `--parallel`/`--ctx-size` |
| 404 al recargar una ruta de Angular | Falta `try_files` | Revisa `client/nginx.prod.conf` |
| CORS / mixed content | `ALLOWED_ORIGINS` mal o dominio HTTP | Usa el dominio HTTPS y `/api` relativo; sin espacios en `ALLOWED_ORIGINS` |
| El certificado de NPM no se emite | DuckDNS apunta a 192.168.1.102; HTTP-01 no puede validar | Usa DNS-01 con `acme.sh` (sección 7.2) o actualiza DuckDNS a la IP pública y abre 80/443 |
| La IA se queda sin memoria | 7B + KV cache en 8 GB | 12 GB, `--parallel 1`, o no arranques el perfil `ai` |
| `date.today()` descuadrado | Contenedor en UTC | `TZ=Europe/Madrid` (ya está en el compose) |
| `required variable APP_VERSION is missing` | `.env` sin `APP_VERSION` | Añádelo y vuelve a ejecutar Compose |
| `docker compose down -v` borró datos | Se usó `-v` en producción | Restaura el dump; nunca uses `-v` |

### 11.3 Logs

- Backend: `/opt/economy/logs/app.log` (rota a diario, 7 backups) y
  `docker compose logs backend`.
- Web: `docker compose logs web`.
- NPM: pestaña **Logs** del proxy host.
- PostgreSQL: `docker compose logs postgres`.
- IA: `docker compose logs ai`.

---

## 12. Checklist final

- [ ] `miguel` en el grupo `docker`; `docker ps` funciona sin sudo.
- [ ] Dataset/zvol de TrueNAS creado y montado en `/mnt/database`.
- [ ] `/mnt/database/postgres` propiedad de `999:999` y `chmod 700`.
- [ ] Docker depende del montaje (`RequiresMountsFor=/mnt/database`).
- [ ] `.env` de producción con `APP_VERSION=1.2`, secretos nuevos y
      `ALLOWED_ORIGINS=https://economy.mimarben.duckdns.org`; `chmod 600`.
- [ ] Imágenes `economy-api:1.2` y `economy-web:1.2` cargadas en el servidor.
- [ ] Dump de desarrollo restaurado; 33 tablas y `alembic_version` correctos.
- [ ] Login con el usuario de desarrollo funciona.
- [ ] `curl http://127.0.0.1:8080/health` responde `{"status":"ok"}`.
- [ ] NPM proxy host a `192.168.1.203:8080`, sin Access List Basic.
- [ ] HTTPS resuelto por DNS-01 (LAN) o HTTP-01 (público); Force SSL y HTTP/2.
- [ ] UFW activo; solo 22 y 8080; 5432/5001/8181 no publicados.
- [ ] Backup diario programado y **restauración probada**.
- [ ] Copia offsite de los dumps.
- [ ] `unattended-upgrades` activo (si no lo está ya).
- [ ] Snapshot de Proxmox antes de la primera actualización.
- [ ] Decidido si la IA se arranca con `--profile ai` y RAM ajustada.
- [ ] El `docker-compose.yml` de desarrollo sigue intacto para tu PC.
