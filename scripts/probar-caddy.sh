#!/bin/sh
# Prueba el Caddyfile de producción con contenedores de usar y tirar (no toca la tienda ni sus volúmenes):
#   1. la sintaxis es válida en production y en staging;
#   2. X-Forwarded-For hacia Django y la tienda lo pone solo Caddy, con la IP real de la visitante;
#   3. con PROXY_DELANTE=cloudflare, la IP de CF-Connecting-IP se cree solo si la conexión viene de un rango de
#      Cloudflare (la red de prueba usa 172.64.10.0/24, que es de Cloudflare), y nunca desde otra IP;
#   4. las cabeceras internas (X-Internal-Api-Secret, X-Visitor-Ip) que mande un cliente se borran;
#   5. si el backend o la tienda no atienden por unos segundos (se están cambiando por uno nuevo), la visita espera
#      y recibe la respuesta en vez de un 502 (lb_try_duration).
# Uso: sh scripts/probar-caddy.sh   (desde la raíz del repo; necesita Docker)
set -eu

RAIZ=$(cd "$(dirname "$0")/.." && pwd)
CADDY_IMG=caddy:2-alpine
PY_IMG=python:3.13-slim
P=probar-caddy-$$
TMP=$(mktemp -d)

limpiar() {
	docker rm -f "$P-caddy" "$P-backend" "$P-frontend" >/dev/null 2>&1 || true
	docker network rm "$P-cf" "$P-otra" >/dev/null 2>&1 || true
	rm -rf "$TMP"
}
trap limpiar EXIT

cat >"$TMP/eco.py" <<'EOF'
import http.server, sys
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        h = self.headers
        b = f"xff={h.get('X-Forwarded-For')};secreto={h.get('X-Internal-Api-Secret')};visitante={h.get('X-Visitor-Ip')}".encode()
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def log_message(self, *a): pass
http.server.HTTPServer(("0.0.0.0", int(sys.argv[1])), H).serve_forever()
EOF

cat >"$TMP/cliente.py" <<'EOF'
import sys, urllib.request
r = urllib.request.Request("http://caddy" + sys.argv[1], headers={
    "CF-Connecting-IP": "203.0.113.7", "X-Forwarded-For": "6.6.6.6",
    "X-Internal-Api-Secret": "falso", "X-Visitor-Ip": "6.6.6.6"})
print(urllib.request.urlopen(r, timeout=20).read().decode())
EOF

fallos=0
ok() { echo "  ok: $1"; }
mal() { echo "  FALLA: $1"; fallos=$((fallos + 1)); }

echo "Sintaxis"
HASH=$(docker run --rm $CADDY_IMG caddy hash-password --plaintext prueba)
for entorno in production staging; do
	if docker run --rm -v "$RAIZ/infra/Caddyfile:/etc/caddy/Caddyfile:ro" -e SITE_ADDRESS=tienda.example.pe \
		-e SITE_WWW_ADDRESS=www.tienda.example.pe -e ADMIN_URL_PATH=panel-x/ -e SITE_ENV=$entorno \
		-e STAGING_AUTH_USER=u -e "STAGING_AUTH_HASH=$HASH" \
		-e PROXY_DELANTE=cloudflare $CADDY_IMG caddy validate --config /etc/caddy/Caddyfile >/dev/null 2>&1; then
		ok "Caddyfile válido en $entorno"
	else
		mal "Caddyfile inválido en $entorno"
	fi
done

docker network create --subnet 172.64.10.0/24 "$P-cf" >/dev/null
docker network create --subnet 10.77.0.0/24 "$P-otra" >/dev/null
docker run -d --name "$P-backend" --network "$P-cf" --network-alias backend -v "$TMP:/e:ro" $PY_IMG python /e/eco.py 8000 >/dev/null
docker run -d --name "$P-frontend" --network "$P-cf" --network-alias frontend -v "$TMP:/e:ro" $PY_IMG python /e/eco.py 3000 >/dev/null

pedir() { # red ruta
	docker run --rm --network "$1" -v "$TMP:/e:ro" $PY_IMG python /e/cliente.py "$2"
}

esperar_caddy() {
	i=0
	until pedir "$P-cf" /health/ >/dev/null 2>&1; do
		i=$((i + 1)); [ $i -lt 30 ] || { docker logs "$P-caddy"; exit 1; }; sleep 1
	done
}

for modo in ninguno cloudflare; do
	echo "PROXY_DELANTE=$modo"
	docker rm -f "$P-caddy" >/dev/null 2>&1 || true
	docker run -d --name "$P-caddy" --network "$P-cf" --network-alias caddy -e SITE_ADDRESS=:80 -e ADMIN_URL_PATH=panel-x/ \
		-e PROXY_DELANTE=$modo -v "$RAIZ/infra/Caddyfile:/etc/caddy/Caddyfile:ro" $CADDY_IMG >/dev/null
	docker network connect --alias caddy "$P-otra" "$P-caddy"
	esperar_caddy
	for ruta in /api/v1/x /tienda; do
		r=$(pedir "$P-cf" $ruta)
		case "$r" in *"secreto=None;visitante=None"*) ok "$ruta borra las cabeceras internas" ;; *) mal "$ruta dejó pasar cabeceras internas: $r" ;; esac
		if [ $modo = cloudflare ]; then
			case "$r" in "xff=203.0.113.7;"*) ok "$ruta desde Cloudflare usa CF-Connecting-IP" ;; *) mal "$ruta desde Cloudflare: $r" ;; esac
		else
			case "$r" in "xff=172.64.10."*) ok "$ruta usa la IP de la conexión" ;; *) mal "$ruta sin proxy: $r" ;; esac
		fi
		r=$(pedir "$P-otra" $ruta)
		case "$r" in "xff=10.77.0."*) ok "$ruta desde fuera de Cloudflare ignora CF-Connecting-IP" ;; *) mal "$ruta desde fuera de Cloudflare: $r" ;; esac
	done
done

echo "Cambio de contenedor sin corte"
for servicio in backend:8000:/api/v1/x frontend:3000:/tienda; do
	nombre=${servicio%%:*}; resto=${servicio#*:}; puerto=${resto%%:*}; ruta=${resto#*:}
	docker rm -f "$P-$nombre" >/dev/null
	# Nadie atiende durante ~3 s; la visita llega en ese rato y Caddy debe esperar a que vuelva.
	(sleep 3; docker run -d --name "$P-$nombre" --network "$P-cf" --network-alias "$nombre" -v "$TMP:/e:ro" $PY_IMG python /e/eco.py "$puerto" >/dev/null) &
	r=$(pedir "$P-cf" "$ruta" 2>&1 || true)
	wait
	case "$r" in "xff="*) ok "$ruta espera a que $nombre vuelva en vez de dar 502" ;; *) mal "$ruta con $nombre caído: $r" ;; esac
done

if [ $fallos -gt 0 ]; then
	echo "$fallos comprobaciones fallaron"
	exit 1
fi
echo "Todo en orden"
