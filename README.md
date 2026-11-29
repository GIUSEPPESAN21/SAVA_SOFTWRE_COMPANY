# SAVA SOFTWARE · Aplicación interna

Aplicación interna en español para tareas, metas, Kanban, reuniones, calendario, expedientes de clientes, documentos y métricas. Es un MVP modular de Streamlit/Python; los indicadores y resúmenes son cálculos locales deterministas, sin IA generativa, automatizaciones hospedadas ni servicios de pago.

La interfaz y el icono usan los archivos oficiales `logo_oscuro.png` y `icono.png` publicados en los assets del sitio de SAVA Software: [GIUSEPPESAN21/sava-web/assets](https://github.com/GIUSEPPESAN21/sava-web/tree/main/assets). El logo se presenta sobre una superficie blanca para mantener contraste también con temas oscuros.

## Alcance funcional

- Inicio de sesión OIDC con correo verificado y roles consultados en el workbook privado. El token de GitHub solo permite a la app acceder a los datos: **no** autentica empleados.
- Espacio individual y vista de líder, tareas asignadas, prioridades, fechas límite, progreso, metas por persona y tableros Kanban.
- Reuniones internas privadas o de equipo y reuniones con clientes. Los eventos privados solo se muestran a líderes, a quien los creó y a los participantes registrados.
- Directorio de clientes, documentos de venta y trazabilidad de cambios.
- Edición básica de texto en la app; importación/exportación de párrafos `.docx`; edición explícita de texto en Google Docs y celdas TSV en Google Sheets mediante sus APIs cuando OAuth está configurado.
- Indicadores de carga, tareas vencidas, avance promedio y actividad de clientes, además de progreso por persona para líderes. No se generan recomendaciones mediante un modelo de IA.

## Persistencia y datos privados

El código de esta aplicación pertenece al repositorio público `GIUSEPPESAN21/SAVA_SOFTWRE_COMPANY`. El único destino de datos admitido es el repositorio privado `GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE`, a través de GitHub Contents API. Los workbooks se leen y editan en memoria (`BytesIO`); esta app no guarda datos de negocio en archivos locales ni escribe en el repositorio privado desde este checkout.

La app verifica por API que el repositorio es privado antes de leer el workbook, y valida hojas, encabezados, IDs únicos, referencias y progreso antes de mostrar los datos. Mantiene el `sha` vigente al escribir y, ante un conflicto de Contents API, vuelve a leer y reaplica una vez el cambio sobre la versión nueva. Los cambios se guardan como commits en el repositorio privado. El historial Git también conserva versiones anteriores: mantén el acceso al repo restringido y establece un procedimiento propio de retención/borrado antes de cargar datos reales.

El workbook inicial aún no existe. Cuando el administrador ya esté autenticado, puede crear desde la app un Excel vacío con estas ocho hojas y encabezados:

| Hoja | Columnas |
|---|---|
| `0_Parametros` | `clave`, `valor` |
| `1_Usuarios` | `usuario_id`, `nombre`, `email`, `rol`, `activo`, `metas_json` |
| `2_Clientes_Ventas` | `cliente_id`, `nombre`, `correo`, `estado`, `objetivo`, `fecha_objetivo`, `notas` |
| `3_Tareas` | `tarea_id`, `titulo`, `descripcion`, `asignado_a`, `cliente_id`, `estado`, `prioridad`, `progreso`, `fecha_limite`, `creado_por`, `actualizado_en` |
| `4_Documentos_Venta` | `documento_id`, `cliente_id`, `nombre`, `tipo`, `contenido_texto`, `actualizado_por`, `actualizado_en` |
| `5_Workspace_Google` | `workspace_id`, `usuario_id`, `cliente_id`, `google_doc_url`, `google_sheet_url`, `actualizado_en` |
| `6_Calendario_Eventos` | `evento_id`, `titulo`, `tipo`, `cliente_id`, `inicio`, `fin`, `participantes`, `notas`, `privado`, `creado_por` |
| `7_Log_Trazabilidad` | `log_id`, `actor`, `accion`, `entidad`, `entidad_id`, `fecha`, `detalle` |

No se cargan usuarios, clientes, contratos, correos ni contraseñas de ejemplo. No se implementa liquidación de comisiones ni se añade `vendedor_id`. Si el workbook privado ya contiene un contrato de columnas distinto, no lo sobreescribas: la app lo rechazará con un error visible y habrá que alinear los encabezados antes del primer uso.

## Despliegue en Streamlit Cloud

1. Despliega `app.py` desde el repositorio de aplicación y usa Python compatible con `requirements.txt`.
2. Crea un fine-grained personal access token en GitHub con acceso **solo** al repositorio privado `GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE` y permisos de `Contents: Read and write` y `Metadata: Read-only`. No uses un PAT clásico amplio.
3. En los Secrets del despliegue configura las claves siguientes. Sustituye los marcadores en el panel de Streamlit Cloud; no los guardes en el repositorio ni en archivos locales versionados:

```toml
[github]
database_token = "TOKEN_FINE_GRAINED"
database_repository = "GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE"
workbook_path = "data/sava_company.xlsx"

[auth]
redirect_uri = "URL_HTTPS_DE_LA_APP/auth/callback"
cookie_secret = "SECRETO_LARGO_ALEATORIO"
client_id = "CLIENT_ID_OIDC"
client_secret = "CLIENT_SECRET_OIDC"
server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"

[app]
admin_email = "CORREO_REAL_DEL_ADMINISTRADOR"

[google]
client_id = "CLIENT_ID_OAUTH_DE_GOOGLE"
client_secret = "CLIENT_SECRET_OAUTH_DE_GOOGLE"
refresh_token = "REFRESH_TOKEN_CON_PERMISOS_DE_DOCS_Y_SHEETS"
```

4. Configura el cliente OIDC de Google con la URI de retorno HTTPS que muestra Streamlit Cloud. La cuenta debe devolver `email` y `email_verified`; el primer acceso del correo definido en `app.admin_email` solicita una confirmación antes de registrarla como líder.
5. Si habilitas la edición de Google, activa Google Docs API y Google Sheets API en el proyecto de Google Cloud, concede los scopes `documents` y `spreadsheets` y proporciona un OAuth refresh token autorizado para los archivos. Este MVP usa una identidad OAuth compartida configurada por el administrador, no credenciales separadas por empleado. Sin esos secretos o permisos, la integración muestra el error y no finge guardar.
6. Después de crear la estructura privada, el líder agrega a cada empleado por correo OIDC verificado; no se crean contraseñas de aplicación. Revoca el acceso desactivando su cuenta y retirando accesos directos al repo privado si los tuviera. Conserva las filas: pueden estar referenciadas por tareas y auditorías.

El repositorio privado y el token no se crean ni se modifican desde este proyecto. El owner debe crear y asegurar ambos repositorios, configurar OIDC/Secrets y decidir quién puede desplegar. No se afirma que la app esté desplegada ni que las integraciones externas estén operativas antes de esa configuración.

## Límites operativos conocidos

- GitHub Contents API se usa como almacén remoto de un único archivo Excel. La escritura concurrente se reintenta una vez, pero esto no es una base de datos transaccional; para equipos con muchas escrituras puede haber conflictos y límites de API.
- No hay coedición en tiempo real, comentarios, control de cambios ni fidelidad completa de Word. La importación Word conserva el texto de párrafos; tablas, imágenes, estilos y otros elementos pueden perderse. El editor de Google Docs reemplaza texto y el de Sheets actualiza el rango A1 seleccionado; para coeditar, usa el enlace nativo de Google.
- Cada documento de texto en el workbook admite hasta 30.000 caracteres. La hoja de cálculo y sus commits pueden crecer con los cambios.
- El calendario lista próximos eventos y fechas de tareas; no integra Google Calendar, videollamadas, recordatorios ni sincronización automática. La integración con APIs Google depende de OAuth, permisos y cuotas de la cuenta.
- Las cuotas y disponibilidad gratuita de GitHub, Streamlit Cloud y Google dependen de sus cuentas y planes; no se contrata ningún servicio de pago desde esta app, pero no se garantiza que terceros mantengan cuotas gratuitas.
- Las hojas y columnas constituyen el contrato v1 del MVP. No se implementa el proceso de comisiones ni se modifica el modelo para la discrepancia `vendedor_id`.

## Operación y pruebas

Ejecuta localmente después de configurar Secrets de prueba no productivos:

```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
python -m unittest discover -s tests -v
```

Las pruebas unitarias no llaman a GitHub ni a Google; usan workbooks en memoria y simulan una colisión de `sha`. Para probar la persistencia de extremo a extremo, usa un repositorio privado de prueba y secretos limitados a ese repo. No cargues datos reales en pruebas.
