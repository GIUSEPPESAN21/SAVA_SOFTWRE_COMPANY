"""Mensaje del día: 20 mensajes por trimestre, uno por fecha (hora de Bogotá).

Cada grupo se repite durante tres meses y luego entra el siguiente; tras el último vuelve el primero. Para cambiar un texto
basta editar ``SETS``: cada grupo lleva exactamente 20 mensajes de hasta 75 caracteres (lo exige una prueba).
"""
from datetime import date

START = date(2026, 12, 22)  # primer día del primer grupo
MONTHS_PER_SET = 3

SETS = (
    (
        "Cada visita abre una puerta. Hoy abrimos una más.",
        "Un cliente bien atendido vale más que diez promesas.",
        "Empieza por la tarea que más te cuesta.",
        "Escucha primero. La venta llega después.",
        "Lo que se anota se cumple.",
        "Hoy es un buen día para llamar a ese cliente pendiente.",
        "Paso a paso también se llega lejos.",
        "La constancia le gana al talento que no madruga.",
        "Resuelve un problema real y te van a recordar.",
        "Pregunta con curiosidad. Ahí empieza una buena venta.",
        "Un «no» de hoy puede ser un «sí» más adelante.",
        "Haz fácil la tecnología y el cliente se queda.",
        "Termina lo que empezaste antes de abrir algo nuevo.",
        "Tu puntualidad habla antes que tú.",
        "Pequeñas mejoras todos los días hacen un gran año.",
        "Celebra lo que sí salió bien ayer.",
        "Confía en tu trabajo: ayuda a gente de tu ciudad.",
        "Hoy cuida los detalles. El cliente los nota.",
        "En equipo se llega más lejos. Pide ayuda a tiempo.",
        "Un seguimiento a tiempo salva una venta.",
    ),
    (
        "Trimestre nuevo, energía nueva. Vamos con toda.",
        "Una meta clara vale más que mil ideas sueltas.",
        "Haz hoy la llamada que dejaste para mañana.",
        "El cliente no compra software: compra tranquilidad.",
        "Lo simple bien hecho siempre gana.",
        "Cada negocio que visitas te enseña algo.",
        "Ordena tu día y el día te rinde.",
        "Cumplir lo prometido es la mejor publicidad.",
        "Si algo falló ayer, hoy ya sabes más.",
        "Sonríe al saludar. También se nota por teléfono.",
        "Menos afán y más enfoque.",
        "Muestra cómo funciona. Convence más que explicarlo.",
        "Un cliente contento trae a otro.",
        "Hazlo con cariño, que se nota.",
        "Avanzar poco también es avanzar.",
        "Pregúntale al cliente qué le quita tiempo.",
        "Tu esfuerzo de hoy es la calma de fin de mes.",
        "Aprende algo nuevo antes de terminar el día.",
        "La confianza se gana visita a visita.",
        "Cierra el día con una tarea menos.",
    ),
    (
        "Ya recorrimos medio camino. Lo mejor sigue.",
        "Hoy piensa en grande y empieza por lo pequeño.",
        "Una buena pregunta abre más que un buen discurso.",
        "Da el primer paso. El resto se acomoda.",
        "Cuida al cliente que ya tienes.",
        "Lo que haces ayuda a crecer a un negocio de aquí.",
        "Respira, prioriza y arranca.",
        "Nadie recuerda la excusa. Todos recuerdan el resultado.",
        "Vuelve a ese cliente que quedó en pensarlo.",
        "Tu actitud se contagia. Elige una buena.",
        "Sé claro con el precio y con los tiempos.",
        "Hoy intenta una forma distinta.",
        "El orden de hoy evita el corre corre de mañana.",
        "Ayudar bien es la mejor forma de vender.",
        "Un buen equipo se escucha.",
        "Haz una cosa a la vez y hazla bien.",
        "Reconoce el trabajo de alguien hoy.",
        "Si el cliente entiende, el cliente decide.",
        "La disciplina también es una forma de quererse.",
        "Hoy suma. Aunque sea un poquito, suma.",
    ),
    (
        "Último tramo del año: a cerrar con orgullo.",
        "Mira cuánto has avanzado y sigue.",
        "Hoy conviértete en la solución de alguien.",
        "Una visita más puede cambiar el mes.",
        "Hazlo sencillo, hazlo útil, hazlo bien.",
        "Las buenas relaciones duran más que una venta.",
        "Prepárate bien y los nervios bajan.",
        "La calidad es el mejor argumento.",
        "Anota la idea antes de que se escape.",
        "Un mensaje amable abre conversaciones.",
        "Cumple hoy con lo que dijiste ayer.",
        "El que persiste encuentra la forma.",
        "Dale al cliente una razón para volver.",
        "Empieza el día con lo que más impacto tiene.",
        "Equivocarse es parte de construir algo propio.",
        "Descansar también es parte del trabajo.",
        "Hoy haz equipo con quien lo necesite.",
        "Lo que se mide mejora. Revisa tus metas.",
        "Agradece a un cliente por confiar.",
        "SAVA crece contigo. Gracias por estar.",
    ),
)


def _quarters_since_start(day):
    months = (day.year - START.year) * 12 + day.month - START.month - (day.day < START.day)
    return months // MONTHS_PER_SET


def message_for(day):
    """Mensaje de ``day``: cambia cada día, se repite cada 20 y el grupo cambia cada tres meses."""
    messages = SETS[_quarters_since_start(day) % len(SETS)]
    return messages[(day - START).days % len(messages)]
