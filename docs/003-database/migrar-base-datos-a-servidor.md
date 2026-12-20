# Migrar la base de datos local al servidor `economy`

Manual para copiar la base de datos de desarrollo (esta máquina, contenedor
`economy-db`) al servidor de producción `economy` (192.168.1.203), donde los
datos vivirán sobre el **zvol iSCSI de TrueNAS** montado en
`/opt/economy/postgres`. La configuración (`docker-compose.yml` + `.env`) se
guarda en `/opt/economy/etc`. El envío de la imagen de Docker se hace con
`docker save` porque en el servidor aún no hay nada.

## Estado actual (verificado 2026-12-15)

|           | Local (desarrollo)                                                    | Servidor `economy` (producción)                                                                                                                                                                                           |
| --------- | --------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| SO        | este repo, `docker compose up` de toda la vida                        | Ubuntu 24.04.5 LTS                                                                                                                                                                                                        |
| Docker    | Docker en el WSL/Linux local                                          | Docker 29.10.2 + Compose v5.8.1, usuario `miguel` en grupo `docker`, **0 contenedores**                                                                                                                                   |
| Imagen BD | `postgres:18` cargada y corriendo como `economy-db` (sana)            | `postgres:18` **no existe todavía** → hay que llevarla con `docker save`                                                                                                                                                  |
| BD        | `economy`, usuario `miguel`, datos en `./database/postgres/18/docker` | —                                                                                                                                                                                                                         |
| Disco BD  | bind mount del repo                                                   | zvol iSCSI TrueNAS: `/dev/sdb` 30G xfs (`iqn.2005-10.org.freenas.ctl:economy-db`, portal 192.168.1.200:3260) montado en `/opt/economy/postgres` vía fstab (`_netdev,nofail,x-systemd.automount`), hoy vacío y `root:root` |
| Config    | `.env`                                                                | `/opt/economy/etc` existe y está vacío; `/opt/economy/backups` existe (miguel)                                                                                                                                            |

En producción la BD se llama `economy` con usuario `economy` (ver `.env.prod`),
y el `postgres` de producción **no publica el puerto 5432** a la LAN: solo lo
ven los contenedores de la red `economy-net`.

---

## Reglas de oro: la BD local NO se toca

Todo lo que hace este manual es **leer** la base local y **escribir** en el
servidor. Aun así:

1. **No borres nunca `database/postgres/`** (son los datos locales) ni ejecutes
   `docker compose down -v` con el compose de desarrollo.
2. El dump (`pg_dump`) es una operación de lectura: puedes hacerlo con el
   contenedor arrancado y en marcha.
3. **No uses `backups/restore_postgres.sh` durante la migración**: ese script
   hace `dropdb` de la base local `economy`. Si quieres comprobar el dump
   localmente, restáuralo en una BD de prueba (`economy_test`, paso 5b), que es
   la única que se borra.
4. Si algo sale mal, el daño máximo posible está en el servidor; la copia
   local y el `.dump` del paso 5 siguen intactos para reintentar.

## Mapa de la operación

```
local                                      economy (192.168.1.203)
─────                                      ────────────────────────
docker save postgres:18 ──scp──►  /opt/economy/etc/postgres-18.tar.gz → docker load
cp docker-compose.prod.yml ─scp─►  /opt/economy/etc/docker-compose.yml
cp .env.prod ─────────────scp───►  /opt/economy/etc/.env
                                   preparar /opt/economy/postgres/data (iSCSI, 999:999)
                                   docker compose up -d postgres   ◄─ verifica que escribe en el zvol
pg_dump (solo lectura) ───scp───►  /opt/economy/backups/economy_*.dump → pg_restore
verificar counts local vs servidor
```

---

## Paso 0 · Comprobaciones previas

**En local:**

```bash
cd /mnt/SRC/dev/economy
docker ps --filter name=economy-db          # debe estar Up (healthy)
```

Si no está: `docker compose up -d postgres`.

**En el servidor (importante: verificar el iSCSI ANTES de nada):**

```bash
ssh economy
mountpoint /opt/economy/postgres           # "is a mountpoint" → OK
findmnt /opt/economy/postgres              # debe listar /dev/sdb xfs, no solo el autofs
df -h /opt/economy/postgres                # ≈30G
ls -A /opt/economy/postgres                # vacío (solo algún lost+found)
```

Si el zvol **no** está montado, para aquí y arregla el iSCSI
(`sudo systemctl restart iscsid; iscsiadm -m session`; en TrueNAS comprobar
que el extent/target `economy-db` está activo) antes de seguir. Arrancar
postgres sin el montaje ya está bloqueado en el paso 2 (bind a un
subdirectorio que no existe), pero mejor no descubrirlo ahí.

## Paso 1 · Llevar la imagen `postgres:18` con `docker save`

**En local** (la imagen ya está, no hay que descargar nada):

```bash
mkdir -p /mnt/SRC/temp/economy-migracion
docker save postgres:18 | gzip > /mnt/SRC/temp/economy-migracion/postgres-18.tar.gz
ls -lh /mnt/SRC/temp/economy-migracion/     # ≈150–200 MB
```

**Cargarla en el servidor** (se deja el tar en `/opt/economy/etc` hasta cargar):

```bash
scp /mnt/SRC/temp/economy-migracion/postgres-18.tar.gz economy:/opt/economy/etc/
ssh economy 'docker load -i /opt/economy/etc/postgres-18.tar.gz'
ssh economy 'docker images | grep postgres'   # postgres  18  …
ssh economy 'rm /opt/economy/etc/postgres-18.tar.gz'   # opcional: libera ~200 MB
```

> Este patrón (`docker save | gzip` → `scp` → `docker load`) es el mismo que
> se usará luego para las imágenes de la app (apéndice B), porque el servidor
> no tiene registro privado.

## Paso 2 · Preparar el directorio de datos sobre el zvol

**En el servidor:** elige `/opt/economy/postgres/data` como carpeta de datos
(en vez de la raíz del zvol). Con `create_host_path: false` en el compose, si
el iSCSI se cae y el montaje desaparece, `data` deja de existir y Docker se
niega a arrancar: **imposible** crear una BD vacía en el disco local por
accidente.

```bash
ssh economy
sudo mkdir -p /opt/economy/postgres/data
sudo chown 999:999 /opt/economy/postgres/data    # 999 = uid del usuario postgres del contenedor
sudo chmod 700 /opt/economy/postgres/data
ls -ld /opt/economy/postgres/data                # drwx------ 2 999 999 …
```

## Paso 3 · Configurar `/opt/economy/etc` (compose + `.env`)

En el repo ya están `docker-compose.prod.yml` (sin `build:`, pensado para este
servidor) y `.env.prod`. **Antes de copiarlos**, revisa `.env.prod`:

- `POSTGRES_PASSWORD`: pon una contraseña fuerte, **distinta de la local**
  (el resto: `POSTGRES_DB=economy`, `POSTGRES_USER=economy`,
  `POSTGRES_HOST=postgres`, `INIT_DB_ON_STARTUP=false`,
  `SCHEMA_INIT_STRATEGY=migrations` → déjalos). `APP_VERSION` ya no se escribe
  a mano: sale del fichero `VERSION` al ejecutar `make prod-config`.
- `.env` y `.env.prod` están en `.gitignore`: no se suben al repo, viajan solo
  por scp.

```bash
# en local
scp .env.prod economy:/opt/economy/etc/.env
ssh economy 'chmod 600 /opt/economy/etc/.env'
make prod-config    # copia compose + VERSION y fija APP_VERSION=<VERSION> en .env
```

`docker compose` se ejecuta **desde `/opt/economy/etc`** con ese `docker-compose.yml`:
compose lee la interpolación (`${POSTGRES_USER}`, `${APP_VERSION}`) del `.env`
hermano (`APP_VERSION` la mantiene `make prod-config` desde `VERSION`). El
proyecto se llama `economy` (`name:` en el fichero), así que el contenedor de
BD se llamará `economy-postgres-1` → usa siempre `docker compose exec`, no
`docker exec economy-db` (ese nombre es del entorno local).

## Paso 4 · Arrancar postgres en el servidor y verificar el zvol

```bash
ssh economy
cd /opt/economy/etc
docker compose up -d postgres        # solo postgres; backend/frontend irán más tarde
docker compose ps                    # STATUS: healthy (tarda ~30 s la primera vez: initdb)
```

**Verificación crítica** (que los datos caen en el iSCSI, no en el disco del sistema):

```bash
docker compose exec -T postgres df -h /var/lib/postgresql/18/docker
# debe decir /dev/sdb  30G  … /var/lib/postgresql — si dice overlay o /dev/sda1, PARA
# y no restaures nada: stop docker compose stop postgres y revisa el paso 2
ls /opt/economy/postgres/data/18/docker/PG_VERSION     # existe tras initdb
docker compose exec -T postgres psql -U economy -d economy -c 'select version();'
```

## Paso 5 · Volcar la BD local (solo lectura) y transferirla

**En local:**

```bash
cd /mnt/SRC/dev/economy
docker exec economy-db pg_dump -U miguel -d economy -Fc \
  > backups/economy_migrate_$(date +%Y%m%d_%H%M).dump
ls -lh backups/economy_migrate_*.dump
```

⚠️ Sin `-t`: `docker exec -t … > fichero` corrompe binarios (el PTY traduce
`\n`→`\r\n`). El `backup_postgres.sh` de `backups/` usa `-t`; si algún `.dump`
antiguo no restaura, es por eso. El listado de comprobación sí usa `-i`:

```bash
docker exec -i economy-db pg_restore --list < backups/economy_migrate_*.dump | head -20
```

**5b · Opcional, probar el dump sin tocar `economy`:** restaurarlo en una BD
descartable (esto **no** borra nada de la base de desarrollo):

```bash
docker exec economy-db createdb -U miguel economy_test
docker exec -i economy-db pg_restore -U miguel -d economy_test --no-owner --exit-on-error \
  < backups/economy_migrate_*.dump
docker exec economy-db psql -U miguel -d economy_test \
  -Atc "select count(*) from information_schema.tables where table_schema='public'"
docker exec economy-db dropdb -U miguel economy_test   # solo se borra la de prueba
```

**Transferir el dump al servidor:**

```bash
scp backups/economy_migrate_*.dump economy:/opt/economy/backups/
```

## Paso 6 · Restaurar en el servidor

**En el servidor** (`--no-owner` porque el dump viene con dueño `miguel` y allí
el usuario es `economy`; entra por stdin, no hace falta montar el fichero):

```bash
ssh economy
cd /opt/economy/etc
docker compose exec -T postgres pg_restore -U economy -d economy \
  --no-owner --no-privileges --exit-on-error -v \
  < /opt/economy/backups/economy_migrate_*.dump
# estadísticas (pg_restore no las trae):
docker compose exec -T postgres psql -U economy -d economy -c 'ANALYZE;'
```

Si fallara a mitad (nunca afecta a lo local): limpiar **solo la BD del
servidor** y repetir el restore,

```bash
docker compose exec -T postgres dropdb -U economy economy
docker compose exec -T postgres createdb -U economy economy
# y vuelve el pg_restore de arriba
```

## Paso 7 · Verificar que local y servidor coinciden

Generar una consulta de conteos exactos y ejecutarla en los dos sitios:

```bash
# en local
Q="select 'select '''||tablename||''', count(*) from \"'||tablename||'\";' \
    from pg_tables where schemaname='public' order by tablename"
docker exec economy-db psql -U miguel -d economy -At -c "$Q" > /mnt/SRC/temp/counts.sql

docker exec -i economy-db psql -U miguel -d economy -At -F'|' -f - \
  < /mnt/SRC/temp/counts.sql > /mnt/SRC/temp/counts_local.txt

# contra el servidor (mismo fichero de consultas)
ssh economy "docker compose -f /opt/economy/etc/docker-compose.yml exec -T postgres \
  psql -U economy -d economy -At -F'|' -f -" < /mnt/SRC/temp/counts.sql \
  > /mnt/SRC/temp/counts_srv.txt

diff /mnt/SRC/temp/counts_local.txt /mnt/SRC/temp/counts_srv.txt && echo "IDÉNTICAS ✔"
```

Muestras rápidas adicionales que merecen la pena:

```bash
docker exec economy-db psql -U miguel -d economy -c "select count(*) from users;"
ssh economy "docker compose -f /opt/economy/etc/docker-compose.yml exec -T postgres psql -U economy -d economy -c 'select count(*) from users;'"
```

## Paso 8 · Limpieza

```bash
# local
rm -rf /tmp/opencode/economy-migracion /tmp/opencode/counts*.txt /tmp/opencode/counts.sql
# conserva el dump de la migración: backups/economy_migrate_*.dump
```

A partir de aquí el servidor es la fuente de verdad para los datos de
producción; el `economy-db` local sigue con sus datos como siempre.

---

## Apéndice A · Copias del servidor → local para seguir desarrollando (siguiente fase)

Una única orden, sin entrar en el servidor (el dump viaja por ssh y se guarda
en `backups/`):

```bash
cd /mnt/SRC/dev/economy
ssh economy "docker compose -f /opt/economy/etc/docker-compose.yml exec -T postgres \
  pg_dump -U economy -d economy -Fc" \
  > backups/from_prod_$(date +%F).dump
```

Para traerla al postgres local hay dos vías:

- **Segura (por defecto):** restaurar en una BD desechable `economy_prod` y
  trabajar contra ella (leer el `.env` local temporalmente o con
  `POSTGRES_DB=economy_prod`), sin tocar tu `economy` de desarrollo.
- **Sustitución real:** `backups/restore_postgres.sh backups/from_prod_*.dump`
  — recuerda que **borra la BD local** y pide confirmación; haz antes un
  `pg_dump` local de seguridad.

La idea de «copias periódicas desde el servidor» (cron + retención + enviar los
`.dump` también al TrueNAS fuera del zvol) se monta en la siguiente sesión.

## Apéndice B · Llevar las imágenes de la app (mismo patrón)

Cuando toque desplegar backend/frontend, usa los objetivos de `make` (leen la
versión del fichero `VERSION`, construyen, empaquetan y cargan en la VM):

```bash
# en local: sincroniza compose + VERSION/APP_VERSION, construye, guarda y carga
make prod-save
# si solo quieres el tar local: make prod-save LOCAL_ONLY=1

# en el servidor: arrancar/actualizar
ssh economy 'cd /opt/economy/etc && docker compose up -d'
```

El detalle del comando y del CI está en
[`deploy/DEPLOY_ECONOMY_HOME_ARPA.md`](../../deploy/DEPLOY_ECONOMY_HOME_ARPA.md).

## Notas y trampas conocidas

- **`down -v`**: no borra bind mounts, pero prohíbelo por costumbre en el
  servidor; es la vía rápida a un desastre si algún día cambias a volumen con
  nombre.
- **Automount + Docker**: el fstab usa `x-systemd.automount`; si algún arranque
  del contenedor coincidiera con el montaje, el paso 4 (`df -h` dentro del
  contenedor) lo detecta igualmente. Refuerzo opcional: drop-in de systemd para
  que docker espere el montaje:
  `sudo systemctl edit docker` →
  `[Unit]` + `RequiresMountsFor=/opt/economy/postgres` y `sudo systemctl daemon-reload`.
- **Copia fría**: si algún día necesitas copiar `data/` tal cual (no `pg_dump`),
  para primero `docker compose stop postgres` (postgres prohíbe copiar PGDATA
  caliente con consistencia). `rsync -aH` conserva el `999:999` y xfs está
  soportado de sobra por PostgreSQL (a diferencia de NFS/SMB: **nunca** PGDATA
  sobre NFS).
- **TrueNAS**: si puedes crear una snapshot programática del zvol tras cada
  migración/backup, tienes red de seguridad extra fuera de la máquina.
- **Puerto 5432**: producción no lo publica. Para depurar desde el servidor:
  `docker compose exec -T postgres psql …`. Para abrirlo a la LAN haría falta
  añadir `ports:` al compose de producción (no recomendado).
- El doc general de despliegue (`deploy/DEPLOY_PROXMOX_NPM.md`) aún menciona la
  ruta antigua `/opt/economy/database`; la real y vigente es la de este manual.
