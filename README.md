# SAVA SOFTWARE · Espacio interno de trabajo

Aplicación interna en español (Streamlit/Python), minimalista y con la marca de SAVA: **perfil maestro** para la dirección (auditoría, equipo, liquidación, cierre mensual), vista **Mi día** para cada colaborador, ventas con embudo y propuestas, tareas/Kanban, metas, calendario y documentos. Los cálculos son deterministas y no usa servicios de pago. La única IA es opcional: redacta borradores de WhatsApp con la capa gratuita de Gemini ([`docs/AGENTE_WHATSAPP.md`](docs/AGENTE_WHATSAPP.md)).

> **Estado:** no está desplegada hasta que se completen los pasos de [`docs/DESPLIEGUE.md`](docs/DESPLIEGUE.md) (token, OIDC, secrets). **No se declara "lista para producción"** hasta verificar con tu configuración real: token fine-grained, OIDC con `email_verified`, y una restauración desde respaldo. Abajo se separa lo verificado de lo pendiente.

Pruébala ya con datos ficticios: `python -m streamlit run demo_app.py` (no se conecta a nada y no guarda nada).

## Repositorios y ramas

| Qué | Repositorio | Rama |
| --- | --- | --- |
| Código (público) | `GIUSEPPESAN21/SAVA_SOFTWRE_COMPANY` (el slug conserva un typo histórico) | `giuseppesan21-sava-internal-app` |
| Datos (**privado**) | `GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE` | `giuseppesan21-private-database-workbook` |
| Pruebas (**privado**, datos ficticios) | `GIUSEPPESAN21/SAVA_SANDBOX_DATABASE` | `main` |

`main` de los repos de producción no se toca sin tu aprobación (PR). Los datos de clientes y personal **solo** viven en el repo privado, nunca en el público.

## Lo más usado (dirección)

- **Nueva venta** (Inicio o Ventas): cliente opcional → plan del catálogo → dinero recibido, en un paso. Sirve también para
  registrar una venta o un pago **sin cliente**.
- **Ventas y tareas → Por hacer**: escribe qué hay que hacer, con qué negocio, para quién y cuándo. Con hora queda como
  reunión; sin hora, como tarea. Si eliges un negocio, esa misma actividad es su **pronóstico de venta** y su prospecto, y sale
  en el calendario y en el embudo. Los prospectos de WhatsApp y las ventas abiertas sin nada pendiente salen con su próximo paso.
- **Ventas y tareas → Clientes** y **→ WhatsApp**: el número abre WhatsApp con el mensaje escrito.
- **Ventas y tareas → Dinero**: lo recibido hoy, en la semana, en el mes y en el año; lo que falta por cobrar; por concepto,
  medio de pago y producto.
- **Ventas y tareas → Precios**: planes, combinaciones y lista oficial (Plan de Empresa 2026 v5.0), sacados de `0_Parametros`.
- **Ajustes → Parámetros y precios → Actualizar lista de precios**: pone la lista oficial en un clic. Ver [`CHANGELOG.md`](CHANGELOG.md).

## Qué hace, por perfil

| | Líder (perfil maestro) | Colaborador/a |
| --- | --- | --- |
| Inicio | **Centro de mando**: ventas vs. meta, cierres, MRR de SAVA Care, escalón de comisión, embudo, alertas | **Mi día**: tareas vencidas/de hoy, metas, mi pago estimado, insignias y racha |
| Ventas y tareas | Todas; asigna; autoriza horas extra; cambia el pronóstico; cierra; registra **pagos**; asigna vendedor | Lo suyo: tareas, prospectos y ventas **a su nombre** hasta la etapa 4 (el pronóstico sale de la lista de precios) |
| Liquidación | Honorarios, comisiones, bono, reserva y CEO 60/40; cierre mensual | **Mi liquidación** (solo la suya) |
| Equipo | Alta, edición, **baja**, **eliminación de todo el programa**, datos confidenciales cifrados | Completa/edita **sus** datos confidenciales |
| Auditoría | Bitácora filtrable/descargable, actividad por persona, **verificación de la cadena de hashes** | — |
| Reuniones | Todas | Equipo, las suyas, las de sus ventas y las privadas a las que fue invitada/o |

La app filtra los datos **en el servidor antes de renderizar** y re-autoriza cada escritura contra la versión fresca del workbook (usuario activo, rol vigente, propiedad de la fila). OIDC solo autentica.

Extras: buscador global, propuesta comercial en Word con tus precios y condiciones (sin factura DIAN, Care obligatorio, licencia sin código fuente), `.ics` de reuniones, avisos de tope anual y de mes por cerrar.

**Interfaz (tema claro con los colores de la web de SAVA):** barra lateral blanca, contenido centrado, tarjetas y listas con pastillas de estado, avatares y moneda COP (todo texto de la hoja se escapa). Cada fila se edita con el lápiz, en un formulario corto (`tables.data_list`). Arriba a la derecha sale un mensaje de motivación por día (`motivation.py`: 20 mensajes por trimestre, cuatro juegos). El **Calendario**, dentro de Ventas y tareas, tiene vistas Mes, Semana y Agenda con reuniones, tareas (con el pronóstico de su venta), seguimientos de prospectos y cierres de venta, filtros por tipo, franja de días y agenda del día seleccionado; respeta la privacidad de las reuniones. El módulo `agenda.py` es lógica pura y se prueba sin Streamlit.

## Flujo de punta a punta (embudo → comisión → cierre)

Prospecto → Visita gratis → Demo y propuesta → Cierre → Instalación (SAVA Setup) → Mensualidad (SAVA Care). Cada paso es un botón del **Tablero comercial** (*Pasar a Visita gratis*, *Generar propuesta*, *Cerrar venta*, *Programar Setup*, *Activar SAVA Care*, *Perdida*) que abre un modal con los datos ya puestos desde el historial del cliente y confirma en **un solo commit** (`pipeline.advance_sale`): cambia la etapa, crea las reuniones y tareas que siguen (visita gratis de 30 min, demo de 48 h, instalación con las horas de Setup como hora extra autorizada, seguimiento de Care a los 7 días) y numera el cierre del mes. Los IDs son deterministas, así que repetir un clic no duplica nada. Las comisiones, el bono de equipo, la reserva y el reparto 60/40 **no se guardan aparte**: `payroll.liquidate` los recalcula siempre desde las ventas y los pagos registrados, así que cualquier cambio se refleja en el equipo, en los indicadores del CEO y en el cierre mensual sin pasos manuales.

Automatizaciones: el asistente de **Nuevo prospecto** (3 pasos) cotiza en vivo con la lista oficial de `0_Parametros` (precio, Care obligatorio con SAVA Basic y la suscripción, cuotas, horas de Setup) y un empleado no puede rebajar el precio; el pago sugiere la siguiente cuota; una venta nunca se guarda en $0 si falta la lista de precios. Los cambios de ventas, tareas, parámetros y equipo se guardan con autorización por fila contra el libro fresco. El **cierre mensual asistido** revisa antes de cerrar (parámetros faltantes, ventas sin vendedor, saldos por cobrar, tareas abiertas), muestra un resumen ejecutivo y bloquea el cierre si hay errores. Con Google conectado, la propuesta se crea como Google Doc vinculada al cliente (y, si se configura `sales_spreadsheet_id` en `[google]`, se agrega una fila a la hoja de ventas).

## Arquitectura (para quien mantenga el código)

| Capa | Módulos | Regla |
| --- | --- | --- |
| Dominio (sin Streamlit) | `rules`, `payroll`, `pipeline`, `actions`, `monthly`, `insights`, `outreach` | Toda la lógica de negocio y las validaciones; se prueba directamente |
| Datos y seguridad | `schema`, `data`, `auth`, `crypto`, `github_store` | Contrato v3, escrituras idempotentes, re-autorización, cifrado, sincronización |
| Presentación | `views*`, `dialogs`, `tables`, `theme`, `ui` | Capa delgada: sin lógica de negocio duplicada |
| Integraciones | `google_workspace`, `integrations`, `outreach_ai` | Local primero, Google después; un fallo de Google nunca pierde lo guardado |

## Reglas de negocio (de tu Plan Comercial y los contratos CPS)

Los valores salen de `0_Parametros` (versión `2026.2`), no de la lógica. `sava_app/payroll.py` implementa la cláusula séptima: comisión de quien cierra **10 %** (ventas 1 y 2 del mes) y **13 %** (desde la 3.ª); bono de equipo **5 % / 7 %** repartido en partes iguales; base = licencia, entrada de plan, desarrollo a la medida y SAVA Setup (**sin** mensualidades de SAVA Care ni impuestos); se paga en el mes en que entra el pago y en proporción a lo recibido; dos cerradores dividen en partes iguales; si cierra el CEO solo hay bono; sin vendedor registrado no hay comisión. Reparto 60 % CEO / 40 % bolsa y reserva. Horas extra autorizadas a $13.000. Alerta preventiva al 80 % del tope de 3.500 UVT ($183.309.000 con UVT 2026 = $52.374).

**Verificación:** las pruebas reproducen al peso los escenarios de diciembre del Plan Comercial (Meta: comisiones $833.500, bono $441.500, reserva $685.000, queda al CEO $4.795.000; Positivo y Conservador). El total del bono se reparte **exacto** (los pesos sobrantes se asignan de forma determinista), por lo que cada persona puede diferir en $1 de la tabla del plan, que muestra valores redondeados. Es una ayuda de cálculo, **no asesoría tributaria ni laboral**: confirma con tu contador.

## Datos: contrato `contrato-maestro-v3`

14 hojas. Las 8 originales (`0_Parametros` … `7_Log_Trazabilidad`) conservan sus columnas y su orden **literalmente**; v2 solo **agrega columnas al final** y hojas nuevas al final. v3 solo agrega la hoja `13_Prospeccion`. Un workbook v1 o v2 se reconoce y **se migra solo en el primer guardado** (idempotente, queda en la bitácora con actor `SISTEMA`; v1 sigue en el historial de Git).

| Novedad v2 | Detalle |
| --- | --- |
| `1_Usuarios` + | `honorarios_mes_cop`, `fecha_inicio`, `fecha_baja` |
| `2_Clientes_Ventas` + | `vendedor_id`, `covendedor_id` |
| `6_Calendario_Eventos` + | `participantes_ids` (invitados a reuniones privadas) |
| `7_Log_Trazabilidad` + | `integridad_hash` (cadena de hashes) |
| `8_Pagos` | libro de pagos recibidos (base de las comisiones) |
| `9_Metas` | metas por persona y mes (contactos, diagnósticos, propuestas, cierres…) |
| `10_Personal_Confidencial` | un JSON **cifrado** por persona |
| `11_Cierres_Mensuales` | resumen compacto por mes + ancla de la cadena de hashes |
| `12_Liquidaciones` | liquidación por persona y mes (Calculada/Pagada) |
| `13_Prospeccion` (v3) | negocios visitados, autorización de datos, mensaje y respuesta por WhatsApp |

Antes de operar se validan hojas, encabezados, obligatorios, IDs, unicidad, claves foráneas, vocabularios, números, fechas y rutas. El ID `SISTEMA` está reservado. Detalle en [`docs/migracion_propuesta.md`](docs/migracion_propuesta.md).

## Seguridad y privacidad (qué se garantiza y qué no)

- **Cifrado de datos del personal** (cédula, dirección, celular, medio de pago, ARL…): Fernet (AES + HMAC) con la clave `security.data_key` en Secrets. Quien vea el Excel o el repo **sin la clave** ve solo texto cifrado. Cada consulta de un líder a datos de otra persona queda en la bitácora. **Si pierdes la clave, esos datos no se recuperan**: guarda copia fuera de la nube. Admite rotación (`previous_data_keys`). Límite: el servidor descifra en memoria para mostrar datos a quien está autorizado; esto protege ante fugas del repositorio, no ante un servidor comprometido.
- **Bitácora con cadena de hashes**: editar o borrar filas **se detecta** («Auditoría → Verificar cadena»). **No es inmutable**: quien tenga permiso de escritura en el repo privado podría recalcular toda la cadena; Git conserva además el historial.
- **Baja** (sin acceso, con traspaso de tareas) y **eliminación** (borra cuenta, metas, datos confidenciales y liquidaciones pagadas; su trabajo abierto pasa a quien elijas y lo terminado queda a nombre de la dirección, para que los totales no cambien). Con una liquidación sin pagar no deja eliminar. La bitácora conserva solo el código de la persona. El historial de Git del repo privado conserva versiones anteriores: borrarlas del todo exige reescribir historia (procedimiento aparte, con respaldo). Define por escrito la retención conforme a la Ley 1581 de 2012.
- `password_hash` nunca se lee ni se muestra. Secrets ausentes/parciales/malformados → pantalla de configuración con nombres de claves, nunca valores ni traceback. `main`/`master` de datos se rechazan salvo `allow_default_branch = true`.

## Cierre mensual

*Finanzas → Cierre mensual* (o `python -m sava_app.cli close --period AAAA-MM`, o la Action programada): archiva el detalle del mes en `archivo/AAAA-MM.xlsx` (tareas completadas, reuniones terminadas, bitácora, pagos, metas y ventas «Perdido» antiguas) y deja en el libro activo lo esencial: parámetros, usuarios, datos cifrados, **clientes y ventas vivas**, tareas abiertas, reuniones futuras, liquidaciones y un resumen compacto por mes. Primero sube el archivo, lo **relee y verifica**, y solo borra si los datos no cambiaron entretanto (si cambiaron, aborta sin borrar); registro y purga van en **un** commit. Los archivos de `documentos/` no se tocan. Automático el día 1 con GitHub Actions ([`docs/workflows/cierre-mensual.yml`](docs/workflows/cierre-mensual.yml)) solo si `cierre.automatico = true` (por defecto `false`).

## Persistencia (GitHub Contents API)

Excel en memoria (`BytesIO`), siempre con rama y `sha` vigente; relee y reaplica de forma **idempotente** ante un 409 (hasta 5 intentos con retroceso aleatorio); 422/401/403/429 no se reintentan a ciegas; archivos > 1 MB por la API de blobs; el token nunca aparece en errores. **No es una base transaccional.** Verificado contra la API real en el sandbox: 6 escritores *simultáneos* → 6/6 guardados, 0 pérdidas, cadena íntegra (el último usó los 5 intentos: ese es el límite de simultaneidad; el uso normal de un equipo pequeño está muy por debajo). Caché de lectura **por sesión** (30 s) ligada al correo; nunca compartida entre usuarios.

## Google Workspace

Solo con OAuth real (APIs de Docs, Sheets y Calendar activadas; `scripts/google_oauth_token.py` genera el refresh token con los scopes `documents`, `spreadsheets` y `calendar.events`). Es **una identidad compartida**, no coedición por empleado.
- **Calendar:** crea el evento con invitados, recordatorios y enlace de Meet; **Google envía las invitaciones** (la app no envía correos; no hay Gmail). Si Google falla, la reunión local ya está guardada y se avisa.
- **Docs/Sheets:** lee y reemplaza de forma explícita (Sheets como valores `RAW`, sin fórmulas, en `A1:Z50`); también puede crear Docs.
- Timeout 20 s, reintentos acotados ante 429/5xx y errores visibles. Probado con servicios simulados; **contra Google real depende de tus credenciales** (no probado).

## Pruebas

```powershell
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```
Más de 230 pruebas offline (GitHub falso con ramas/`sha`/409/422/429/timeouts/blobs, Google simulado, `AppTest` pulsando formularios y el cuerpo de cada modal, lógica de dominio) que pasan con **pandas 2.3 + Streamlit 1.67** (requisitos fijados) y con **pandas 3.1**. `AppTest` no abre `st.dialog` ni ve `st.data_editor`/`st.pills`: los modales se prueban ejecutando su función original dentro de la página, y la edición en línea con la función pura `tables.diff_rows` más `actions.apply_inline_changes`; el arrastre/edición de celdas en el navegador solo se revisó visualmente. Prueba opcional con copia local del workbook real: `SAVA_REAL_WORKBOOK_COPY=ruta\al\sava_company.xlsx`. Además se ejecutó una batería de integración **real** en el repo sandbox (migración v1→v2, concurrencia, archivos de 1,5 MB, cierre mensual y la Action en los servidores de GitHub).

## Qué falta / límites

- Tras actualizar: el parámetro `setup.horas_estimadas` (12 h) es nuevo; en el libro real aparece como «falta» hasta pulsar *Ajustes → Cargar parámetros base* (no pisa lo existente).
- Verificar con tu configuración real: token de permisos mínimos, OIDC, Google OAuth y una restauración desde respaldo.
- Word: solo texto de párrafos (el `.docx` original se conserva intacto). Sin Gmail ni envío de correos. Sin integración con facturadores (Alegra/Siigo).
- El slug `SAVA_SOFTWRE_COMPANY` conserva su typo (renombrarlo es una decisión aparte).
- Cuotas y planes gratuitos de GitHub, Google y Streamlit pueden cambiar: no se promete gratuidad permanente.
