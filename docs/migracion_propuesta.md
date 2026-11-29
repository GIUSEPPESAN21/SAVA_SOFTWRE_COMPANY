# Migración de datos propuesta (NO aplicada)

Estado: **propuesta para aprobación**. Nada de esto está implementado ni aplicado al workbook. El contrato vigente (`contrato-maestro-v1`, ver `sava_app/schema.py`) se conserva literalmente hasta que la propietaria apruebe una migración versionada.

## Por qué hace falta

La app funciona con el contrato actual, pero hay límites que ese contrato no permite resolver sin cambiar columnas u hojas:

| Necesidad | Qué falta en `contrato-maestro-v1` | Consecuencia hoy |
| --- | --- | --- |
| Quién cerró cada venta | `2_Clientes_Ventas.vendedor_id` (descrita como FK en el contrato histórico, pero ausente de las columnas) | Las personas con rol Empleado ven una venta solo por tener una tarea ligada a ella; no se puede atribuir el cierre |
| Comisiones y bono grupal | Registro de pagos/cuotas y de co-cerradores | La app **no calcula** comisiones ni pagos; solo muestra parámetros y la alerta del tope |
| Invitados a reuniones privadas | Columna de participantes en `6_Calendario_Eventos` | Una reunión «Privada Interna» solo la ven su responsable y las personas líderes |
| Metas personales | Hoja/columna de metas | Se guardan como filas `meta_personal.<user_id>.<nn>` en `0_Parametros` (solución provisoria) |

## Cambios propuestos (v2)

1. `2_Clientes_Ventas`: agregar `vendedor_id` (FK → `1_Usuarios.user_id`, opcional al inicio).
2. Hoja nueva `8_Pagos`: `pago_id`, `venta_id` (FK), `fecha_pago`, `monto_cop`, `concepto` (`setup`, `licencia`, `suscripcion`, `care`), `registrado_por_id` (FK), `notas`. Es el ledger que habilita calcular comisiones solo sobre recaudo real.
3. Hoja nueva `9_Cierres_Participantes` (solo si se acuerdan co-cerradores): `cierre_id`, `venta_id`, `user_id`, `rol_cierre`, `porcentaje_cop_base`.
4. `6_Calendario_Eventos`: agregar `participantes_ids` (lista de `user_id` separados por coma).
5. Hoja nueva `10_Metas`: `meta_id`, `user_id`, `descripcion`, `periodo`, `estado`; luego retirar las filas `meta_personal.*` de `0_Parametros`.

Los números de hoja son tentativos: las hojas nuevas irían al final para no alterar el orden de las ocho existentes.

## Procedimiento obligatorio

1. Aprobación explícita de la propietaria (quién, cuándo y qué versión).
2. Respaldo del workbook y de `documentos/` antes de cambiar nada; verificar que se puede restaurar.
3. Ejecutar primero sobre una copia en un repositorio privado de prueba, con datos ficticios.
4. Subir `SCHEMA_VERSION` (p. ej. `contrato-maestro-v2`), actualizar `SHEET_SCHEMAS`, las validaciones y las pruebas; la app debe seguir rechazando workbooks que no coincidan con **una** versión conocida.
5. Script de migración idempotente (agrega columnas/hojas vacías, no reordena ni borra) y plan de reversión (restaurar la copia respaldada).
6. Actualizar los README de ambos repositorios y comunicar el cambio antes del despliegue.
7. Registrar el commit y la fecha de la migración en la bitácora operativa (no usar `7_Log_Trazabilidad` como prueba de auditoría: es editable por quien tenga acceso de escritura al repositorio).

Con el workbook actual vacío (cero filas) la migración no tiene datos que transformar, lo que la hace barata **ahora** y costosa después de cargar datos reales.
