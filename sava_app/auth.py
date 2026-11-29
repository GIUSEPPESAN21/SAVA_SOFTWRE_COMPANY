import pandas as pd


def resolve_user(users, email, admin_email=""):
    """Resuelve roles usando la hoja privada, sin confiar en campos enviados por el navegador."""
    email = str(email or "").strip().lower()
    rows = users[users["email"].fillna("").astype(str).str.strip().str.lower() == email]
    if len(rows) > 1:
        raise ValueError("La cuenta aparece más de una vez en la hoja de usuarios.")
    if rows.empty:
        if email and email == str(admin_email or "").strip().lower():
            return None, True
        return None, False
    row = rows.iloc[0]
    active = str(row["activo"]).strip().lower() in ("true", "1", "si", "sí", "yes")
    if not active:
        return None, False
    role = str(row["rol"]).strip().lower()
    if role not in ("lider", "empleado"):
        raise ValueError("El rol configurado no es válido.")
    return {
        "id": str(row["usuario_id"]),
        "nombre": str(row["nombre"]),
        "email": email,
        "rol": role,
    }, False


def filter_user_tasks(tasks, user):
    if user["rol"] == "lider":
        return tasks.copy()
    return tasks[tasks["asignado_a"].fillna("").astype(str) == user["id"]].copy()


def can_view_event(event, user):
    if user["rol"] == "lider" or not _is_truthy(event.get("privado", False)):
        return True
    participants = {
        value.strip().lower()
        for value in str(event.get("participantes", "")).split(",")
        if value.strip()
    }
    return event.get("creado_por") == user["id"] or user["email"] in participants


def can_edit_task(task, user):
    return (
        user["rol"] == "lider"
        or str(task.get("asignado_a", "")) == user["id"]
        or str(task.get("creado_por", "")) == user["id"]
    )


def _is_truthy(value):
    return str(value).strip().lower() in ("true", "1", "si", "sí", "yes")
