from datetime import date


TASK_STATES = ("Pendiente", "En progreso", "En revisión", "Completada")
PRIORITIES = ("Baja", "Media", "Alta", "Urgente")


def summarize(tasks, users, clients, today=None):
    today = today or date.today()
    open_tasks = tasks[~tasks["estado"].fillna("").astype(str).str.lower().eq("completada")]
    due = open_tasks["fecha_limite"].fillna("").astype(str).str[:10]
    overdue = sum(bool(value) and value < today.isoformat() for value in due)
    progress = (
        sum(_number(value) for value in tasks["progreso"]) / len(tasks)
        if len(tasks) else 0
    )
    return {
        "total_tareas": len(tasks),
        "tareas_abiertas": len(open_tasks),
        "tareas_vencidas": overdue,
        "progreso_promedio": round(progress),
        "empleados_activos": sum(_truthy(value) for value in users["activo"]),
        "clientes_activos": sum(
            str(value).strip().lower() not in ("cerrado", "perdido", "inactivo")
            for value in clients["estado"]
        ),
    }


def personal_progress(tasks, users):
    result = []
    active = users[users["activo"].map(_truthy)]
    for _, user in active.iterrows():
        assigned = tasks[tasks["asignado_a"].fillna("").astype(str) == str(user["usuario_id"])]
        result.append({
            "Empleado": user["nombre"],
            "Tareas": len(assigned),
            "Abiertas": int(
                (~assigned["estado"].fillna("").astype(str).str.lower().eq("completada")).sum()
            ),
            "Progreso promedio": round(
                sum(_number(value) for value in assigned["progreso"]) / len(assigned)
            ) if len(assigned) else 0,
        })
    return result


def _number(value):
    try:
        return max(0, min(100, float(value)))
    except (TypeError, ValueError):
        return 0


def _truthy(value):
    return str(value).strip().lower() in ("true", "1", "si", "sí", "yes")
