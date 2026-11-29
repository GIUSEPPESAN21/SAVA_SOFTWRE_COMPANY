# Despliegue en Streamlit Community Cloud · guía paso a paso

Orden recomendado. Cada paso dice **quién** lo hace y **cómo verificar** que quedó bien. Ningún secreto va al repositorio.

## 0. Probar antes de desplegar (opcional, 1 minuto)

```powershell
python -m pip install -r requirements.txt
python -m streamlit run demo_app.py
```
Abre la demostración con datos **ficticios** (CEO y 6 colaboradores). No se conecta a GitHub ni a Google y no guarda nada.

## 1. Token de GitHub (lo creas tú: GitHub no permite crearlo por API)

1. Abre <https://github.com/settings/personal-access-tokens/new> (Fine-grained token).
2. Nombre `sava-app-datos`, expiración **90 días** (anota la fecha para renovarlo).
3. **Repository access → Only select repositories →** `SAVA_SOFTWARE_COMPANY_DATABASE` (solo ese).
4. **Permissions → Repository:** `Contents: Read and write` y `Metadata: Read-only`. Nada más.
5. Genera y **copia el token una sola vez** (no lo pegues en chats, issues ni archivos del repo).

Verificación: la app, al iniciar, comprueba que el repo es privado, que la rama existe y que el token puede escribir.

## 2. Inicio de sesión (OIDC con Google)

1. <https://console.cloud.google.com/> → proyecto de SAVA → **Credenciales → ID de cliente de OAuth → Aplicación web**.
2. **URI de redireccionamiento autorizado:** `https://TU-SUBDOMINIO.streamlit.app/oauth2callback` (el subdominio lo eliges en el paso 4; ej. `sava-software`).
3. Copia `client_id` y `client_secret`.

## 3. Claves que se generan solas

```powershell
python scripts/preparar_secrets.py
```
Crea `.streamlit/secrets.toml` **local** (ignorado por Git) con `security.data_key` y `auth.cookie_secret` ya generados.
Reemplaza los marcadores `PEGA_AQUI_*` (token, correo del administrador, cliente OIDC, subdominio).

> **Guarda una copia de `security.data_key` fuera de la nube** (gestor de contraseñas). Si se pierde, los datos confidenciales del personal no se pueden recuperar.

## 4. Crear la app en Streamlit Cloud

1. Entra con tu cuenta de GitHub en <https://share.streamlit.io/> y conéctala al repo `GIUSEPPESAN21/SAVA_SOFTWRE_COMPANY` (el slug conserva el typo histórico).
2. **Repository:** `GIUSEPPESAN21/SAVA_SOFTWRE_COMPANY` · **Branch:** `giuseppesan21-sava-internal-app` (después del merge, `main`) · **Main file:** `app.py`.
3. **App URL:** elige el subdominio del paso 2. **Advanced settings → Python 3.11** o superior.
4. **Advanced settings → Secrets:** pega el contenido de `.streamlit/secrets.toml` (ya con tus valores).
5. **Deploy.**

Atajo: <https://share.streamlit.io/deploy?repository=GIUSEPPESAN21/SAVA_SOFTWRE_COMPANY&branch=giuseppesan21-sava-internal-app&mainModule=app.py>

## 5. Primer ingreso

1. Abre la URL con el correo definido en `app.admin_email`. Verás «Registro del administrador» → **Registrar mi cuenta como líder**.
2. El primer guardado **migra el workbook de v1 a v2** automáticamente y lo deja en la bitácora (actor `SISTEMA`).
3. **Administración → Parámetros → Cargar parámetros base** (precios, comisiones, tope).
4. **Equipo → Agregar persona** (nombre, correo OIDC, honorarios, contrato). Cada persona entra con su correo de Google verificado.
5. **Administración → Diagnóstico**: debe mostrar cifrado ✅ y la rama/archivo correctos.

## 6. Cierre mensual automático (opcional)

1. Copia `docs/workflows/cierre-mensual.yml` a `.github/workflows/cierre-mensual.yml` del **repo privado**, en su rama por defecto (`main`).
2. En el repo privado: *Settings → Secrets and variables → Actions → Variables* → `SAVA_DB_BRANCH` = la rama de datos.
3. Activa el cierre automático en **Administración → Parámetros** (`cierre.automatico = true`). Por defecto está en `false` (lo cierras tú en **Liquidación → Cierre mensual**).
4. Probar sin esperar al día 1: *Actions → Cierre mensual SAVA → Run workflow* (campo `periodo` opcional).

## 7. Google Workspace (opcional)

```powershell
python -m pip install google-auth-oauthlib
python scripts/google_oauth_token.py
```
Activa antes Google Docs, Sheets y Calendar API. Pega el `refresh_token` en `[google]` de Secrets. Sin esto, Docs/Sheets/Calendar quedan desactivados con un mensaje claro (el calendario local sigue funcionando).

## Lo que NO queda automático

- Crear el token, el cliente OIDC y el cliente de Google (requieren tu sesión en esos servicios).
- Renovar el token de GitHub antes de su vencimiento.
- Una copia de seguridad periódica del workbook y de `documentos/`/`archivo/` fuera de GitHub (Administración → Respaldo).
