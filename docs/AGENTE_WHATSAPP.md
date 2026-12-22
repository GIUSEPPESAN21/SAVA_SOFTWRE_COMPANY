# WhatsApp para los negocios visitados

Está en **Ventas → WhatsApp**. La app escribe el mensaje y abre WhatsApp con el texto listo. Una persona lo revisa y pulsa enviar.

## Por qué no sale solo

Consultado el 22 de diciembre de 2026.

| Camino | Costo | Problema |
| --- | --- | --- |
| API oficial de Meta | Marketing en Colombia: US$0,0125 por mensaje entregado, según [un tercero](https://wsmartsender.com/whatsapp-api-pricing/colombia) | No es gratis: Meta [cobra por mensaje entregado](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing/), pide medio de pago y plantillas aprobadas |
| Librerías que automatizan WhatsApp Web | Gratis | Las [normas de WhatsApp](https://www.whatsapp.com/legal/messaging-guidelines) no permiten clientes no oficiales: pueden bloquear el número |
| Enlace `wa.me` con envío a mano (**el elegido**) | Gratis | Un toque por mensaje |

Con la tarifa de la tabla, 30 mensajes por la API costarían US$0,375 (30 × 0,0125).

## Uso

1. **Agregar negocio** o **Pegar lista**: `Negocio; teléfono; actividad; ciudad; ¿autorizó? (sí/no); nota`.
2. **Por enviar**: pulsa **Enviar por WhatsApp**. Se abre el chat con el mensaje escrito y la app lo registra como enviado; en WhatsApp solo
   falta tocar enviar. Si no lo enviaste, **No alcancé a enviarlo** lo devuelve a la lista.
3. **Respuestas**: marca qué contestó. Si le interesa, **Pasar al embudo** crea el prospecto con precio de lista.
4. **Negocios**: la lista completa y los resultados (contactados, respuestas, interesados y ventas por actividad).
5. En **Ventas → Clientes**, el número de cada cliente también abre WhatsApp con un saludo listo.

El enlace abre el WhatsApp que tenga ese equipo: usa el celular o navegador donde está el WhatsApp Business de SAVA.

## Activar la IA gratuita

1. Crea una clave en [Google AI Studio](https://aistudio.google.com/apikey), en un proyecto **sin facturación**: así no puede generar cobros.
2. En Streamlit Cloud, *Settings → Secrets*, agrega:

```toml
[gemini]
api_key = "TU_CLAVE"
# model = "gemini-3.5-flash-lite"   # opcional
```

Google puede usar lo que se envía en la capa gratuita y [pide no mandar datos personales](https://ai.google.dev/gemini-api/terms). Por eso la app
envía solo la actividad, la calificación y la nota de la visita, sin los nombres registrados, teléfonos ni correos. No escribas en la nota datos de otras personas.

## Reglas que aplica la app

- **Autorización ([Ley 1581 de 2012](https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=49981)):** sin ella no se guardan teléfono ni contacto.
- **Horario ([Ley 2300 de 2023](https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=213990)):** lunes a viernes de 7:00 a 19:00, sábado de 8:00 a 15:00; nunca domingos ni festivos.
- **Insistencia:** dos mensajes sin respuesta como máximo, con tres días entre ellos.
- **Salida:** todo mensaje dice cómo pedir que no escriban más. «No escribir más» es definitivo.
- **Contenido:** sin precios, porcentajes ni factura electrónica.

La app no puede comprobar que el mensaje haya salido: cuenta como enviado al abrir WhatsApp. Esto es información general; confírmalo con un abogado.
