# AquaPlants / AquaBrain - Documentación Técnica Final

## 1. Resumen del proyecto y propuesta de valor

AquaPlants es una plataforma web para monitorear cultivos hidropónicos/aeropónicos y administrar pedidos y asignaciones de producción. El repositorio integra:

- autenticación y control de acceso por roles;
- monitoreo de instalaciones, cultivos, dispositivos y sensores;
- ingesta de mediciones IoT;
- umbrales, alertas y historial;
- gestión de pedidos y lotes asignados a clientes;
- demostración local mediante Docker Compose y un simulador IoT.

La propuesta de valor observable es reducir la revisión manual de variables de cultivo al concentrar mediciones, rangos normales, alertas, inventario y pedidos en una interfaz web. **No se afirma disponibilidad comercial, integración con hardware físico real ni despliegue productivo de terceros** sin evidencia adicional: esos puntos están marcados como [POR VERIFICAR].

## 2. Arquitectura real

### 2.1 Componentes

- **Backend:** Python 3.12, FastAPI y Uvicorn.
- **Datos relacionales:** PostgreSQL 16 mediante SQLAlchemy async/asyncpg y migraciones Alembic.
- **Datos de series y auditoría:** MongoDB mediante PyMongo.
- **Frontend:** HTML, CSS y JavaScript ES Modules servido por FastAPI/StaticFiles.
- **IoT:** simulador Python persistente con cola SQLite.
- **Contenedores:** Docker multi-stage, Docker Compose y usuario no privilegiado.
- **Proxy/Caddy:** `Caddyfile` disponible como configuración de ingress [POR VERIFICAR si está desplegado].

El arranque se controla en `backend/app/main.py`: aplica migraciones bajo advisory lock, crea permisos/roles y el administrador inicial, ejecuta el seed demo opcional y comprueba PostgreSQL y MongoDB antes de aceptar tráfico.

### 2.2 Persistencia

PostgreSQL almacena usuarios, sesiones, recuperaciones, roles/permisos, instalaciones, cultivos, asignaciones, dispositivos, sensores, umbrales y alertas. Su esquema está definido en `backend/sql/schema.sql` y en los modelos ORM de `backend/app/models/entities.py`.

MongoDB almacena:

- `mediciones_historicas`: mediciones con dispositivo, sensor, cultivo, variable, valor, unidad, timestamp y `event_id`;
- `bitacora_auditoria`: acción, entidad, usuario, IP y detalles antes/después.

El esquema de referencia está en `backend/mongo/schema.json`. PyMongo crea índices al iniciar la aplicación.

### 2.3 API principal

- `/api/auth/*`: login, logout, perfil, recuperación y cambio de contraseña.
- `/api/inventory/*`: instalaciones, cultivos, dispositivos, sensores, usuarios y umbrales.
- `/api/orders/*`: pedidos CRUD y cambio de estado.
- `/api/allocations/*`: asignación/restablecimiento de lotes y control de existencias.
- `/api/dashboard`, `/api/dashboard/compare`: resumen y comparación de mediciones.
- `/api/history` y alias `/api/mediciones`: historial MongoDB.
- `/api/alerts`, `/api/alertas`: alertas y confirmación.
- `/api/iot/measurements` y `/api/iot/ingesta`: ingesta autenticada por API Key.
- `/health` y `/api/health`: comprobación PostgreSQL/MongoDB.

La aplicación sirve el frontend desde `/` y conserva aliases en español para algunas rutas de integración.

## 3. Autenticación y autorización

Los roles implementados son `Administrador`, `Supervisor` y `Cliente`.

| Rol | Acceso comprobable en el backend |
|---|---|
| Administrador | Usuarios, instalaciones, dispositivos, cultivos, umbrales, alertas, pedidos y asignaciones |
| Supervisor | Resumen, historial, cultivos asignados y alertas; sin administración global |
| Cliente | Sus propios pedidos y asignaciones; no puede consultar otros clientes ni módulos internos |

La autenticación usa JWT con `jti`, sesiones persistidas y revocación. Las contraseñas se almacenan con Argon2. El login bloquea temporalmente la cuenta después de cinco intentos fallidos. Las rutas usan dependencias de rol o permiso; ocultar elementos en el frontend no sustituye la autorización.

## 4. Despliegue y configuración

Docker Compose ejecuta PostgreSQL y la API. El servicio local `mongo:7` se activa solo con el perfil `local`; el `.env.example` usa `mongodb://mongo:27017/aquaplants`. Para nube, el entorno/gestor de secretos debe proporcionar `MONGO_URI` remoto y `MONGO_DATABASE`; el servicio `api` no depende del contenedor Mongo local.

Variables críticas confirmadas:

- `DATABASE_URL`, `POSTGRES_PASSWORD`;
- `MONGO_URI`, `MONGO_DATABASE`;
- `JWT_SECRET`, `JWT_EXPIRE_MINUTES`;
- `ADMIN_EMAIL`, `ADMIN_PASSWORD`;
- `ENVIRONMENT`, `ALLOWED_ORIGINS`, `FORWARDED_ALLOW_IPS`;
- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `SMTP_FROM`;
- `HEARTBEAT_TIMEOUT_SECONDS`, `MEASUREMENT_RETENTION_DAYS`;
- variables opcionales de seed demo.

El entorno de ejecución configura Uvicorn detrás de un proxy y permite HTTPS en producción mediante validaciones de origen y secretos. El Dockerfile usa una imagen Python 3.12 multi-stage y ejecuta el proceso con usuario no-root.

**Estado externo [POR VERIFICAR]:**

- URI real de MongoDB Atlas;
- credenciales reales y secretos locales/prod;
- proveedor de hosting, dominio y certificado TLS;
- configuración SMTP activa;
- políticas de backup y retención;
- despliegue efectivo de Caddy/ingress;
- proveedor e infraestructura en Render, Railway, Fly.io o VPS.

## 5. Pruebas verificables

El repositorio contiene pruebas `unittest` para:

- normalización de URL PostgreSQL y CORS;
- validación de umbrales y mediciones finitas;
- revocación de tokens;
- roles permitidos y rechazo del rol heredado `Encargado`;
- esquemas de usuarios, pedidos, cultivos y asignaciones;
- cola/outbox del simulador.

Comando documentado:

```powershell
python -m unittest discover -s tests -v
```

La máquina actual no tenía `python` disponible directamente mediante el alias de Windows al momento de esta revisión. La ejecución efectiva quedó [POR VERIFICAR] hasta usar el intérprete instalado por el usuario o una imagen Docker.

## 6. Guion de demostración en vivo

### 6.1 Preparación

1. Configura `.env` a partir de `.env.example`; reemplaza placeholders.
2. Activa el seed demo opcional en desarrollo:

```env
DEMO_SEED_ENABLED=true
DEMO_SUPERVISOR_EMAIL=supervisor-demo@example.com
DEMO_SUPERVISOR_PASSWORD=<contraseña única de al menos 12 caracteres>
DEMO_CLIENT_EMAIL=cliente-demo@example.com
DEMO_CLIENT_PASSWORD=<contraseña única de al menos 12 caracteres>
```

3. Levanta los servicios locales, incluido MongoDB:

```powershell
docker compose --profile local config --quiet
docker compose --profile local up --build
```

4. Confirma `/health` con estado `ok`, abre `/docs` y conserva las credenciales administradora del `.env`.

No publiques contraseñas reales, API Keys o URIs MongoDB durante la presentación.

### 6.2 Recorrido seguro

1. Inicia sesión como administrador y muestra **Resumen**.
2. En **Administración**, verifica que el seed creó la instalación y los usuarios demo.
3. En **Cultivos y lotes**, conserva el ID del cultivo `Lechuga romana demo`, cantidad disponible `25.000 kg`, fase `growing` y estado `good`.
4. En el entorno del seed, usa un Supervisor demo para mostrar que solo aparecen cultivos asignados.
5. Crea una asignación pequeña, por ejemplo `2.500 kg`, para el Cliente demo. Confirma que la existencia disponible disminuye.
6. Inicia sesión como Cliente y muestra el pedido/asignación propios. Confirma que no aparecen objetos de otro cliente.
7. Como Administrador/Supervisor, cambia el estado de pedido de `processing` a `shipped` y muestra el efecto; no haga cambios destructivos si ya hay datos reales.
8. Como Administrador, crea un umbral de ejemplo para `ph` en el rango `6.3` a `7.0`.
9. Crea el dispositivo y sus sensores para la demostración. Conserva la API Key solo en variables locales.
10. Ejecuta el simulador con las unidades reales:

```powershell
$env:AQUABRAIN_API_URL = "http://localhost:8000/api/iot/measurements"
$env:AQUABRAIN_API_KEY = "<clave devuelta al crear el dispositivo>"
$env:AQUABRAIN_SENSOR_IDS = "ph=<uuid>,humedad=<uuid>,temperatura=<uuid>,caudal=<uuid>,consumo_hidrico=<uuid>,nutrientes=<uuid>,fotoperiodo=<uuid>"
$env:AQUABRAIN_INTERVAL_SECONDS = "5"
python .\iot_simulator\aquabrain_simulator.py
```

11. Deja correr varios ciclos y muestra actualizaciones en Resumen/Historial.
12. Si una medición queda fuera del rango configurado, muestra la alerta y la confirma como atendida.
13. Detén el simulador con `Ctrl+C`.

### 6.3 Datos y límites de estado

El seed demo crea:

- instalación `Invernadero demostración`;
- cultivo `Lechuga romana demo`, `25.000 kg`, fase `growing`;
- pedido demo de `8.000 kg` en estado `processing`;
- asignación de `8.000 kg` en estado `preparing`;
- asignación al Supervisor.

Para demostrar que existe control de acceso, intenta `GET /api/dashboard` como Cliente y `GET /api/orders` como Supervisor; la respuesta esperada es `403`.

**Resultado esperado:** el recorrido debe mantener existencias coherentes; asignar lotes descuenta stock y cancelar/eliminar antes de despacho lo restituye. No se debe usar una asignación ya despachada para demostrar devolución.

### 6.4 Fallos preparados

- Si `/health` devuelve `503`, comprobar primero PostgreSQL y `MONGO_URI`.
- Si login falla, verificar que el seed/admin terminó y revisar mayúsculas del correo.
- Si no aparecen mediciones, verificar API Key, asociación exacta sensor/dispositivo/cultivo, variable/unidad y zona horaria.
- Si no aparecen datos demo, confirmar `DEMO_SEED_ENABLED=true` antes del primer arranque y credenciales demo válidas.
- Si Docker no arranca, ejecutar `docker compose config` y resolver placeholders del `.env`.
- Si el simulador usa HTTP fuera de localhost, la ejecución será rechazada según sus reglas locales [POR VERIFICAR contra el host donde se presenta].

## 7. Normativas, estándares y mejoras antes de presentar

### 7.1 Aplicados

- Validación de entrada con Pydantic v2 y constraints en SQL.
- Consultas parametrizadas mediante SQLAlchemy.
- RBAC por roles/permisos y filtros de propiedad.
- Hash seguro de contraseñas Argon2.
- Hash SHA-256 de API Keys; las claves completas solo se devuelven al crear el dispositivo.
- JWT con expiración, `jti`, sesiones revocables y bloqueo temporal.
- Cabeceras de seguridad, CORS limitado y rate limiting.
- Usuario no-root en contenedor y `.env` separado de Git.
- Migraciones Alembic con advisory lock.
- health checks y pool SQL con `pool_pre_ping`.
- Auditoría MongoDB antes/después para operaciones relevantes.
- Logs JSON sin credenciales/tokens en el diseño declarado.

### 7.2 Hallazgos y mejoras puntuales

1. **Recuperación por enlace corregida:** el frontend ahora toma el token de `#reset=` y lo carga en el formulario. Verificar con SMTP real antes de presentar.
2. **SMTP:** si no está configurado, el API devuelve éxito genérico pero no envía enlace. Requiere proveedor y credenciales reales [POR VERIFICAR].
3. **MongoDB:** es una dependencia crítica. En local se usa el contenedor `mongo` del perfil `local`; en nube se requiere que el `MONGO_URI` remoto sea accesible. Mostrar `/health` antes de la demo.
4. **Secretos:** no imprimir ni capturar `.env`, tokens, JWT ni API Keys. Antes de producción, sustituir todos los placeholders.
5. **Producción:** usar HTTPS, origen HTTPS concreto, `ENVIRONMENT=production` y proxy confiable; no usar `ALLOWED_ORIGINS=*`.
6. **Rate limit:** el middleware actual mantiene estado local al proceso. Para múltiples réplicas se debe compartir con Redis u otro almacén [POR VERIFICAR si se requiere despliegue escalado].
7. **Retención:** `MEASUREMENT_RETENTION_DAYS` está configurado, pero su aplicación operativa efectiva debe verificarse con el despliegue [POR VERIFICAR].
8. **CI/CD:** no se encontraron workflows de GitHub Actions ni configuración de pytest/tox en el repositorio. Se recomienda ejecutar el comando de pruebas y, si se despliega, agregar una etapa previa al despliegue.
9. **Pruebas:** existen pruebas unitarias focalizadas, pero no se encontró una suite end-to-end de navegador ni integración con bases reales. La demostración debe usar datos demo y un entorno limpio.
10. **Backups y RPO/RTO:** no constan en el repositorio [POR VERIFICAR].

## 8. Checklist previo a la exposición

- [ ] `.env` local completo y sin placeholders visibles.
- [ ] MongoDB local del perfil Compose activo o instancia remota accesible.
- [ ] Docker Compose levantado y `/health` en `ok`.
- [ ] Cuenta administradora y cuentas demo probadas.
- [ ] Cultivo, sensores, umbrales y asignación preparados.
- [ ] API Key del dispositivo guardada fuera de pantalla.
- [ ] Simulador probado con intervalos y UUID correctos.
- [ ] Ruta de recuperación probada si se demostrará.
- [ ] Prueba de 403 con Cliente/Supervisor realizada.
- [ ] Capturas de pantalla y OpenAPI disponibles sin secretos.
