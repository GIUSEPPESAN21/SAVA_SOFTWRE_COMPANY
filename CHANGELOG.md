# Cambios

## 2027-01-01 · Ficha confidencial guardada con otra clave

- Si se pierde la clave de cifrado y se pone una nueva, las fichas viejas no abren. Antes tampoco se podían reescribir; ahora
  Equipo y «Mis datos» avisan y dejan escribir los datos de nuevo, con una casilla de confirmación.
- Si falta la clave, Equipo tiene un botón para crear una al azar y pegarla en Secrets, sin correr scripts. No se guarda.

## 2027-01-01 · Solo Ventas y Calendario

- Se retira **Ventas y tareas**. Ya no se crean, editan ni marcan tareas o reuniones a mano: los pendientes y las reuniones nacen
  de las acciones de cada venta. Los datos guardados no cambian.
- **Ventas** vuelve a ser su propia sección, con Clientes, Tablero, WhatsApp, Dinero (dirección), Metas y Precios.
- **Calendario** queda junto a Ventas, solo de consulta, por mes, semana o día: ventas nuevas, pendientes, reuniones, seguimientos
  de WhatsApp, cierres y pagos.
- Inicio, el buscador y las alertas ya no hablan de tareas. Sin panel de tareas no se registran horas reales para pagar horas extra.

## 2027-01-01 · Portada nueva y «visita gratis»

- **Portada de acceso** a toda la ventana: grafito con el logo completo en blanco y el lema, y un bloque azul para entrar. El
  inicio de sesión con Google no cambia.
- **«Visita gratis» en lugar de «diagnóstico»** en los mensajes de WhatsApp, la IA, el embudo, el calendario y las metas. Los
  valores guardados en el libro no cambian (`schema.shown` traduce al mostrar).
- **Lema**: «SAVA Lleva La Tecnología A Tu Negocio Para Hacerlo Crecer», la redacción confirmada para todas las apps.
- Las opciones elegidas van en azul pleno, sin azul claro, y el botón «Agregar» se lee completo.
- Una prueba del cierre mensual dependía de la fecha del computador y fallaba desde enero.

## 2026-12-27 · Ventas y tareas en un solo lugar

- **Ventas y tareas** reemplaza a «Ventas y clientes» y «Tareas y agenda». Una actividad es, a la vez, la tarea, el pronóstico
  de venta y el prospecto: la tarea o reunión enlazada a un negocio muestra su etapa y su valor pronosticado; los negocios de
  WhatsApp y las ventas abiertas sin nada pendiente salen en «Por hacer» con su próximo paso. Vistas: Por hacer, Calendario,
  Embudo, Clientes, WhatsApp, Metas, Dinero (dirección) y Precios. El tablero de estados de tareas se retira: el estado se
  cambia con el lápiz o el ✓.
- **Un guardado, un commit**: programar el próximo paso de un prospecto crea su venta (mismo ID que «Pasar al embudo»,
  `VTA-<prospecto>`), el enlace y la tarea juntos. Sin cambios en el contrato de datos: los datos actuales se ven unificados
  sin reescribir el libro.
- **Calendario**: tareas con el pronóstico de su venta y seguimientos de prospectos por WhatsApp.
- **«Cambio guardado»**: todo guardado exitoso muestra el aviso; si no había nada que cambiar, lo dice.
- **Conexión más estable**: una lectura que falla por la red o por un error temporal de GitHub se repite sola (3 intentos).

## 2026-12-22 · Programa más sencillo

- **Tareas y agenda** une Tareas, Calendario y Metas. Una línea crea la actividad: con hora es reunión, sin hora es tarea. Lo
  pendiente se agrupa por fecha y se marca como hecho con un clic.
- **Listas en lugar de cuadrículas** en ventas, tareas, equipo, metas y parámetros: cada fila se edita con el lápiz, en un
  formulario corto. La cuadrícula queda solo para editar documentos de Excel. Se retira «Editar en lote».
- **Ventas** queda en Clientes, Tablero, WhatsApp, Dinero y Precios. Propuestas y pagos ya no son vistas aparte.
- **WhatsApp con un clic**: el número abre el chat con el mensaje escrito y registra el envío; se puede deshacer.
- **Eliminar a una persona** la saca de todas las hojas en un solo guardado. Las cuentas que habían quedado como «Persona
  eliminada» desaparecen al abrir el libro. La bitácora conserva solo el código.
- **Colores de la web de SAVA**, contenido centrado y un mensaje de motivación por día: 20 por trimestre, cuatro juegos.

## 2026-12-22 · WhatsApp para los negocios visitados

- **Ventas → WhatsApp**: registro de negocios visitados (uno a uno o pegando una lista), mensaje por actividad que abre con
  SAVA NFC y sigue con inventario, y botón que abre WhatsApp con el texto escrito. La persona revisa y envía.
- **IA opcional y gratuita**: con `[gemini] api_key` en Secrets, Gemini personaliza el borrador. No recibe nombre del negocio,
  contacto ni teléfono. Sin clave o sin cupo se usa la plantilla.
- **Reglas en el dominio**: sin autorización no se guarda el teléfono; horario de la Ley 2300; máximo dos mensajes sin
  respuesta; «No escribir más» es definitivo; ningún mensaje lleva precios.
- **Resultados** por actividad y paso al embudo con precio de lista y diagnóstico agendado.
- El libro pasa a `contrato-maestro-v3` (hoja nueva `13_Prospeccion`) en el primer guardado.

## 2026-12-12 · Metas con ritmo, guardado más rápido y un arreglo de datos

- **Metas con ritmo**: cada meta muestra si va *Cumplida*, *En ritmo*, *En riesgo*, *Atrasada* o *Por empezar*, cuánto
  falta, cuánto toca por día hábil y la proyección al ritmo actual. Los días hábiles son lunes a viernes sin los festivos
  de fecha fija de Colombia (1-ene, 1-may, 20-jul, 7-ago, 8-dic, 25-dic), en hora de Bogotá. La lógica vive en
  `sava_app/goals.py` (sin Streamlit) y la usan Mi día, Centro de mando → «Ventas y metas» y Administración → Metas.
- **Inicio de las metas del mes**: nuevo parámetro `metas.dia_inicio.<AAAA-MM>` (Administración → Metas del equipo →
  «Las metas de este mes arrancan el día»). La carga inicial deja diciembre de 2026 en el día 10, como dice el plan.
  Sin parámetro, el mes arranca el día 1.
- **Lectura del libro ~6 veces más rápida**: se lee con `python-calamine` (nuevo requisito) y, si no está, con openpyxl
  como antes. La escritura usa openpyxl en modo `write_only` (−32 % en un libro de 4.500 filas).
- **Menos descargas**: al vencer la caché de 30 s la app pregunta a GitHub con `If-None-Match`; si el libro no cambió
  (304) reutiliza el que ya tiene, sin descargarlo ni volver a leerlo.
- **Arreglo de pérdida de datos**: un texto que empezaba por «=» (por ejemplo una nota «=pendiente») se guardaba como
  fórmula sin valor y volvía vacío. Ahora se guarda como texto.
- Al guardar aparece «Guardando…» mientras la app escribe en GitHub.
- 324 pruebas pasan (antes 302); `ruff check .` limpio.

## 2026-12-09 · Portafolio del Plan de Empresa v5.0

- **SAVA Flow sale del portafolio**: ya no existe como producto (antes estaba «en pausa»). Se quitó de la lista de productos,
  de los conceptos de pago («Entrada Flow»), de las cotizaciones, de las propuestas en Word y del parámetro `precio.flow_desde_cop`.
  Portafolio vigente: SAVA Stock (suscripción o licencia, con SAVA Basic como plan de entrada), SAVA Setup, SAVA Care y SAVA NFC.
- **SAVA NFC**: el par sube de $60.000 a **$70.000** siguiendo a @savasoftware; la etiqueta sola sigue en $40.000.
  Parámetros versión `2026.4`. Para pasar el libro real a la lista nueva: Ajustes → Parámetros y precios →
  «Actualizar lista de precios».
- **Equipo**: desde el 9-dic-2026 los contratistas vigentes son Alejandro Arturo Celis (002) y Salomé Zapata Vásquez (005).
  La carga inicial (`seed.py`) usa sus metas de diciembre del Plan de Empresa v5.0 y la carpeta nueva de la empresa
  (`01 Empresa`, `02 Para clientes`, `03 Contratos`); ignora la copia «original del contratista» de un contrato.
  En la base privada, el contratista retirado se da de baja desde Equipo (no se toca desde el código).
- La demostración usa la lista vigente (Care $90.000 por 6 meses y el par de NFC a $70.000).
- Compatibilidad: un pago antiguo con el concepto «Entrada Flow» se sigue aceptando al leer el libro (no bloquea la app ni
  cambia una liquidación ya hecha), pero ya no se ofrece en ningún formulario.
- Sin cambios en la liquidación: honorarios, comisiones y reparto siguen leyéndose de `0_Parametros`.
- 302 pruebas pasan; `ruff check .` limpio.

## 2026-12-07 (2) · SAVA NFC completo y nómina de $130.000

- **SAVA NFC** aparece como plan propio en «Productos y precios» (con «Vender este plan»): $40.000 c/u o 2 por $60.000
  siguiendo a @savasoftware.
- En la liquidación, el NFC ya no se cuenta como mensualidad de Care: entra como venta y el **50 %** va al bono del equipo
  (parámetro `nfc.bono_equipo_pct`); el resto queda para SAVA. No paga comisión de vendedor.
- Una venta de solo NFC, Setup o Care **no sube el escalón** del mes: solo cuentan los programas (Basic, suscripción, licencia).
- **Nómina**: los honorarios por contratista se mantienen en **$130.000** al mes (decisión de Joseph, 7-dic-2026).
- La demostración usa la lista vigente (Care $90.000, licencia $4.000.000 con Setup incluido, una venta de Basic y una de NFC).

## 2026-12-07 · Caja de ventas, catálogo v4.0 y marca SAVA

**Nuevo**
- **Nueva venta en un solo paso** (botón en la barra lateral, en Inicio, en Ventas y en cada plan del catálogo): datos del
  cliente (opcional) → plan → dinero recibido. Una sola escritura crea la venta, la cierra con su orden del mes, crea la tarea
  de SAVA Setup si aplica y registra los pagos repartidos por concepto (primer mes de Care, entrada, Setup, NFC).
- **Venta sin cliente**: apaga «Registrar los datos del cliente» y queda solo la venta y el pago, sin datos personales (no
  exige la autorización de la Ley 1581 porque no guarda ninguno). Se puede completar el cliente después, con su autorización.
- **Otro valor (fuera del catálogo)**: para desarrollos a la medida u otros ingresos, con su concepto.
- **Caja y dinero** (Ventas): recibido hoy, esta semana, este mes, en el año y desde el inicio; por cobrar; gráfico de los
  últimos 12 meses; desglose del mes por concepto, por medio de pago y por producto; últimos pagos.
- **Productos y precios** (Ventas): tarjetas de los planes con «Vender este plan», combinaciones frecuentes y lista de precios.
- **Medio de pago** en cada pago (Transferencia, Nequi, Daviplata, Tarjeta, Otro). No hay «Efectivo»: el Plan Comercial dice
  que nadie recibe efectivo.
- **Actualizar lista de precios** en un clic (Ajustes → Parámetros y precios): compara lo guardado con la lista oficial,
  muestra las diferencias y las aplica con registro en la auditoría.
- Inicio muestra el dinero recibido hoy, en la semana, en el mes y lo que falta por cobrar.

**Precios (Plan de Empresa 2026 v4.0, lista desde el 1-dic-2026)**
- Entran SAVA Basic ($350.000 + Care) y SAVA NFC ($40.000 c/u; 2 por $60.000 siguiendo a @savasoftware).
- SAVA Care pasa a $90.000 al mes por 6 meses (el primero con la venta). La licencia de $4.000.000 ya incluye SAVA Setup,
  12 meses de Care y 2 etiquetas NFC: ya no se le suma Setup.
- SAVA Flow queda fuera del catálogo y del asistente (en pausa).
- Parámetros versión `2026.3`. «Cargar parámetros base» sigue sin pisar lo existente; para pasar el libro real a la lista
  nueva se usa «Actualizar lista de precios».

**Marca**
- Tema con el azul marino de SAVA (`#1E3660`, títulos del Brochure 2026) y el grafito del logo (`#18202A`) en la barra lateral.

**Código**
- Lógica nueva y probada sin Streamlit: `catalog.py` (catálogo y cotización), `sales_desk.py` (registrar venta), `ledger.py`
  (resumen de dinero). Dinero en `int` COP y fechas de Colombia.
- `pyproject.toml` con la configuración de ruff y pytest. 297 pruebas pasan; `ruff check .` limpio.

**Pendiente (no se tocó)**
- La liquidación sigue con el modelo anterior de `0_Parametros` (10 %/13 % y escalón desde la 3.ª venta, reparto 60/40,
  honorarios de $130.000). El Plan de Empresa v4.0 usa 17 %/20 %, bono 10 %/13 % desde la 6.ª venta de programas, reserva de
  nómina hasta $510.000 una sola vez y reparto 25/75. Los honorarios se quedan en $130.000 por decisión de Joseph.
