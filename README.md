# AquaPlants / AquaBrain

Plataforma web de monitoreo hidropónico/aeropónico: FastAPI, PostgreSQL para datos relacionales, MongoDB para mediciones/auditoría, frontend modular y simulador IoT con cola durable.

## Estructura

```text
.
├── backend/
│   ├── app/{controllers,middlewares,models,repositories,schemas,services}/
│   ├── sql/schema.sql
│   ├── mongo/schema.json
│   └── requirements.txt
├── migrations/                 # Alembic: esquema relacional
├── frontend/
│   ├── assets/                 # CSS
│   ├── components/             # tarjetas, insignias, gráficos
│   ├── services/api.js         # fetch con Bearer JWT
│   ├── views/{admin,supervisor,encargado}/
│   ├── views/login.html
│   └── prototipo_AquaPlants.html
├── iot_simulator/aquabrain_simulator.py
├── Dockerfile                  # imagen multi-stage, usuario no-root, web + API
├── Procfile
├── docker-compose.yml          # API + PostgreSQL; MongoDB local opcional por perfil
└── .env.example
```

## Local con Docker

1. Copia `.env.example` a `.env` si aún no existe. En este workspace ya se incluye un `.env` local ignorado por Git. Reemplaza los placeholders de `POSTGRES_PASSWORD`, `DATABASE_URL`, `JWT_SECRET`, `ADMIN_EMAIL` y `ADMIN_PASSWORD`. La URI local de MongoDB es `mongodb://mongo:27017/aquaplants`; para nube, configura el `MONGO_URI` remoto en las variables de entorno o el gestor de secretos del despliegue. Codifica caracteres reservados en las credenciales incluidas en una URI.
2. Abre Docker Desktop y espera a que indique que el motor está activo.
3. Ejecuta `docker compose --profile local config --quiet` para validar la configuración sin imprimir variables sensibles y luego `docker compose --profile local up --build`.
4. Abre `http://localhost:8000` para la aplicación y `/docs` para OpenAPI. El administrador inicial se crea idempotentemente usando `ADMIN_EMAIL` y `ADMIN_PASSWORD`; `/health` comprueba PostgreSQL y el MongoDB local.
5. Configura SMTP antes de probar recuperación por correo. El API responde de forma genérica aunque la cuenta no exista.

El perfil `local` activa MongoDB 7 y su volumen persistente; no es obligatorio en nube. PostgreSQL y MongoDB quedan en la red privada de Compose. Para despliegues sin Atlas no se crea ni se requiere el contenedor local: entrega el `MONGO_URI` remoto desde el entorno/gestor de secretos (las variables del proceso prevalecen sobre `.env`). En nube/VPS usa `ENVIRONMENT=production`, HTTPS en el ingress y un `ALLOWED_ORIGINS` con el origen real del sitio. La aplicación sirve frontend y API desde el mismo origen. No publiques los puertos de PostgreSQL ni el puerto interno de la aplicación sin un proxy TLS.

## Roles y flujo CRUD de demostración

El backend aplica roles explícitos; ocultar secciones en el navegador no sustituye los controles de API:

| Rol | Acceso |
|---|---|
| `Administrador` | Gestión de usuarios, instalaciones, dispositivos, cultivos, historial, alertas, pedidos y asignaciones de lotes a clientes. |
| `Supervisor` | Resumen, estado, historial, alertas operativas y CRUD/archivo de los cultivos asignados. No administra usuarios, instalaciones, dispositivos ni ajustes globales. |
| `Cliente` | Solo sus pedidos y lotes asignados. Puede crear pedidos, editar los pendientes y cancelar antes del despacho; no consulta cultivos internos ni datos de otros clientes. |

Para preparar la demo con cuentas y datos de producción de ejemplo, habilita el seed opcional solo en el `.env` local ignorado por Git:

1. Define `DEMO_SEED_ENABLED=true`, `DEMO_SUPERVISOR_EMAIL`, `DEMO_SUPERVISOR_PASSWORD`, `DEMO_CLIENT_EMAIL` y `DEMO_CLIENT_PASSWORD`. Usa correos locales de prueba y contraseñas únicas de al menos 12 caracteres; no reutilices credenciales reales ni las guardes en Git.
2. Ejecuta `docker compose --profile local up --build`. El seed crea de forma repetible al Supervisor y al Cliente, una instalación, un cultivo/lote de lechuga, una asignación al Supervisor y un pedido/lote en preparación para el Cliente. No imprime contraseñas ni modifica la contraseña de cuentas que ya existan. El seed se rechaza en `ENVIRONMENT=production`.
3. Inicia sesión con el administrador de `ADMIN_EMAIL`/`ADMIN_PASSWORD`: en **Administración** puedes editar/activar/desactivar usuarios, configurar cultivos y asignar existencias de lotes a clientes. Crear una asignación descuenta existencias; cancelarla o eliminarla antes del despacho las devuelve.
4. Inicia sesión como Supervisor: verá las vistas operativas separadas y solo los cultivos asignados; puede crear otro cultivo dentro de una instalación con al menos un cultivo asignado, editar sus parámetros productivos y archivarlo.
5. Inicia sesión como Cliente: la vista **Mis productos / pedidos** muestra fase productiva, cantidad comprometida, calidad y fechas de disponibilidad/entrega. Puede crear solicitudes, editar las pendientes o cancelar mientras el pedido no esté despachado.
6. Para verificar límites, como Cliente `GET /api/dashboard` y como Supervisor `GET /api/orders` responden `403`. Los pedidos o lotes de otro cliente se ocultan con `404`.

Las vistas del menú son exclusivas y se adaptan al rol; la autorización real se valida en cada endpoint. `0002_client_roles_orders` convierte el rol heredado `Encargado` en `Cliente` y crea pedidos. `0003_customer_lots_profiles` añade perfiles con nombre, datos productivos de cultivos/lotes, cantidades decimales y asignaciones a clientes. Ambas migraciones se aplican al iniciar la API; las cuentas existentes conservan su hash.

## Render, Railway, Fly.io y VPS

- **Render/Railway/Fly:** despliega con el `Dockerfile` de la raíz y configura las variables listadas en `.env.example` desde el panel de secretos. Usa PostgreSQL y MongoDB administrados o privados. El servicio escucha en `PORT` y la comprobación de salud es `GET /health`.
- **VPS:** ejecuta `docker compose up -d --build` detrás de un ingress como Caddy/Nginx que termine TLS. Configura el proxy para enviar `X-Forwarded-Proto` y restringe `FORWARDED_ALLOW_IPS` a la IP/red real del proxy. No confíes ese encabezado de clientes públicos directos.
- **Migraciones:** Alembic se aplica antes de servir tráfico y también al iniciar la app, protegido con advisory lock de PostgreSQL. El seed de roles/permisos/administrador es repetible; los usuarios y lotes demo son opt-in y solo para desarrollo/pruebas.
- **Conexiones:** el pool SQL usa `pool_pre_ping`, reciclado y límites configurables. Mongo usa retry reads/writes y timeout de selección. `/health` verifica `SELECT 1` y `ping` a Mongo; devuelve `503` si falla cualquiera.

`JWT_SECRET`, `DATABASE_URL`, `MONGO_URI`, `ADMIN_EMAIL` y `ADMIN_PASSWORD` son obligatorias en Compose. Para nube fija `ENVIRONMENT=production`, secretos únicos, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `SMTP_FROM`, `ALLOWED_ORIGINS`, `HEARTBEAT_TIMEOUT_SECONDS` y `JWT_EXPIRE_MINUTES`. `FORWARDED_ALLOW_IPS` debe coincidir con la red de proxy confiable (algunos PaaS requieren `*` porque el servicio solo es alcanzable por su ingress).

## Seguridad y operación

- Contraseñas Argon2; bloqueo de cuenta durante 15 minutos al quinto intento fallido.
- JWT con expiración configurable, `jti` y sesiones revocables; logout y cambio de contraseña revocan sesiones activas.
- Recuperación por enlace en el fragmento URL (no se envía en logs/referer), token hasheado de un solo uso, expira en 30 minutos; requiere SMTP en producción.
- API Keys aleatorias por dispositivo: solo se devuelven al crearlo y se guarda únicamente su SHA-256. Desactivar un nodo es baja lógica y conserva su historial.
- Consultas SQL parametrizadas, validación Pydantic v2, filtros Mongo construidos desde tipos escalares, rate limit en middleware, CORS por origen y cabeceras CSP/HSTS.
- Logs JSON a stdout sin registrar credenciales, tokens ni claves. Rate limiting y heartbeat son locales al proceso; para múltiples réplicas, añade almacenamiento compartido (por ejemplo Redis) si necesitas límites globales.
- El simulador persiste la outbox en SQLite y verifica certificados HTTPS por defecto. Para la demo local permite HTTP solo hacia `localhost`, `127.0.0.1` o `::1`. Define `AQUABRAIN_API_URL`, `AQUABRAIN_API_KEY`, `AQUABRAIN_SENSOR_IDS` y opcionalmente `AQUABRAIN_QUEUE_FILE`/`AQUABRAIN_INTERVAL_SECONDS`.

Ejecuta las pruebas locales con `python -m unittest discover -s tests -v`.

### Guion breve de demostracion

1. Con Docker Desktop activo y Compose iniciado con `--profile local`, comprueba `http://localhost:8000/health` (debe indicar `status: ok`) y abre `/docs`. Inicia sesión con `ADMIN_EMAIL` y `ADMIN_PASSWORD`.
2. En **Administración** crea una instalación y un AquaBrain; en **Cultivos** registra el lote con sus parámetros productivos. Conserva los IDs mostrados; crea sensores para `ph`, `humedad`, `temperatura`, `caudal`, `consumo_hidrico`, `nutrientes` y `fotoperiodo`, con las unidades que usa el simulador (`pH`, `%`, `°C`, `L/min`, `L`, `mS/cm`, `h`). La clave API del dispositivo solo se muestra al crearlo: guárdala para la prueba.
3. Crea umbrales para el cultivo; por ejemplo, `ph` entre `6.3` y `7.0` puede producir alertas con las lecturas simuladas. El panel de Estado e Historial muestra las ingestas y Alertas permite revisar/atender las que salgan del rango.
4. En PowerShell configura las variables con la clave y UUID de cada sensor y arranca el simulador:

   ```powershell
   $env:AQUABRAIN_API_URL = "http://localhost:8000/api/iot/measurements"
   $env:AQUABRAIN_API_KEY = "<api_key devuelta al crear el dispositivo>"
   $env:AQUABRAIN_SENSOR_IDS = "ph=<uuid>,humedad=<uuid>,temperatura=<uuid>,caudal=<uuid>,consumo_hidrico=<uuid>,nutrientes=<uuid>,fotoperiodo=<uuid>"
   $env:AQUABRAIN_INTERVAL_SECONDS = "5"
   python .\iot_simulator\aquabrain_simulator.py
   ```

   Deja correr varios ciclos, verifica que Estado e Historial se actualicen y que las alertas aparezcan cuando una medición salga del umbral. Detenlo con `Ctrl+C`; la cola SQLite queda en `aquabrain-queue.sqlite3`.

5. La vista completa se sirve en `/`; el prototipo estático está en `/prototipo_AquaPlants.html`. Para detener los servicios usa `Ctrl+C` en la terminal de Compose.

## API

- `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`, `POST /api/auth/forgot-password`, `POST /api/auth/reset-password`
- `GET|POST /api/orders`, `GET|PUT|DELETE /api/orders/{id}`, `PATCH /api/orders/{id}/status`
- `GET|POST /api/inventory/installations`, `/crops`, `/devices`; gestión de sensores, usuarios, asignaciones y umbrales bajo RBAC
- `GET /api/history` (también `/api/mediciones`), `GET /api/alerts` (también `/api/alertas`), `POST /api/alerts/{id}/acknowledge`
- `POST /api/iot/measurements` (también `/api/iot/ingesta`, cabecera `X-API-Key`)
- `GET /api/dashboard`, `/api/dashboard/compare`, `GET /health`

## Datos

PostgreSQL contiene usuarios/roles/permisos, sesiones y recuperación, instalaciones/cultivos/asignaciones, dispositivos/sensores, umbrales con índice único parcial para reglas activas y alertas. MongoDB contiene `mediciones_historicas` (índice compuesto cultivo/variable/fecha) y `bitacora_auditoria` con autor, IP y detalles antes/después. Esquemas de referencia: [schema.sql](./backend/sql/schema.sql) y [schema.json](./backend/mongo/schema.json).

Este código base deja operativa la arquitectura y el flujo principal; antes de usarlo con cultivos de producción, valida con tus servicios cloud, activa backups/retención, configura SMTP y proxy confiable, y ejecuta una revisión de seguridad del entorno desplegado.
#   A q u a P l a n t s  
 #   A q u a P l a n t s  
 