# Protocolo de seguridad de SAVA Software

Vigente desde el 18 de diciembre de 2026. Aplica a **todo** cambio en este repositorio y a toda app nueva de SAVA.
Un cambio que no pase esta lista no se une a `main`.

## Reportar un problema de seguridad

Si encuentras una falla, no abras un issue público. Escríbenos por WhatsApp a SAVA Software
(https://wa.me/573222074527) con el detalle. Respondemos en el horario de soporte.

## Lista obligatoria antes de unir a `main`

### 1. Secretos
- [ ] Ningún token, clave, PIN, contraseña ni llave aparece en el código, en las pruebas, en los commits ni en los mensajes de error. Solo viven en `st.secrets` (Streamlit Cloud) y en `.streamlit/secrets.toml` local, que está en `.gitignore`.
- [ ] Los ejemplos usan valores falsos evidentes (`"..."`, `"cambia-esto"`).
- [ ] Los tokens de GitHub son *fine-grained*, limitados al único repositorio de datos de la app, con permiso solo de *Contents* (lectura y escritura) y con fecha de vencimiento.
- [ ] Si un secreto se expone, aunque sea un minuto: se revoca y se crea uno nuevo **ese mismo día**; borrar el commit no basta.

### 2. Acceso y sesiones
- [ ] Cada página revisa el rol en la lógica (`core/`), no solo ocultando botones o menús.
- [ ] Claves guardadas solo como hash lento (PBKDF2, bcrypt). Nunca texto plano en la base.
- [ ] Comparaciones de claves y PIN en tiempo constante (`hmac.compare_digest`).
- [ ] Límite de intentos fallidos guardado en el servidor, no solo en la sesión del navegador.
- [ ] La sesión vence sola y el botón Salir la borra.

### 3. Entradas y salidas
- [ ] Todo texto libre pasa por la función de limpieza del repo antes de guardarse (evita fórmulas `=`, `+`, `-`, `@` en Excel y CSV).
- [ ] Todo valor dinámico dentro de HTML (`unsafe_allow_html`, `st.html`, páginas estáticas) pasa por `html.escape`.
- [ ] Archivos subidos: solo el tipo esperado (`type=["xlsx"]`), tamaño razonable, error amable si no se pueden leer.
- [ ] Toda llamada de red lleva `timeout`.
- [ ] Los errores que ve el usuario no muestran rutas, tokens ni trazas (`showErrorDetails = "none"`).

### 4. Datos personales (Ley 1581 de 2012)
- [ ] Solo se piden los datos necesarios para la tarea, con autorización registrada.
- [ ] Teléfonos, correos y nombres de clientes solo los ven los roles que los necesitan.
- [ ] Existe forma de borrar a una persona cuando lo pida.
- [ ] Ningún dato real de clientes en el repositorio público (ni en pruebas ni en capturas): los datos viven en el repositorio privado de datos.

### 5. Páginas de pago (Bre-B y similares)
- [ ] Llave, titular y monto solo se cambian por un commit revisado; la página no acepta parámetros que los modifiquen.
- [ ] Política de seguridad de contenido (CSP), sin scripts de terceros, sin redirecciones abiertas, `rel="noopener"` en enlaces externos.

### 6. Dependencias
- [ ] Versiones acotadas en `requirements.txt`.
- [ ] `pip-audit -r requirements.txt` sin vulnerabilidades conocidas (lo corre el flujo **Seguridad** en GitHub Actions).
- [ ] Las actualizaciones de Dependabot se revisan y se unen con las pruebas en verde.

### 7. Revisión y pruebas
- [ ] Todo cambio llega por rama y *pull request*, con `ruff check .` y `pytest` en verde.
- [ ] Cambios en acceso, pagos, datos personales o secretos llevan una prueba nueva que lo cubra.
- [ ] Después de unir a `main`, se reinicia la app en Streamlit Cloud (*Reboot app*) y se verifica que abra.

## Pasos de cuenta (los hace el dueño de SAVA)

- GitHub → Settings → *Code security*: activar *Dependabot alerts*, *Dependabot security updates*, *Secret scanning* y *Push protection*.
- GitHub → Settings → *Branches*: proteger `main` (pedir *pull request* y que pasen las pruebas).
- Streamlit Cloud → *Settings → Secrets*: revisar que solo estén los secretos que la app usa.
