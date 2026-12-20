# === Variables por defecto ===
# No se hace `include .env`: Make interpretaría cada línea como sintaxis de
# Makefile (comentarios raros, valores con espacios, secretos, etc.).
# Los contenedores leen .env por sí mismos (env_file / --env-file).
BACKEND_DIR := api
FRONTEND_DIR := client
VERSION := $(strip $(shell cat VERSION 2>/dev/null))
export APP_VERSION := $(VERSION)

BACKEND_IMAGE ?= flask-dev
BACKEND_PORT ?= 5001
BACKEND_NAME ?= economy-backend
BACKEND_FULL := $(BACKEND_IMAGE):$(VERSION)

FRONTEND_IMAGE ?= angular-dev
FRONTEND_PORT ?= 4200
FRONTEND_NAME ?= economy-frontend
FRONTEND_FULL := $(FRONTEND_IMAGE):$(VERSION)

# === Producción (docker save/load; ver deploy/DEPLOY_ECONOMY_HOME_ARPA.md) ===
PROD_BACKEND_IMAGE ?= economy-api
PROD_FRONTEND_IMAGE ?= economy-web
PROD_BACKEND_FULL := $(PROD_BACKEND_IMAGE):$(VERSION)
PROD_FRONTEND_FULL := $(PROD_FRONTEND_IMAGE):$(VERSION)
IMAGES_DIR ?= deploy/images
PROD_IMAGES_ARCHIVE := $(IMAGES_DIR)/economy-$(VERSION)-images.tar.gz
# Host SSH donde se cargan las imágenes (docker load). Usa LOCAL_ONLY=1 para
# generar solo el tar local sin tocar la VM.
REMOTE_HOST ?= economy

.PHONY: build-backend run-backend build-frontend run-frontend clean dev-up dev-down stop-backend stop-frontend \
	dev-compose-up dev-compose-down postgres-up postgres-down \
	version check-version env-sync sync-env prod-config prod-build prod-save save-prod prod-load prod-save-postgres prod-load-postgres

# === VERSIÓN (fuente única: fichero VERSION) ===
version:
	@echo "$(VERSION)"

check-version:
	@test -n "$(VERSION)" || { echo "❌ El fichero VERSION está vacío o no existe"; exit 1; }

# Sincroniza APP_VERSION en el .env LOCAL con el fichero VERSION.
# Solo toca esa línea; no modifica el resto de variables ni secretos.
env-sync: check-version
	@test -f .env || { echo "❌ No existe .env local; copia .env.example y configúralo"; exit 1; }
	@if grep -q '^APP_VERSION=' .env; then \
		sed -i 's/^APP_VERSION=.*/APP_VERSION=$(VERSION)/' .env; \
	else \
		sed -i '1i APP_VERSION=$(VERSION)' .env; \
	fi
	@echo "✅ .env local sincronizado: APP_VERSION=$(VERSION)"

# Alias por si se escribe al revés.
sync-env: env-sync

# === BACKEND ===
build-backend:
	@echo "🔧 Building backend image $(BACKEND_FULL)..."
	docker build -t $(BACKEND_FULL) $(BACKEND_DIR)

run-backend:
	@echo "🚀 Running backend container on port $(BACKEND_PORT)..."
	docker run  -d --name $(BACKEND_NAME) --rm -p $(BACKEND_PORT):$(BACKEND_PORT) --env-file .env $(BACKEND_FULL)

stop-backend:
	@echo "🛑 Stopping backend container..."
	docker stop $(BACKEND_NAME) 2>/dev/null || true
	docker rm $(BACKEND_NAME) 2>/dev/null || true

# === FRONTEND ===
build-frontend:
	@echo "🔧 Building frontend image $(FRONTEND_FULL)..."
	docker build -t $(FRONTEND_FULL) $(FRONTEND_DIR)

run-frontend:
	@echo "🚀 Running frontend container on port $(FRONTEND_PORT)..."
	docker run -d --name $(FRONTEND_NAME) --rm -p $(FRONTEND_PORT):$(FRONTEND_PORT) --env-file .env -v $(CURDIR)/VERSION:/VERSION:ro $(FRONTEND_FULL)

stop-frontend:
	@echo "🛑 Stopping frontend container..."
	docker stop $(FRONTEND_NAME) 2>/dev/null || true
	docker rm $(FRONTEND_NAME) 2>/dev/null || true

dev-up: run-backend run-frontend
	@echo "🧩 Backend and frontend running together"

dev-down: stop-backend stop-frontend
	@echo "🛑 Backend and frontend stopped"

dev-restart: dev-down dev-up
	@echo "🔄 Backend and frontend restarted"

dev-compose-up: env-sync
	@echo "🧩 Starting services with docker-compose..."
	docker compose up -d

dev-compose-down: env-sync
	@echo "🛑 Stopping services with docker-compose..."
	docker compose down

postgres-up: env-sync
	@echo "🚀 Starting PostgreSQL container..."
	docker compose up -d postgres

postgres-down: env-sync
	@echo "🛑 Stopping PostgreSQL container..."
	docker compose down postgres

# === PRODUCCIÓN (docker save) ===
# Sincroniza en el servidor el compose, el fichero VERSION y APP_VERSION en .env.
# No toca los secretos ni sobrescribe el .env si ya existe.
prod-config: env-sync
	@echo "📄 Sincronizando compose + VERSION=$(VERSION) + APP_VERSION en $(REMOTE_HOST)..."
	scp docker-compose.prod.yml $(REMOTE_HOST):/opt/economy/etc/docker-compose.yml
	scp VERSION $(REMOTE_HOST):/opt/economy/etc/VERSION
	@ssh $(REMOTE_HOST) 'test -f /opt/economy/etc/.env' || { echo "❌ Falta /opt/economy/etc/.env en $(REMOTE_HOST): copia .env.prod, rellena los secretos y haz chmod 600"; exit 1; }
	@ssh $(REMOTE_HOST) "if grep -q '^APP_VERSION=' /opt/economy/etc/.env; then \
		sed -i 's/^APP_VERSION=.*/APP_VERSION=$(VERSION)/' /opt/economy/etc/.env; \
	else \
		sed -i '1i APP_VERSION=$(VERSION)' /opt/economy/etc/.env; \
	fi; \
	chmod 600 /opt/economy/etc/.env; \
	grep '^APP_VERSION=' /opt/economy/etc/.env"

prod-build: check-version
	@echo "🔧 Building production images $(PROD_BACKEND_FULL) + $(PROD_FRONTEND_FULL)..."
	docker build -t $(PROD_BACKEND_FULL) $(BACKEND_DIR)
	docker build --build-arg VERSION=$(VERSION) -f $(FRONTEND_DIR)/Dockerfile.prod -t $(PROD_FRONTEND_FULL) $(FRONTEND_DIR)

prod-save: prod-build
	@echo "📦 Saving production images to $(PROD_IMAGES_ARCHIVE)..."
	mkdir -p $(IMAGES_DIR)
	docker save $(PROD_BACKEND_FULL) $(PROD_FRONTEND_FULL) | gzip > $(PROD_IMAGES_ARCHIVE)
	ls -lh $(PROD_IMAGES_ARCHIVE)
	sha256sum $(PROD_IMAGES_ARCHIVE) | tee $(PROD_IMAGES_ARCHIVE).sha256
	@if [ "$(LOCAL_ONLY)" = "1" ]; then \
		echo "⏭️  LOCAL_ONLY=1: no se sincroniza configuración ni se carga en $(REMOTE_HOST)"; \
	else \
		$(MAKE) --no-print-directory prod-config; \
		echo "🚚 Cargando imágenes en $(REMOTE_HOST) con docker load..."; \
		gunzip -c $(PROD_IMAGES_ARCHIVE) | ssh $(REMOTE_HOST) 'docker load'; \
		ssh $(REMOTE_HOST) 'docker images | grep -E "economy-(api|web)"'; \
	fi

# Alias por si se escribe al revés.
save-prod: prod-save

# Recargar en la VM un tar ya generado sin reconstruir.
prod-load:
	@test -f $(PROD_IMAGES_ARCHIVE) || { echo "❌ Falta $(PROD_IMAGES_ARCHIVE); ejecuta antes make prod-save"; exit 1; }
	@$(MAKE) --no-print-directory prod-config
	gunzip -c $(PROD_IMAGES_ARCHIVE) | ssh $(REMOTE_HOST) 'docker load'
	ssh $(REMOTE_HOST) 'docker images | grep -E "economy-(api|web)"'

prod-save-postgres:
	@echo "📦 Saving postgres:18 to $(IMAGES_DIR)/postgres-18.tar.gz..."
	mkdir -p $(IMAGES_DIR)
	docker save postgres:18 | gzip > $(IMAGES_DIR)/postgres-18.tar.gz
	ls -lh $(IMAGES_DIR)/postgres-18.tar.gz
	@if [ "$(LOCAL_ONLY)" = "1" ]; then \
		echo "⏭️  LOCAL_ONLY=1: no se carga en $(REMOTE_HOST)"; \
	else \
		echo "🚚 Cargando postgres:18 en $(REMOTE_HOST) con docker load..."; \
		gunzip -c $(IMAGES_DIR)/postgres-18.tar.gz | ssh $(REMOTE_HOST) 'docker load'; \
		ssh $(REMOTE_HOST) 'docker images | grep postgres'; \
	fi

prod-load-postgres:
	@test -f $(IMAGES_DIR)/postgres-18.tar.gz || { echo "❌ Falta $(IMAGES_DIR)/postgres-18.tar.gz; ejecuta antes make prod-save-postgres"; exit 1; }
	gunzip -c $(IMAGES_DIR)/postgres-18.tar.gz | ssh $(REMOTE_HOST) 'docker load'
	ssh $(REMOTE_HOST) 'docker images | grep postgres'

# === LIMPIEZA ===
clean:
	@echo "🧹 Removing stopped containers..."
	docker container prune -f
