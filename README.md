# SAVA SOFTWARE · Aplicación interna

Aplicación interna en español (Streamlit/Python) para tareas, Kanban, metas, reuniones, ventas, documentos y métricas del equipo. Es un **MVP**: los indicadores y resúmenes son cálculos locales deterministas, sin IA generativa ni servicios de pago.

> **Estado:** no está desplegada y **no se declara lista para producción**. Eso requiere verificar con la configuración real: Secrets, token fine-grained con permisos mínimos, OIDC, persistencia con varios usuarios, respaldo/recuperación y pruebas de extremo a extremo. Más abajo se separa lo verificado de lo pendiente.

La interfaz y el icono usan los archivos oficiales `logo_oscuro.png` y `icono.png` del sitio de SAVA ([`GIUSEPPESAN21/sava-web/assets`](https://github.com/GIUSEPPESAN21/sava-web/tree/main/assets)).

## Repositorios y ramas

| Qué | Repositorio | Rama de trabajo |
| --- | --- | --- |
| Código (público) | `GIUSEPPESAN21/SAVA_SOFTWRE_COMPANY` | `giuseppesan21-sava-internal-app` |
| Datos (**privado**) | `GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE` | `giuseppesan21-private-database-workbook` |

- El slug del repositorio público conserva un error tipográfico histórico (`SOFTWRE`). Renombrarlo es una decisión independiente que requiere autorización; no se creó ningún repositorio nuevo.
- `main` no se modifica; los cambios se proponen por pull request.
- El workbook está en el repo privado: `data/sava_company.xlsx`, en la rama indicada. La app **nunca** crea otro Excel: si no lo encuentra, lo informa y muestra la ruta/rama configuradas.

## Alcance funcional

- Inicio de sesión OIDC con correo verificado. **OIDC solo autentica**: el usuario, su rol (`Lider` / `Empleado`) y su estado activo se validan en el servidor contra `1_Usuarios`.
- Vista individual y de líder; tareas con prioridad, fechas, horas estimadas/reales y horas extra autorizadas por un líder; Kanban (Pendiente, En progreso, En revisión, Completada); metas personales.
- Reuniones locales (privadas, de equipo y con cliente), ventas/oportunidades, documentos de venta, enlaces a Google Docs/Sheets, parámetros comerciales y alerta preventiva del tope anual (solo líderes).
- Métricas y resúmenes deterministas: avance por etapa del Kanban (0/50/80/100 %), tareas vencidas, horas del mes frente al cupo (aviso al 80 %), ventas en embudo/cerradas.

### Qué ve y qué puede hacer cada rol

| | Líder | Empleado |
| --- | --- | --- |
| Tareas | Todas; asigna a cualquiera; autoriza horas extra | Solo las asignadas a él/ella o creadas por él/ella; no reasigna ni autoriza horas extra |
| Ventas | Todas, con contacto y cifras | Solo las ligadas a sus tareas, **sin** teléfono, correo, valores ni recaudo |
| Documentos | Todos | Solo los que subió |
| Reuniones | Todas | Equipo; las suyas; con cliente si tiene una tarea de esa venta. Las «Privada Interna» de otras personas **no** se le entregan |
| Finanzas, equipo, bitácora, respaldo | Sí | No |

La app filtra los datos en el servidor **antes** de renderizar (`scope_workbook`) y re-autoriza cada escritura contra la versión fresca del workbook (usuario activo, rol vigente y propiedad de la fila). `password_hash` nunca se lee ni se muestra.

## Contrato de datos (`contrato-maestro-v1`)

La app exige **exactamente** estas ocho hojas, en este orden y con estos encabezados (el workbook real los cumple: 0 diferencias verificadas automáticamente):

| Hoja | Columnas |
| --- | --- |
| `0_Parametros` | `clave`, `valor`, `descripcion` |
| `1_Usuarios` | `user_id`, `nombre_completo`, `contrato_cps`, `rol`, `area`, `correo`, `password_hash`, `horas_mes_base`, `activo` |
| `2_Clientes_Ventas` | `venta_id`, `empresa_nombre`, `contacto_nombre`, `telefono`, `correo_cliente`, `ciudad`, `segmento`, `cumple_filtro_3de4`, `etapa_embudo`, `producto`, `incluye_setup`, `incluye_care`, `valor_unico_cop`, `valor_mensual_cop`, `forma_pago`, `monto_recaudado_cop`, `orden_cierre_mes`, `autorizacion_datos_1581`, `fecha_creacion`, `fecha_cierre` |
| `3_Tareas` | `tarea_id`, `titulo`, `descripcion`, `estado`, `prioridad`, `asignado_a_id`, `creado_por_id`, `venta_id`, `fecha_asignacion`, `fecha_limite`, `fecha_completada`, `horas_estimadas`, `horas_reales`, `es_hora_extra`, `comentarios` |
| `4_Documentos_Venta` | `doc_id`, `venta_id`, `tipo_documento`, `nombre_archivo`, `ruta_repo_privado`, `tamano_kb`, `subido_por_id`, `fecha_subida`, `notas` |
| `5_Workspace_Google` | `ws_doc_id`, `tipo`, `titulo`, `google_file_id`, `url_edicion`, `venta_id`, `tarea_id`, `creado_por_id`, `fecha_creacion`, `ultima_actualizacion` |
| `6_Calendario_Eventos` | `evento_id`, `tipo_evento`, `titulo`, `venta_id`, `responsable_id`, `fecha_inicio_iso`, `fecha_fin_iso`, `modalidad`, `ubicacion_o_link`, `google_event_id`, `estado`, `notas_resultado` |
| `7_Log_Trazabilidad` | `log_id`, `timestamp_cot`, `usuario_id`, `modulo`, `entidad_id`, `accion`, `detalle_cambio`, `correo_enviado`, `destinatarios` |

Antes de operar se validan hojas, encabezados, obligatorios, IDs, unicidad, claves foráneas, vocabularios, números, fechas ISO y rutas de documentos. Cualquier desvío se rechaza con un error visible; no se corrige en silencio.

Cómo se usa el contrato sin ampliarlo:

- **Metas personales**: filas `meta_personal.<user_id>.<nn>` en `0_Parametros` (el contrato no tiene hoja de metas). Solución provisoria; ver la migración propuesta.
- **Documentos**: el contrato guarda solo metadatos; el archivo vive en el repo **privado** en `documentos/<venta_id>/<doc_id>__<nombre>` (`ruta_repo_privado`). Nunca en este repo público. Máximo 5 MB por archivo.
- **Privacidad de reuniones**: sin columna de participantes, una reunión «Privada Interna» (o de tipo desconocido, por seguridad) solo la ven su responsable y las personas líderes.
- **`vendedor_id`**: aparece como FK en el contrato histórico pero **no está** en `2_Clientes_Ventas`; no se agregó. Tampoco hay ledger de pagos ni co-cerradores: la app **no calcula comisiones ni pagos**. Propuesta en [`docs/migracion_propuesta.md`](docs/migracion_propuesta.md) (no aplicada, requiere aprobación).
- **Contraseñas**: `password_hash` queda en blanco; la app no lo usa. Si el workbook trae valores, un líder ve un aviso en *Administración*.

## Persistencia (GitHub Contents API)

- El Excel se lee y escribe en memoria (`BytesIO`), siempre con `ref`/`branch` explícitos y el `sha` vigente. Los archivos >1 MB se leen por la API de blobs.
- Cada escritura relee antes de aplicar y escribe **dato + fila de bitácora en un único commit**. Ante un 409 reintenta hasta 3 veces reaplicando el cambio sobre la versión nueva; las mutaciones son idempotentes (IDs fijados antes de escribir), por lo que un reintento tras un timeout no duplica filas. Un 409 persistente se informa; 422/401/403/429 no se reintentan a ciegas (el límite de solicitudes muestra el tiempo de espera).
- **No es una base de datos transaccional** ni garantiza escrituras multiusuario atómicas. Para equipos con muchas escrituras simultáneas habrá reintentos y posibles conflictos visibles, y aplican los límites de la API de GitHub.
- Caché de lectura **por sesión** (`st.session_state`, 30 s, ligada al correo autenticado); no se usa `st.cache_data` para datos del workbook porque sería compartida entre usuarios. Tras cada escritura propia se invalida; los cambios ajenos aparecen al expirar o con «Actualizar datos».
- `7_Log_Trazabilidad` es un registro de cambios hecho por la app (sin PII en `detalle_cambio`, hora de Colombia). **No es inmutable**: lo puede editar quien tenga permiso de escritura en el repo privado.

## Configuración (Secrets)

Si falta alguno, la app muestra una pantalla de configuración con los **nombres** de las claves pendientes (nunca valores) y no un traceback; también ante secrets parciales o mal formados.

```toml
[github]
database_token = "TOKEN_FINE_GRAINED"                       # obligatorio
database_repository = "GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE"   # opcional (es el único permitido)
database_branch = "giuseppesan21-private-database-workbook" # opcional (valor por defecto); main/master se rechazan
workbook_path = "data/sava_company.xlsx"                    # opcional (valor por defecto)

[app]
admin_email = "CORREO_DEL_ADMINISTRADOR"                    # obligatorio

[auth]                                                      # OIDC de Streamlit, obligatorio
redirect_uri = "https://TU_APP/oauth2callback"
cookie_secret = "SECRETO_ALEATORIO_LARGO"
client_id = "CLIENT_ID_OIDC"
client_secret = "CLIENT_SECRET_OIDC"
server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"

[google]                                                    # opcional: Docs/Sheets
client_id = "CLIENT_ID_OAUTH"
client_secret = "CLIENT_SECRET_OAUTH"
refresh_token = "REFRESH_TOKEN"
```

1. **Token de GitHub**: fine-grained, limitado **solo** al repo privado de datos, `Contents: Read and write` y `Metadata: Read-only`. Nunca en el código, logs, errores, issues ni el repo público. La app rechaza cualquier otro repositorio, exige que el repo sea privado y que la rama exista.
2. **Rama protegida**: `main`/`master` se rechazan salvo `allow_default_branch = true`, que solo debe activarse tras aprobar el merge de datos.
3. **OIDC**: la URI de retorno de Streamlit es `/oauth2callback`. El proveedor debe devolver `email` y `email_verified`. El primer acceso del correo `app.admin_email` solicita confirmación y se registra como `Lider`; el resto de personas las agrega un líder (sin contraseñas).
4. **Local**: `.streamlit/secrets.toml` (ignorado por Git). No subas secretos al repositorio.

## Google Docs y Sheets

Funciona **solo** con OAuth (APIs de Docs y Sheets activadas, scopes `documents` y `spreadsheets`, refresh token válido y permiso de la cuenta autorizada sobre cada archivo). Es **una identidad compartida** configurada por el administrador: no es coedición por empleado ni sincronización en tiempo real; la app lee y reemplaza de forma explícita. En Sheets se escribe como **valores** (`RAW`, no fórmulas) en `A1:Z50` y reemplaza fórmulas existentes por su valor; en Docs reemplaza el texto del documento. Timeout de 20 s, reintentos acotados ante 429/5xx y errores visibles (API desactivada, permisos, cuota). Sin credenciales válidas queda desactivado con un mensaje claro; no se simula éxito. Los archivos editables son solo los vinculados en `5_Workspace_Google` y visibles para la persona.

## Word

Soporte básico de **párrafos**: vista previa de texto de un `.docx` y exportación de texto a `.docx`. No garantiza tablas, imágenes, estilos ni fidelidad de Microsoft Word. El `.docx` original se guarda y se descarga intacto; para editarlo usa Word o Google Docs.

## Calendario

Es un calendario **local** del workbook. **No** se sincroniza con Google Calendar, **no** envía invitaciones ni recordatorios y no hay flujo de correo (`correo_enviado` siempre es `False`; `google_event_id` queda vacío). Las horas son de Colombia (COT). Implementar la sincronización exigiría scopes de Calendar, aprobación y pruebas en un sandbox privado.

## Finanzas

Solo para líderes. Los valores comerciales se leen de `0_Parametros` (clave/valor versionados); si faltan, la app lo indica y un líder puede cargar los valores base documentados (v2026.1), de forma auditada:
Stock licencia COP 4.000.000; Stock suscripción COP 950.000 + Care COP 85.000/mes; Flow desde COP 800.000 + Care COP 85.000/mes; Setup COP 400.000; reparto 60 % CEO / 40 % bolsa de equipo; comisiones (ventas 1 y 2: 10 % + 5 % bono grupal; desde la 3.ª: 13 % + 7 %; cierre del CEO solo genera bono grupal; Care no comisiona); contratistas 10 h/mes y hora extra autorizada COP 13.000; alerta preventiva al 80 % del tope de 3.500 UVT (COP 183.309.000 con UVT 2026 = 52.374). La alerta suma `monto_recaudado_cop` del año y es informativa, no asesoría tributaria. **No se calculan comisiones ni pagos** (faltan `vendedor_id` y ledger). SAVA no factura ante la DIAN: complementa el facturador del cliente.

## Respaldo, retención y recuperación

El historial de Git **no basta** como respaldo. Programa copias periódicas del workbook y de `documentos/` en almacenamiento privado y cifrado, y prueba la restauración. *Administración → Respaldo* permite a un líder descargar una copia (queda registrada en la bitácora; `password_hash` se exporta en blanco). Restaurar = commit normal del archivo en la rama de datos (nunca force-push). Define por escrito la retención conforme a la Ley 1581 de 2012; el historial Git conserva versiones anteriores, así que borrar datos personales requiere un procedimiento propio.

## Despliegue (Streamlit Community Cloud u otro)

1. Conecta el repo público y la rama aprobada; archivo principal `app.py`; Python 3.11+ con `requirements.txt`.
2. Carga los Secrets de arriba en el panel del servicio (no en el repo).
3. Configura el cliente OIDC con la URI `https://TU_APP/oauth2callback`.
4. Abre la app con la cuenta `admin_email`, registra el primer Líder y agrega al equipo.

Las cuotas, planes y disponibilidad gratuitos de GitHub, Google y Streamlit pueden cambiar: no se promete gratuidad permanente.

## Pruebas

```powershell
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

Las pruebas son offline: usan un GitHub falso (ramas, `sha`, 409, 422, 429, timeouts, blobs) y servicios de Google simulados; no llaman a ninguna API ni usan credenciales. Cubren el esquema exacto (incluida una huella de cabeceras del workbook real), permisos, Kanban, reuniones privadas, errores de secrets (ausentes, parciales y mal formados), `BytesIO`, SHA/409/idempotencia y límites de Word/Google/calendario. Prueba opcional con una copia local del workbook real: `SAVA_REAL_WORKBOOK_COPY=ruta\al\sava_company.xlsx`. Las pruebas de integración con APIs reales solo deben hacerse en un repositorio privado de **sandbox** con credenciales de prueba.

## Qué falta antes de producción

Verificar con configuración real: token fine-grained de permisos mínimos, OIDC (`email_verified`), escrituras de varios usuarios simultáneos, restauración desde respaldo y, si se desea, Google OAuth. Fuera de alcance hoy: sincronización con Google Calendar/invitaciones/recordatorios/correo, comisiones y pagos, coedición en tiempo real, fidelidad Word y migraciones de esquema.
