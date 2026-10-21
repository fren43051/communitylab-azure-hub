# 📖 Bitácora de Desarrollo — CommunityLab en Microsoft Azure
**Proyecto:** CommunityLab – Motor Inteligente de Transformación y Distribución para Comunidades Digitales  
**Autor:** Nelson Reyes  
**Rol:** Backend & Cloud Architect / Lead Data & AI Engineer  

---

## 🎯 Resumen Ejecutivo del Proyecto
CommunityLab es un motor inteligente diseñado para procesar flujos de interacción orgánica desde comunidades tecnológicas (Discord, Slack, foros y formularios) y convertirlos sistemáticamente en activos de marketing institucional, contenidos educativos y resúmenes de métricas comunitarias. 

La arquitectura integra:
1. **Ingesta y Validación de Dos Capas (Pydantic V2):** Admisión flexible y tipado estricto que aísla registros vacíos para optimizar consumo de tokens.
2. **Orquestación Cognitiva con LangGraph:** Grafo multicapa con routers condicionales para bifurcación entre casos de éxito (`generar_caso_exito`) y soporte recurrente (`generar_faq`).
3. **Persistencia en la Nube con Microsoft Azure:** Almacenamiento y comprobación de integridad en Azure Blob Storage (contenedor `activos-marketing`) y base de datos relacional de trazabilidad.
4. **Seguridad y Cero Secretos en Disco con Azure Key Vault:** Gestión centralizada con `DefaultAzureCredential` (Azure CLI en desarrollo local e Identity en producción) y caché ultrarrápida en memoria (TTL 300s).
5. **Modelos LLM con Azure OpenAI Service:** Integración nativa del despliegue `gpt-5-mini` financiado directamente con créditos Azure.
6. **Interfaces de Consumo Dual:** API REST desacoplada en FastAPI para webhooks en tiempo real y panel interactivo en Streamlit para curaduría humana (*Human-in-the-Loop*).

---

## 📅 Hito 1: Fundaciones y Arquitectura del MVP (2026-09-22)
* **Diseño del Pipeline:** Definición del flujo desacoplado en capas (Ingesta Pydantic ➔ Orquestación LangGraph ➔ Persistencia Storage ➔ Streamlit UI).
* **Modelado de Dominio (`src/ingestion/models.py`):** Creación de esquemas tipados para `InteraccionCruda`, `LoteInteraccionesCrudo`, `AnalisisInteraccion`, `PuntuacionRelevancia` y el contrato final `PaqueteDistribucion` (versión 1.2.0).
* **Validador de Ingesta (`src/ingestion/validador.py`):** Lógica de separación automática: admite registros con contenido y descarta registros vacíos sin interrumpir el lote.

---

## 📅 Hito 2: Automatización en Tiempo Real con Webhook y n8n (2026-09-23)
* **Backend FastAPI (`api/`):** Construcción del servicio REST con endpoint `/health` y `POST /api/webhooks/linkedin`.
* **Seguridad Criptográfica:** Validación mediante cabecera `X-Webhook-Secret` con `hmac.compare_digest` para mitigar ataques de temporización.
* **Túnel y Pruebas:** Conexión validada entre n8n y la API mediante túnel seguro documentado en `INTEGRACION_WEBHOOK_N8N_LINKEDIN.md`.

---

## 📅 Hito 3: Acuerdos de Coordinación y Transferencia Técnica (2026-09-24)
* **Entorno Estandarizado:** Adopción de **Python 3.11** como estándar de ejecución y soporte multi-plataforma.
* **Documentación Técnica:** Elaboración de la matriz de resolución de dudas frecuentes para LangGraph, Storage y FastAPI.

---

## 📅 Hito 4: Calidad de Ingeniería y Suite Automatizada (2026-10-01)
* **Suite de Pruebas Automatizadas (`tests/`):**
  1. *Validación Pydantic:* Comprobación de admisión de registros válidos y aislamiento de textos vacíos en `validador.py`.
  2. *Contrato Estricto:* Test de integridad sobre el modelo `PaqueteDistribucion`.
  3. *Router de LangGraph:* Verificación unitaria de bifurcación condicional (`enrutar_categorias` hacia `generar_caso_exito` o `generar_faq`).
  4. *Seguridad de Endpoints:* Pruebas con `TestClient` para rechazo HTTP 401 sin secreto o token erróneo y diagnóstico en `/health`.

---

## 📅 Hito 5: Migración 100% Nativa a Microsoft Azure (2026-10-21)
* **Eliminación Total de Dependencias Anteriores:**
  * Desinstalación y purga completa de librerías propietarias antiguas (`oci`, `oracledb`).
  * Creación y activación de entorno virtual limpio bajo **Python 3.11**.
* **Aprovisionamiento y Conexión con Azure:**
  * **Azure Key Vault (`foundry-vault1`):** Asignación de rol RBAC `Key Vault Secrets Officer` y sincronización de secretos:
    * `communitylab-azure-openai-key`
    * `communitylab-azure-openai-endpoint`
    * `communitylab-azure-openai-deployment`
    * `communitylab-storage-connection-string`
    * `communitylab-webhook-secret`
  * **Azure Blob Storage (`communitylabfabian`):** Creación de cuenta de almacenamiento y contenedor `activos-marketing` (Región West US).
  * **Azure OpenAI Service:** Conexión validada con el modelo `gpt-5-mini` (`https://foundry-fabian.cognitiveservices.azure.com/`).
* **Adaptadores de Infraestructura Azure:**
  * `src/config/azure_auth.py`: Autenticación transparente mediante `DefaultAzureCredential`.
  * `src/config/secrets.py`: Gestor de secretos con backend `azure-keyvault` y caché en memoria (TTL 300s).
  * `src/storage/azure_storage.py`: Persistencia inmutable en Azure Blob Storage con verificación de lectura inmediata post-escritura.
  * `src/storage/azure_db.py`: Persistencia relacional de interacciones y decisiones HITL.
  * `src/graph/llm_provider.py`: Soporte de primera clase para `AzureChatOpenAI`.
* **Pruebas y Validación:**
  * Diagnóstico `scripts/azure_vault_check.py --storage`: 100% exitoso.
  * Ejecución de `main.py` con `gpt-5-mini` y subida a Azure Blob Storage: exitosa (`comprobacion_lectura: true`).
  * Suite de pruebas unitarias (`pytest`): **34 pruebas pasando (100%)**.

---

## 🛠️ Stack Tecnológico Integrado
* **Lenguaje & Entorno:** Python 3.11 / uv / pip
* **Cloud Provider:** Microsoft Azure
* **Seguridad & Secretos:** Azure Key Vault + `azure-identity` (DefaultAzureCredential)
* **Almacenamiento Objeto:** Azure Blob Storage (`azure-storage-blob`)
* **Inteligencia Artificial:** Azure OpenAI Service (`gpt-5-mini` / LangChain `AzureChatOpenAI`)
* **Orquestación Cognitiva:** LangGraph, LangChain
* **Validación de Datos:** Pydantic V2
* **Backend API:** FastAPI, Uvicorn
* **Frontend Web:** Streamlit (Human-in-the-Loop)
* **Automatización:** Webhooks, n8n, Docker
* **Testing:** Pytest (100% Passing)
