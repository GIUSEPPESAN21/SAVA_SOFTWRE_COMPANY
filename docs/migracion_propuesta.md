# Migración de datos v1 → v2 (APROBADA por la propietaria el 2026-11-28)

Estado: **implementada en el código** (`sava_app/schema.py`). El workbook real, vacío y en v1, **se migra solo en el primer guardado**, de forma idempotente y dejando constancia en la bitácora. v1 queda en el historial de Git (reversión = restaurar ese commit).

## Qué cambió y por qué

| Necesidad (según el Plan Comercial y los contratos) | Cambio en v2 |
| --- | --- |
| Quién cerró cada venta (comisión 10 %/13 %, «registrado a nombre del vendedor antes del cierre») | `2_Clientes_Ventas`: `vendedor_id`, `covendedor_id` (cierre compartido = partes iguales) |
| Comisiones «en proporción a lo recibido» y base sin mensualidades | `8_Pagos` (libro de pagos con concepto) |
| Honorarios, contrato vigente y bajas | `1_Usuarios`: `honorarios_mes_cop`, `fecha_inicio`, `fecha_baja` |
| Metas por persona (contactos, diagnósticos, propuestas, cierres) | `9_Metas` (reemplaza la solución provisoria de filas `meta_personal.*`, que sigue disponible para objetivos en texto libre) |
| Datos del contrato de cada contratista (C.C., dirección, celular, medio de pago…) | `10_Personal_Confidencial`: JSON **cifrado** por persona |
| Invitados a reuniones privadas | `6_Calendario_Eventos`: `participantes_ids` |
| Evidencia de alteración de la bitácora | `7_Log_Trazabilidad`: `integridad_hash` |
| Renovar el libro cada mes conservando lo esencial | `11_Cierres_Mensuales` (resumen + ancla de hashes) y `12_Liquidaciones` |

Las columnas y el orden de las 8 hojas originales **no se tocan**: v2 solo agrega columnas al final y hojas nuevas al final.

## Compatibilidad y reversión

- Un workbook v1 se detecta por sus encabezados exactos, se lee en memoria como v2 y el primer guardado persiste v2 más la fila de bitácora `migrar esquema` (actor `SISTEMA`). Un layout desconocido **no** se migra: se rechaza con error visible.
- Reversión: restaurar el commit anterior del archivo en la rama de datos (nunca con force-push).
- Verificado: pruebas unitarias, copia del workbook real y migración real en el repositorio sandbox.

## Pendiente de tu decisión (no aplicado)

- Registro de **co-cerradores con porcentajes distintos** (hoy: partes iguales, como dice el contrato).
- Cobro de SAVA Care como suscripciones con calendario de cuotas automático (hoy: cada pago se registra a mano).

## v2 → v3: prospección por WhatsApp

- Agrega **una hoja al final**, `13_Prospeccion`. Ninguna hoja ni columna anterior cambia.
- El primer guardado la crea y deja la fila `migrar esquema` en la bitácora.
- **Reversión:** el código anterior rechaza un libro v3. Si se revierte después del primer guardado, hay que restaurar también el commit anterior del Excel en la rama de datos.
