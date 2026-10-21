# Contexto de la conversación — CommunityLab Azure Hub

Resumen de todo lo hecho y decidido hasta el 2026-10-21, para retomar el trabajo sin perder contexto.
**No contiene secretos.** Las claves viven en Azure Key Vault (`foundry-vault1`); aquí solo se indica dónde.

## 1. Entorno general

- Proyecto local: `E:\Proyectos\CommunityLab Azure Hub` (Windows, PyCharm, PowerShell, venv en `.venv`, Python 3.11).
- Suscripción Azure: `59405053-cc51-45e7-9fd9-fb13ca8a435b`. Grupo de recursos: `foundry-fabian`. Región: `westus`.
- Usuario Azure: `nelson452025_outlook.es#EXT#@nelson452025outlook.onmicrosoft.com` (sesión con `az login`).
- Idioma de trabajo: español.

## 2. Recursos de Azure

| Recurso | Nombre | Notas |
|---|---|---|
| Foundry (Cognitive Services) | `foundry-fabian`, proyecto `proj-default` | Modelo `gpt-5-mini` (Estándar global) |
| Agente de Foundry | `helpful-agent-g16y9rzhd8` | Versión activa 4 (instrucciones de CommunityLab). Herramientas: web_search, code_interpreter, memory_search_preview, mcp (base de conocimiento) |
| Azure AI Search | `proj-default-srch-32y7` | Base de conocimiento `knowledgebase748` (la creó el portal de Foundry). Solo RBAC |
| Key Vault | `foundry-vault1` | Todos los secretos |
| Blob Storage | `communitylabfabian`, contenedor `activos-marketing` | En el portal aparece como "Cuenta de almacenamiento" |
| PostgreSQL Flexible | `communitylab-pg-fabian`, base `communitylab` | Burstable B1ms, tablas `communitylab_interacciones` y `communitylab_paquetes` |
| Container Registry | `communitylabfabianacr` | Imagen `communitylab` |
| Container Apps Env | `communitylab-env` (logs en `communitylab-logs`) | |
| Container App API | `communitylab-api` (FastAPI :8000) | https://communitylab-api.ambitioussea-bdbb1302.westus.azurecontainerapps.io |
| Container App panel | `communitylab-panel` (Streamlit :8501) | https://communitylab-panel.ambitioussea-bdbb1302.westus.azurecontainerapps.io |
| Presupuesto | `communitylab-60usd` | 60 USD/mes, alertas al 50/80/100 % a `nelson452025@outlook.es` |

Secretos en Key Vault: `communitylab-azure-openai-key`, `...-endpoint`, `...-deployment`, `communitylab-storage-connection-string`,
`communitylab-webhook-secret`, `communitylab-db-conn`, `communitylab-db-user`, `communitylab-db-password`,
`communitylab-panel-user`, `communitylab-panel-password`.

Roles asignados por mí (RBAC) sobre Search: `Search Index Data Reader` y `Search Service Contributor` a la identidad del
proyecto Foundry, a la de la cuenta `foundry-fabian` y al usuario. Las dos Container Apps usan identidad administrada con
`Key Vault Secrets User`, `Storage Blob Data Contributor` y `AcrPull`.

## 3. Cronología de lo hecho

1. **Agente de Foundry:** se instaló `azure-ai-projects`. La API key NO sirve con `AIProjectClient` (exige Entra ID); se usa `az login`.
   El error 403 de la base de conocimiento se resolvió con los roles sobre Search. Código: `src/graph/foundry_agent.py`,
   `scripts/foundry_agent_chat.py`, proveedor `LLM_PROVIDER=foundry` en `src/graph/llm_provider.py`.
2. **Instrucciones del agente:** `src/prompts/foundry_agent_instructions.md`, publicadas con `scripts/foundry_agent_actualizar.py` (versión 4).
3. **Servicios nuevos:** PostgreSQL, ACR, Container Apps. `Dockerfile`, `.dockerignore`, `scripts/azure_deploy.ps1`.
   `azure_db.py` soporta PostgreSQL (`DB_CONNECTION_STRING`) o SQLite local.
4. **Ajustes de la API/panel:** página de inicio en `/` (antes 404); el panel perdía el lote al pulsar Procesar (se guarda en `st.session_state`).
5. **Costes y pausa:** estimación ~50–60 USD/mes. `scripts/azure_pausar.ps1` (`pausar | reanudar | estado`).
6. **README** actualizado con todo lo de Azure.
7. **Mejoras traídas del fork del equipo** (`No-Country-simulation/Communitylab-G10-Grupo_34-`): adaptador de JSON plano,
   idempotencia del webhook (hash SHA-256), puntaje de relevancia calculado en código, prompts anti-inyección, logs con
   redacción, `scripts/evaluar_prompts.py`, `docs/ARQUITECTURA.md`, `docs/CONTRIBUTING.md`. Se corrigió el envío de `temperature` a `gpt-5-mini`.
8. **Decisión de LLM:** el pipeline usa `LLM_PROVIDER=azure` (llamada directa a `gpt-5-mini`, JSON estricto). El agente de Foundry
   no se usa en el pipeline; solo en chat/pruebas. Opción futura: usarlo solo para generar FAQ con la base de conocimiento.
9. **Panel Streamlit profesional con login:** `app/auth.py`, `app/estilos.py`, `app/assets/logo.svg`, `.streamlit/config.toml`.
   Usuario `curador`; la clave está en Key Vault (`communitylab-panel-password`). Bloqueo de 2 min tras 5 intentos.
   Se corrigió la legibilidad de la barra lateral y el paso "4 Publicado en Azure" (verde si se aprueba y guarda en Blob; rojo si no).
10. **Evaluación completa** (75 mensajes, `gpt-5-mini`): 73 evaluados; 82,2 % categoría, 84,9 % sentimiento, 95,9 % soporte; error de relevancia 0,92/6.
    `val_042` y `val_043` los bloqueó el filtro de contenido. Informe en `data/eval_completa.json`.
11. **Campo `modelo`:** `nombre_modelo_activo()` y `AZURE_OPENAI_DEPLOYMENT=gpt-5-mini` en las apps.
12. **PostgreSQL desde PyCharm:** host `communitylab-pg-fabian.postgres.database.azure.com`, puerto 5432, base `communitylab`,
    usuario en Key Vault (`communitylab-db-user`), SSL obligatorio. El firewall solo admite IPs autorizadas.
13. **Script de verificación para OBS:** `tests/verificacion_completa.py` (10 pasos). Comando:
    `python tests\verificacion_completa.py --pausa 2 --con-agente --abrir-panel`. Informe en `data/reporte_verificacion.json`.
    El video lo sube el usuario a LinkedIn manualmente.

## 4. Estado actual

- Pruebas: `pytest` → 52 pasan. Verificación completa → 10 de 10 OK (última ejecución).
- Despliegue en Azure al día (imagen más reciente con la corrección del paso 4 del panel).
- `azure_deploy.ps1` muestra un error ruidoso en `az containerapp update`, pero termina bien.

## 5. Pendientes y recomendaciones

1. **Rotar la API key de Foundry** que se compartió en el chat (no se usa en el código).
2. **Rotar la clave del panel y la de PostgreSQL** si se compartieron (se mostraron en el chat). Si cambia la de PostgreSQL, actualizar también `communitylab-db-conn` en Key Vault.
3. **n8n:** el siguiente paso acordado es una guía paso a paso para integrar n8n con el webhook (`docs/INTEGRACION_WEBHOOK_N8N_LINKEDIN.md`, `docs/n8n_workflow_communitylab.json`). Se dejó el webhook intacto para esto.
4. Valorar usar el agente de Foundry solo en el nodo de FAQ (requiere rol `Azure AI User` para las Container Apps y tocar `nodes.py`).
5. Controlar costes: `azure_pausar.ps1 -Accion pausar` al dormir; o `--min-replicas 0`.
6. Panel protegido solo con usuario/clave; para SSO activar Entra ID en la Container App.
7. Idempotencia del webhook en memoria por réplica (no compartida).

## 6. Preferencias del usuario

- Comunicación en español, explicaciones claras y paso a paso.
- Quiere un proyecto más profesional que el fork de su equipo.
- Quiere controlar el coste mensual de Azure.
- No ejecutar el comando rechazado de consulta de firewall/IP de PostgreSQL sin que el usuario lo vuelva a aprobar.
