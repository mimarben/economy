# Publicar Economy en `economy.home.arpa` (AdGuard + Caddy) y CI

Guía de despliegue y migración para la infraestructura actual:

- **DNS**: AdGuard Home en `192.168.1.111`.
- **Reverse proxy**: Caddy en `192.168.1.112`, dominio `economy.home.arpa` con TLS interno.
- **Servidor de la app**: `economy` / `192.168.1.203`, con Docker y PostgreSQL sobre el zvol iSCSI de TrueNAS montado en `/opt/economy/postgres`.
- **Imágenes**: se construyen en local con `make prod-save` y viajan por `docker save` → `ssh` → `docker load` (el mismo comando acepta `LOCAL_ONLY=1` para guardar solo el tar). Como alternativa, GitHub Actions las construye y publica en GHCR.

El detalle paso a paso de la base de datos está en
[`docs/003-database/migrar-base-datos-a-servidor.md`](../docs/003-database/migrar-base-datos-a-servidor.md).
Este documento integra ese procedimiento con el dominio nuevo, Caddy, AdGuard,
el comando de `make` y el CI.

> Esta guía **no se ejecuta sola**: los pasos de servidor los lanzas tú.

---

## Estado verificado (20-dic-2026)

| Elemento | Estado comprobado |
| --- | --- |
| DNS | AdGuard `192.168.1.111`; `economy.home.arpa` ya resuelve a `192.168.1.112` |
| Caddy | `192.168.1.112`, puertos 80/443, redirige HTTP→HTTPS, `tls internal` (Caddy Local Authority, certificado de 12 h). Ahora devuelve **502** porque aún no hay nada escuchando en `192.168.1.203:8080` |
| Servidor `economy` | `192.168.1.203`, Ubuntu 26.04.1 LTS (base Debian), Docker 29.10.2, Compose v5.8.1, `miguel` en grupo `docker`, **0 contenedores** |
| Imágenes en servidor | solo `hello-world`; falta `postgres:18`, `economy-api:1.2` y `economy-web:1.2` |
| iSCSI | `/dev/sdb` xfs montado en `/opt/economy/postgres` (zvol TrueNAS), vacío y `root:root` |
| `/opt/economy` | `backups` (700), `deploy`, `etc` (vacío), `logs` (de `miguel`) |
| Repo local | imágenes `postgres:18`, `economy-api:1.2` y `economy-web:1.2` ya construidas; `economy-client:1.2` es la de desarrollo y **no** se usa en producción |
| GitHub | `https://github.com/mimarben/economy`, rama `master`; ya existe `.github/workflows/ci.yml` |

## Arquitectura

```
Clientes de la LAN (DNS = AdGuard 192.168.1.111)
        │  https://economy.home.arpa → 192.168.1.112
        ▼
Caddy 192.168.1.112:443  (TLS interno, certificado local)
        │  http://192.168.1.203:8080
        ▼
Servidor economy 192.168.1.203
  frontend (nginx + Angular, imagen economy-web)
        │  /api/ y /health
        ▼
  backend (FastAPI, imagen economy-api) ──► postgres:18
                                                │
                                                ▼
                                    /opt/economy/postgres/data
                                      (iSCSI /dev/sdb, TrueNAS)
```

Detalles importantes:

- Caddy está en **otra máquina** (`192.168.1.112`), así que el frontend debe
  seguir publicado en `192.168.1.203:8080`. No lo cambies a `127.0.0.1`.
- `.home.arpa` es un dominio reservado para redes locales: ningún CA público
  puede emitir certificado. Por eso Caddy usa su CA interna (`tls internal`) y
  los clientes deben confiar en la CA raíz de Caddy.
- PostgreSQL, backend y la IA no se publican al host; solo el frontend en
  `192.168.1.203:8080`.
- La configuración de producción vive en `/opt/economy/etc`
  (`docker-compose.yml` + `.env`), no en la raíz del repo.

## Reglas de oro

1. **No toques la base local** (`database/postgres/`). La migración solo lee de
   local y escribe en el servidor.
2. **No uses `backups/restore_postgres.sh`** durante la migración: borra la BD
   local `economy`. Para probar el dump usa `economy_test`.
3. **Nunca ejecutes `docker compose down -v`** en producción.
4. **No copies el `.env` de desarrollo** al servidor: tiene credenciales de
   desarrollo. Usa `.env.prod` y rellena los secretos.
5. No levantes el compose de producción en tu PC: usa el mismo proyecto
   (`name: economy`) y colisionaría con el de desarrollo.

---

## 1. Construir y empaquetar las imágenes en local

El `Makefile` ya tiene los objetivos de producción; **la única fuente de la
versión es el fichero `VERSION`** (ahora `1.2`). De ahí salen los tags de las
imágenes, el nombre del tar, `APP_VERSION` en el `.env` del servidor y la
versión que publica el CI. No hay que tocar `APP_VERSION` a mano en ningún
sitio:

```bash
cd /mnt/SRC/dev/economy

make version             # muestra el contenido de VERSION
make prod-config         # copia compose + VERSION al servidor y actualiza APP_VERSION en .env
make prod-build          # solo construye economy-api:<VERSION> y economy-web:<VERSION>
make prod-save           # prod-config + build + docker save local + docker load en economy
make prod-save-postgres  # solo la primera vez: postgres:18 (save + load en economy)
make save-prod           # alias de prod-save
make prod-load           # sincroniza config/VERSION y recarga en economy el tar ya guardado
```

`prod-save` y `prod-save-postgres` generan el tar en `deploy/images/` y, por
defecto, lo envían por SSH a `economy` y hacen `docker load` allí (no deja
ficheros temporales en la VM: el tar viaja por stdin). Antes de cargar las
imágenes, `prod-save` ejecuta `prod-config`, que:

- copia `docker-compose.prod.yml` → `/opt/economy/etc/docker-compose.yml`,
- copia `VERSION` → `/opt/economy/etc/VERSION`,
- fija `APP_VERSION=<VERSION>` en `/opt/economy/etc/.env` (sin tocar los
  secretos).

Si la VM no está accesible o solo quieres el fichero local:

```bash
make prod-save LOCAL_ONLY=1
```

Resultado:

- `deploy/images/economy-<VERSION>-images.tar.gz` (hoy
  `economy-1.2-images.tar.gz`, ~120 MB comprimido) y su `.sha256`.
- `deploy/images/postgres-18.tar.gz` (~200 MB) para la primera instalación.

Comprueba las imágenes en local **y en la VM**:

```bash
docker images | grep -E 'economy-(api|web)|postgres'       # local
ssh economy 'docker images | grep -E "economy-(api|web)|postgres"'   # VM
```

> `make prod-save` no usa `economy-client:<VERSION>` (imagen de desarrollo con
> `ng serve`): el frontend de producción es `economy-web`, estático con nginx.

---

## 2. Preparar el servidor `economy` (192.168.1.203)

### 2.1 Comprobar el montaje iSCSI

```bash
ssh economy
mountpoint /opt/economy/postgres
findmnt /opt/economy/postgres      # debe ser /dev/sdb xfs, no autofs
df -h /opt/economy/postgres        # ≈30G
ls -A /opt/economy/postgres        # vacío (o lost+found)
```

Si no está montado, para y arregla iSCSI antes de seguir
(`sudo systemctl restart iscsid; iscsiadm -m session` y revisa el target
`economy-db` en TrueNAS).

### 2.2 Directorios y permisos

```bash
sudo mkdir -p /opt/economy/postgres/data
sudo chown 999:999 /opt/economy/postgres/data
sudo chmod 700 /opt/economy/postgres/data
ls -ld /opt/economy/postgres/data   # drwx------ 2 999 999

# Logs del backend (el contenedor corre como UID 1000)
sudo chown -R 1000:1000 /opt/economy/logs
```

El subdirectorio `data` es deliberado: con `create_host_path: false` en el
compose, si el iSCSI desaparece Docker se niega a arrancar en lugar de crear
una BD vacía en el disco local.

### 2.3 Cargar `postgres:18`

Basta con ejecutar `make prod-save-postgres` en local: guarda el tar y lo carga
en la VM por SSH. Si lo generaste con `LOCAL_ONLY=1`, cárgalo a mano:

```bash
# en local
make prod-load-postgres
# o, si no existe el tar: make prod-save-postgres LOCAL_ONLY=1

# comprobar en la VM
ssh economy 'docker images | grep postgres'   # postgres  18
```

### 2.4 Copiar compose y `.env`

```bash
# en local
scp .env.prod economy:/opt/economy/etc/.env
ssh economy 'chmod 600 /opt/economy/etc/.env'
make prod-config   # copia compose + VERSION y añade APP_VERSION=<VERSION> al .env
```

> `make prod-config` no sobrescribe tu `.env` ni toca los secretos: solo
> actualiza la línea `APP_VERSION`. Si `.env` no existe en el servidor, falla
> con un mensaje claro. No copies el `.env` de desarrollo.

En el servidor, edita `/opt/economy/etc/.env` y rellena los `REEMPLAZA_ESTO`:

```bash
ssh economy
nano /opt/economy/etc/.env
```

Genera secretos nuevos (distintos de los de desarrollo):

```bash
python3 -c "import secrets; print('JWT_SECRET_KEY=' + secrets.token_urlsafe(48))"
python3 -c "import secrets; print('POSTGRES_PASSWORD=' + secrets.token_hex(32))"
python3 -c "import secrets; print('POSTGRES_ADMIN_PASSWORD=' + secrets.token_hex(24))"
```

Valores clave que deben quedar así:

```dotenv
APP_ENV=production
# APP_VERSION lo añade/actualiza `make prod-config` desde VERSION
POSTGRES_USER=economy
POSTGRES_DB=economy
POSTGRES_HOST=postgres
POSTGRES_PORT=5432
DB_ENGINE=postgres
ALLOWED_ORIGINS=https://economy.home.arpa
INIT_DB_ON_STARTUP=false
SEED_DB_ON_STARTUP=false
SCHEMA_INIT_STRATEGY=migrations
```

> `POSTGRES_PASSWORD` solo hexadecimal (se inserta en una URL sin escapar).
> `ALLOWED_ORIGINS` sin espacios ni barra final. **No pongas `APP_VERSION` a
> mano**: sale de `VERSION` al ejecutar `make prod-config` (o `make prod-save`).

Compose se ejecuta **desde `/opt/economy/etc`**; el proyecto se llama `economy`
y el contenedor de BD será `economy-postgres-1` (no `economy-db`, que es el
nombre del entorno local). Valida la configuración:

```bash
cd /opt/economy/etc
docker compose config >/dev/null && echo "compose OK"
```

---

## 3. Migrar la base de datos

Resumen operativo; el detalle y las comprobaciones ampliadas están en
[`docs/003-database/migrar-base-datos-a-servidor.md`](../docs/003-database/migrar-base-datos-a-servidor.md).

### 3.1 Arrancar PostgreSQL y verificar que escribe en el zvol

```bash
ssh economy
cd /opt/economy/etc
docker compose up -d postgres
docker compose ps                      # healthy (la primera vez tarda ~30 s)
```

Verificación crítica:

```bash
docker compose exec -T postgres df -h /var/lib/postgresql/18/docker
# Debe mostrar /dev/sdb y ~30G. Si sale overlay o /dev/sda1, PARA y revisa el paso 2.1.

ls /opt/economy/postgres/data/18/docker/PG_VERSION
docker compose exec -T postgres psql -U economy -d economy -c 'select version();'
```

### 3.2 Volcar la BD local (solo lectura)

```bash
# en local
cd /mnt/SRC/dev/economy
docker exec economy-db pg_dump -U miguel -d economy -Fc \
  > backups/economy_migrate_$(date +%Y%m%d_%H%M).dump
ls -lh backups/economy_migrate_*.dump
```

> Sin `-t`: `docker exec -t ... > fichero` corrompe binarios.
> Opcional: prueba el dump en una BD desechable `economy_test` (paso 5b del
> manual de BD) antes de enviarlo.

Transferir al servidor:

```bash
scp backups/economy_migrate_*.dump economy:/opt/economy/backups/
```

### 3.3 Restaurar en el servidor

```bash
ssh economy
cd /opt/economy/etc
docker compose exec -T postgres pg_restore -U economy -d economy \
  --no-owner --no-privileges --exit-on-error -v \
  < /opt/economy/backups/economy_migrate_*.dump

docker compose exec -T postgres psql -U economy -d economy -c 'ANALYZE;'
```

Si fallara a mitad (nunca afecta a lo local), limpia **solo la BD del
servidor** y repite:

```bash
docker compose exec -T postgres dropdb -U economy economy
docker compose exec -T postgres createdb -U economy economy
# vuelve a lanzar el pg_restore
```

### 3.4 Verificar que local y servidor coinciden

```bash
# en local
Q="select 'select '''||tablename||''', count(*) from \"'||tablename||'\";' \
    from pg_tables where schemaname='public' order by tablename"
docker exec economy-db psql -U miguel -d economy -At -c "$Q" > /tmp/opencode/counts.sql
docker exec -i economy-db psql -U miguel -d economy -At -F'|' -f - \
  < /tmp/opencode/counts.sql > /tmp/opencode/counts_local.txt

# contra el servidor
ssh economy "docker compose -f /opt/economy/etc/docker-compose.yml exec -T postgres \
  psql -U economy -d economy -At -F'|' -f -" < /tmp/opencode/counts.sql \
  > /tmp/opencode/counts_srv.txt

diff /tmp/opencode/counts_local.txt /tmp/opencode/counts_srv.txt && echo "IDÉNTICAS ✔"
```

---

## 4. Cargar las imágenes de la app y arrancar el stack

`make prod-save` ya dejó `economy-api:<VERSION>` y `economy-web:<VERSION>`
(hoy `1.2`) cargadas en la VM. Si las habías generado con `LOCAL_ONLY=1`,
cárgalas con `make prod-load` (que también sincroniza `VERSION` y
`APP_VERSION`). Compruébalo:

```bash
ssh economy 'docker images | grep -E "economy-(api|web)"'
# economy-api:1.2  …  economy-web:1.2
```

Arrancar (con `postgres` ya sano):

```bash
cd /opt/economy/etc
docker compose up -d
docker compose ps
docker compose logs --tail=100 backend
```

Comprobar el frontend **por la IP de la LAN** (el puerto está atado a
`192.168.1.203`, no a `127.0.0.1`):

```bash
curl -fsS http://192.168.1.203:8080/health     # {"status":"ok"}
curl -I http://192.168.1.203:8080/             # 200 / 304
```

Si has desplegado una versión posterior a la del dump, aplica migraciones:

```bash
cd /opt/economy/etc
docker compose run --rm backend alembic current
docker compose run --rm backend alembic upgrade head
```

> La salida de `alembic` incluye la URL con contraseña: no la compartas.

---

## 5. Publicar el dominio con AdGuard y Caddy

### 5.1 AdGuard Home (DNS)

La reescritura ya existe: `economy.home.arpa` → `192.168.1.112`.

- En AdGuard: **Filters → DNS rewrites** (o *Rewrites*):
  `economy.home.arpa` → `192.168.1.112`.
- Verifica desde un cliente de la LAN que usa AdGuard como DNS:

```bash
dig @192.168.1.111 economy.home.arpa +short   # debe devolver 192.168.1.112
getent hosts economy.home.arpa                # 192.168.1.112
```

- Los dispositivos deben usar `192.168.1.111` como DNS (normalmente vía DHCP).
  Si un móvil usa DNS cifrado (DoH/DoT) propio, saltará AdGuard y no resolverá
  el dominio: desactiva ese DNS privado o añade una entrada `hosts` local.

### 5.2 Caddy (192.168.1.112)

El bloque del sitio debe apuntar al frontend del servidor y usar TLS interno:

```caddyfile
economy.home.arpa {
    tls internal
    reverse_proxy 192.168.1.203:8080
}
```

Recarga y valida (ajusta la ruta si Caddy corre dentro de un contenedor/LXC):

```bash
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl reload caddy       # o: caddy reload --config /etc/caddy/Caddyfile
```

Comprobaciones desde un cliente:

```bash
curl -k -fsS https://economy.home.arpa/health   # {"status":"ok"}
curl -k -I https://economy.home.arpa/           # HTTP/2 200
```

Antes del despliegue, Caddy devolvía 502 porque no había upstream; tras
arrancar el frontend debe responder 200.

### 5.3 Confiar en la CA interna de Caddy (quitar el aviso del navegador)

Caddy emite certificados de hoja de 12 h con su CA local y los renueva solo.
El navegador avisará mientras no confíes en la **CA raíz** (no hace falta
confiar en el certificado de hoja).

Localiza la raíz en la máquina de Caddy (ruta habitual si corre como usuario
`caddy`):

```bash
sudo find / -name root.crt -path '*caddy*' 2>/dev/null
# p. ej. /var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt
```

Cópiala a tus dispositivos e instálala como autoridad de confianza:

- **Linux**: `sudo cp root.crt /usr/local/share/ca-certificates/caddy-root.crt`
  y `sudo update-ca-certificates`.
- **Windows**: doble clic → *Instalar certificado* → *Equipo local* →
  *Entidades de certificación raíz de confianza*.
- **macOS**: Acceso a Llaveros → *Sistema* → confiar siempre.
- **iOS**: instalar perfil y activar en *Ajustes → General → Información →
  Ajustes de confianza de certificados*.
- **Android**: *Ajustes → Seguridad → Cifrado y credenciales → Instalar
  certificado → CA*.

> `curl -k` vale para pruebas, no para scripts permanentes. Si no quieres
> instalar la CA en todos los dispositivos, asume el aviso del navegador o
> plantéate un dominio real con Let's Encrypt.

### 5.4 Firewall del servidor (si UFW está activo)

Caddy (`192.168.1.112`) necesita llegar a `192.168.1.203:8080`:

```bash
sudo ufw allow from 192.168.1.112 to any port 8080 proto tcp
sudo ufw status verbose
```

No publiques `5432`, `5001` ni `8181`. El compose ya ata el `8080` a la IP de
la LAN.

### 5.5 Checklist de publicación

- [ ] `https://economy.home.arpa/` carga la SPA.
- [ ] Recargar en `/investments` (u otra ruta) no da 404.
- [ ] `/health` responde `{"status":"ok"}`.
- [ ] Login con el usuario del dump funciona.
- [ ] La CA de Caddy está confiada en tus dispositivos (sin aviso).
- [ ] `ALLOWED_ORIGINS=https://economy.home.arpa` en
      `/opt/economy/etc/.env` y backend recreado tras cambiarlo.
- [ ] Logs del backend escribiendo en `/opt/economy/logs/app.log`.
- [ ] Backup lógico probado y copia fuera del zvol (TrueNAS).

---

## 6. CI con GitHub Actions

### 6.1 Qué puede y qué no puede hacer el CI

GitHub Actions no puede desplegar directamente en `192.168.1.203`: el runner
`ubuntu-latest` corre en Internet y esa IP es privada, detrás de tu router.
Eso es lo que no funciona del "CI despliega solo".

Lo que **sí** puede hacer:

| Enfoque | Qué hace CI | Despliegue | Cuándo usarlo |
| --- | --- | --- | --- |
| **Local + `docker save`** (actual) | Valida que las imágenes construyen y tests | Manual: `make prod-save` (build + save + `docker load` en `economy`) | Sin registro ni login; flujo actual |
| **CI → GHCR → servidor** | Tests + build + push a `ghcr.io` en tags | En servidor: `docker pull` + `docker tag` + `compose up` | Cómodo si el servidor tiene salida a Internet |
| **CI → artifact tar.gz** | Build + `docker save` + `upload-artifact` | Descargar artifact → `scp` → `docker load` | Quieres que el tar salga de CI, no de tu PC |
| **Runner self-hosted / Tailscale** | Build + despliegue real por SSH | Automático | Cuando quieras CD de verdad; más mantenimiento y riesgo |

La configuración que ya hay en el repo es la primera + la segunda: CI construye
y, al empujar un tag `v*`, publica en GHCR. El servidor puede seguir usando
`docker save` o cambiar a `docker pull` cuando quieras.

### 6.2 Workflow incluido: `.github/workflows/ci.yml`

- **Disparadores**: push a `master`, pull requests, tags `v*` y ejecución
  manual (`workflow_dispatch`).
- **Versión**: sale siempre del fichero `VERSION` (hoy `1.2`). En un tag
  `v*`, el workflow comprueba que el tag coincide con `v$(cat VERSION)`; si no,
  falla (así no se publican imágenes con una versión que no toca).
- **Job `images`**: construye `api` y `client/Dockerfile.prod` con Buildx. En
  push/PR **solo construye** (sin publicar). En tags `v*` hace login en GHCR
  con `GITHUB_TOKEN` y publica:
  - `ghcr.io/mimarben/economy-api:<version>` y `:sha-<commit>`
  - `ghcr.io/mimarben/economy-web:<version>` y `:sha-<commit>`
- **Job `backend-tests`**: instala `pytest` y ejecuta `api/tests` con
  `DB_ENGINE=sqlite`. **Ojo**: a fecha de hoy la suite local tiene **66 fallos
  de 316** por fixtures desactualizadas (p. ej. `instrument_id` ya no es
  argumento de `Investment`). Por eso el job lleva `continue-on-error: true`:
  es informativo. Cuando arregles los tests, quita esa línea para que sea un
  check bloqueante. Los tests de Angular (`ng test`) no están en el workflow
  porque requieren Karma/Chrome y no son fiables en CI todavía.

No hace falta configurar ningún secret para publicar en GHCR: el workflow usa
el `GITHUB_TOKEN` automático con `permissions: packages: write`. Los paquetes
se crean privados por defecto.

### 6.3 Hacer una release

Cuando quieras publicar una versión nueva:

```bash
# 1. Sube la versión en VERSION (única fuente de verdad)
printf '1.3\n' > VERSION
git add VERSION
git commit -m "release 1.3"
git tag v1.3
git push origin master --tags
```

En GitHub → **Actions** verás el workflow; al terminar el tag aparecerán las
imágenes en **Packages** del repo/owner.

> Para llevarlo al servidor no edites `.env` a mano: ejecuta
> `make prod-config` (o `make prod-save`), que copia `VERSION` y actualiza
> `APP_VERSION` en `/opt/economy/etc/.env`.

### 6.4 Desplegar desde GHCR (alternativa a `docker save`)

El compose de producción espera las etiquetas locales `economy-api:<version>`
y `economy-web:<version>`, así que tras hacer `pull` hay que etiquetarlas.
`make prod-config` ya dejó la versión en `/opt/economy/etc/VERSION` y
`APP_VERSION` en `.env`; en el servidor puedes leerla de ahí:

**Si haces públicos los paquetes** (GitHub → Packages → imagen → *Package
settings* → *Change visibility* → Public), no hace falta login:

```bash
# en local: sincroniza VERSION, compose y APP_VERSION en el servidor
make prod-config

# en el servidor
ssh economy
cd /opt/economy/etc
VERSION=$(cat VERSION)
docker pull ghcr.io/mimarben/economy-api:$VERSION
docker pull ghcr.io/mimarben/economy-web:$VERSION
docker tag ghcr.io/mimarben/economy-api:$VERSION economy-api:$VERSION
docker tag ghcr.io/mimarben/economy-web:$VERSION economy-web:$VERSION
```

**Si los dejas privados**, crea un PAT con permiso `read:packages` y haz login
en el servidor (mejor pasando el token por stdin, sin dejarlo en el historial):

```bash
read -rs GHCR_TOKEN && echo "$GHCR_TOKEN" | docker login ghcr.io -u mimarben --password-stdin
cd /opt/economy/etc && VERSION=$(cat VERSION)
docker pull ghcr.io/mimarben/economy-api:$VERSION
docker pull ghcr.io/mimarben/economy-web:$VERSION
docker tag ghcr.io/mimarben/economy-api:$VERSION economy-api:$VERSION
docker tag ghcr.io/mimarben/economy-web:$VERSION economy-web:$VERSION
docker logout ghcr.io   # opcional si no vas a volver a tirar pronto
```

Y el despliegue normal (desde `/opt/economy/etc`, con `VERSION` ya cargada):

```bash
# backup previo (pg_dump) antes de tocar nada
docker compose run --rm backend alembic upgrade head
docker compose up -d
docker compose ps
curl -fsS http://192.168.1.203:8080/health
```

> Si algún día quieres olvidarte del `docker tag`, cambia en
> `docker-compose.prod.yml` las líneas `image:` a
> `ghcr.io/mimarben/economy-api:${APP_VERSION}` y
> `ghcr.io/mimarben/economy-web:${APP_VERSION}`. No se ha hecho ahora para no
> romper el flujo de `docker save` con nombres locales.

### 6.5 Si algún día quieres despliegue automático real

Opciones, de menos a más esfuerzo:

1. **Cron en el servidor** que mire una versión y haga `docker pull` +
   `compose up -d` (estilo Watchtower). Sencillo, pero mezcla build y deploy
   sin revisión; para una app de finanzas personales no es lo ideal.
2. **Runner self-hosted** (LXC/VM en la LAN o el propio Proxmox) registrado en
   el repo: el job de tag hace `ssh economy` y ejecuta el despliegue. Ventaja:
   alcanza la IP privada. Riesgo: el runner es una máquina persistente con
   acceso al repo y a la LAN; úsalo solo para tags/manual y con permisos
   mínimos.
3. **Runner efímero con Tailscale**: el job se une temporalmente a tu tailnet
   (con un auth key en secrets) y hace SSH a `economy` por la IP Tailscale.
   No mantienes una máquina encendida, pero añades una dependencia y un
   secreto más.

Para empezar, lo razonable es: **CI construye y publica en GHCR; el despliegue
lo lanzas tú** (por `docker save` o por `docker pull`). Cuando el flujo esté
rodado, decides si merece la pena automatizar el segundo paso.

---

## 7. Actualizaciones y rollback

### Actualizar (con `docker save`)

```bash
# en local
cd /mnt/SRC/dev/economy
# editar código, subir VERSION (p. ej. 1.3) y hacer commit/tag
make prod-save          # sincroniza config/VERSION + construye + guarda tar + carga en economy

# en el servidor
ssh economy
cd /opt/economy/etc
# 0. backup lógico previo con pg_dump
docker compose run --rm backend alembic upgrade head
docker compose up -d
docker compose ps
curl -fsS http://192.168.1.203:8080/health
docker image prune -f
```

### Rollback

```bash
# en local: volver al VERSION anterior (p. ej. 1.2), sincronizar config y cargar su tar
printf '1.2\n' > VERSION
make prod-config
make prod-load

# en el servidor: recrear
cd /opt/economy/etc
docker compose up -d
```

Si la migración de Alembic cambió datos de forma irreversible, restaura el dump
previo antes de volver al código anterior. Toma una snapshot de la VM en
Proxmox antes de actualizar (no sustituye a un backup, pero vuelve rápido).

### Backups y operación

- `pg_dump` periódico a `/opt/economy/backups` (permisos 700) y copia fuera del
  zvol (TrueNAS u otro destino). No copies `PGDATA` en caliente; si haces copia
  fría, para antes PostgreSQL.
- Logs del backend: `/opt/economy/logs/app.log` y
  `docker compose logs -f backend`.
- Comandos útiles (siempre desde `/opt/economy/etc`):

```bash
docker compose ps
docker compose logs -f --tail=100 backend
docker compose exec -T postgres psql -U economy -d economy -c '\dt'
docker compose run --rm backend alembic current
```

---

## 8. Checklist final de la migración

- [ ] `make prod-save` y `make prod-save-postgres` ejecutados y cargados en la VM.
- [ ] iSCSI montado en `/opt/economy/postgres` y `data/` con `999:999` y `700`.
- [ ] `postgres:18`, `economy-api:<VERSION>` y `economy-web:<VERSION>`
      (hoy `1.2`) cargadas en el servidor.
- [ ] `/opt/economy/etc/docker-compose.yml`, `VERSION` y `.env` (600) con
      secretos nuevos y `ALLOWED_ORIGINS=https://economy.home.arpa`.
- [ ] PostgreSQL sano y escribiendo en `/dev/sdb` (verificado con `df -h` dentro
      del contenedor).
- [ ] Dump local restaurado en el servidor y conteos locales == servidor.
- [ ] Stack arrancado, `http://192.168.1.203:8080/health` responde.
- [ ] AdGuard resuelve `economy.home.arpa` → `192.168.1.112`.
- [ ] Caddy tiene `tls internal` + `reverse_proxy 192.168.1.203:8080` y
      `https://economy.home.arpa/health` responde 200.
- [ ] CA raíz de Caddy instalada en los dispositivos (sin aviso del navegador).
- [ ] UFW permite 8080 solo desde `192.168.1.112` (si está activo).
- [ ] Backup diario programado y restauración probada.
- [ ] Repo en GitHub con `.github/workflows/ci.yml`; tag `v$(cat VERSION)`
      probado en Actions.
