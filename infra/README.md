# Infraestructura

- `docker-compose.yml`: entorno local de base de datos (abajo).
- [`avisos-worker/`](avisos-worker/README.md): receptor de avisos con foto (Cloudflare Worker + R2 UE + Turnstile; historia #368, ADR 0076). Solo lo despliega el fundador, a mano ([`docs/runbook-avisos.md`](../docs/runbook-avisos.md)).

# Entorno local de base de datos

```bash
docker compose -f infra/docker-compose.yml up -d
uv run python -m parcel_intel.adapters.postgis.migrate up
```

**Importante al levantar un volumen nuevo (primer `up` o tras `down -v`):** la imagen `postgis/postgis` reinicia el servidor una vez internamente mientras crea las extensiones PostGIS. `pg_isready` puede devolver éxito durante ese reinicio, *antes* de que las extensiones estén listas — esperar explícitamente a que `SELECT postgis_version();` funcione, no solo a `pg_isready`, antes de aplicar migraciones:

```bash
until docker compose -f infra/docker-compose.yml exec -T db psql -U parcel_intel -d parcel_intel -c "SELECT postgis_version();" >/dev/null 2>&1; do sleep 1; done
```

Incluso tras esa espera, se ha observado al menos un corte de conexión adicional, muy breve, justo después (confirmado en la historia 0005): si `uv run python -m parcel_intel.adapters.postgis.migrate up` falla con `OperationalError: server closed the connection unexpectedly` inmediatamente después de un volumen nuevo, repetir el comando una vez basta.

Variables de entorno (valores por defecto entre paréntesis): `POSTGRES_DB` (`parcel_intel`), `POSTGRES_USER` (`parcel_intel`), `POSTGRES_PASSWORD` (`parcel_intel`), `POSTGRES_PORT` (`5432`), `POSTGRES_HOST` (`localhost`, usado por el cliente Python, no por Compose).

Parar y borrar todo (incluidos los datos):

```bash
docker compose -f infra/docker-compose.yml down -v
```
