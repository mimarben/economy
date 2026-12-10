# Nginx Proxy Manager (Proxmox / 192.168.1.102)

Configuración del Proxy Host para publicar Economy a través de NPM.

> La VM de producción (`192.168.1.203`) expone el frontend solo en
> `192.168.1.203:8080` (`docker-compose.prod.yml`, servicio `frontend`:
> `192.168.1.203:8080:80`). NPM es quien termina TLS y publica el dominio.

## Proxy Host

En NPM (`http://192.168.1.102:81`): **Hosts → Proxy Hosts → Add Proxy Host**.

### Details

| Campo                 | Valor                          |
| --------------------- | ------------------------------ |
| Domain Names          | `economy.mimarben.duckdns.org` |
| Scheme                | `http`                         |
| Forward Hostname / IP | `192.168.1.203`                |
| Forward Port          | `8080`                         |
| Cache Assets          | off (opcional)                 |
| Block Common Exploits | on                             |
| Websockets Support    | on                             |

> **Nota sobre el puerto:** el puerto es `8080` (puerto del host), no `80`.
> El contenedor `frontend` escucha en 80 internamente, pero `docker-compose.prod.yml`
> lo publica como `192.168.1.203:8080:80`. Si NPM apunta a `192.168.1.203:80`
> no conectará.

No hace falta configurar rutas separadas para `/api/`: el nginx del frontend
(`client/nginx.prod.conf`) ya reenvía `/api/` al backend dentro de la red
Docker. Un solo proxy host a `192.168.1.203:8080` es suficiente.

### SSL

- Solicitar certificado Let's Encrypt para `economy.mimarben.duckdns.org`.
- Activar **Force SSL** y **HTTP/2 Support**.
- El correo de Let's Encrypt debe ser real (requisito de Let's Encrypt).

Si el reto HTTP-01 falla porque el puerto 80 no llega desde Internet a NPM,
usar DNS-01 con DuckDNS (ver `docs/DEPLOY_PROXMOX_NPM.md`, sección 7.2).

### Comprobación

```bash
curl -I http://192.168.1.203:8080/health   # desde la red local / NPM
curl -I https://economy.mimarben.duckdns.org/
```
