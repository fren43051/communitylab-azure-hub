# 🚀 CommunityLab — Motor Inteligente de Transformación y Distribución para Comunidades Digitales en Microsoft Azure

[![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![LangGraph](https://img.shields.io/badge/Orquestación-LangGraph-FF4F00?style=for-the-badge&logo=diagram&logoColor=white)](https://langchain-ai.github.io/langgraph/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Microsoft Azure](https://img.shields.io/badge/Cloud-Microsoft_Azure-0078D4?style=for-the-badge&logo=microsoft-azure&logoColor=white)](https://azure.microsoft.com/)
[![Azure Key Vault](https://img.shields.io/badge/Security-Azure_Key_Vault-blue?style=for-the-badge&logo=microsoft-azure&logoColor=white)](https://azure.microsoft.com/services/key-vault/)
[![Azure Blob Storage](https://img.shields.io/badge/Storage-Azure_Blob_Storage-green?style=for-the-badge&logo=microsoft-azure&logoColor=white)](https://azure.microsoft.com/services/storage/blobs/)
[![Azure OpenAI](https://img.shields.io/badge/AI-Azure_OpenAI-74aa9c?style=for-the-badge&logo=openai&logoColor=white)](https://azure.microsoft.com/services/cognitive-services/openai-service/)
[![Azure Container Apps](https://img.shields.io/badge/Deploy-Azure_Container_Apps-0078D4?style=for-the-badge&logo=docker&logoColor=white)](https://azure.microsoft.com/products/container-apps)
[![Azure PostgreSQL](https://img.shields.io/badge/DB-Azure_PostgreSQL-336791?style=for-the-badge&logo=postgresql&logoColor=white)](https://azure.microsoft.com/products/postgresql)
[![CI](https://img.shields.io/github/actions/workflow/status/fren43051/communitylab-azure-hub/ci.yml?branch=main&style=for-the-badge&logo=githubactions&logoColor=white&label=CI)](https://github.com/fren43051/communitylab-azure-hub/actions/workflows/ci.yml)

**CommunityLab** ingiere interacciones de comunidades digitales (Discord, Slack, foros, redes sociales, LinkedIn), las analiza y clasifica mediante modelos de Inteligencia Artificial orquestados con **LangGraph**, y genera automáticamente activos de marketing listos para publicar (posts de LinkedIn, destacados para newsletter semanal y sugerencias de FAQ).

El proyecto implementa una arquitectura empresarial en **Microsoft Azure** (grupo de recursos `foundry-fabian`, región `westus`):
1. 🔐 **Azure Key Vault (`foundry-vault1`):** Gestión centralizada y cifrada de todos los secretos y credenciales (API keys de Azure OpenAI, cadena de PostgreSQL y token de webhook) con autenticación nativa vía identidad administrada / `DefaultAzureCredential` / Azure CLI y caché ultrarrápida en memoria.
2. 📦 **Azure Blob Storage (`communitylabfabian`):** Almacenamiento inmutable de paquetes de distribución JSON como Data Lake (versiones `borrador`, `aprobado` y `rechazado`) con confirmación de lectura post-escritura.
3. 🧠 **Microsoft Foundry (Azure AI Foundry):** Motor LLM predeterminado: **Claude Sonnet 5** (`claude-sonnet-5`, desplegado en `foundry-fabian`; `gpt-5-mini` sigue disponible con `LLM_PROVIDER=azure`) para análisis semántico, extracción de temas y generación de activos. Opcionalmente, un **agente de Foundry** con instrucciones, base de conocimiento (Azure AI Search), búsqueda web y memoria.
4. 🗄️ **Azure Database for PostgreSQL (`communitylab-pg-fabian`):** Trazabilidad de interacciones y decisiones de curaduría humana en tablas SQL (`communitylab_interacciones`, `communitylab_paquetes`). En local se usa SQLite automáticamente.
5. ⚡ **API HTTP con Webhooks (Azure Container Apps):** Ingesta automática en tiempo real integrada con **n8n**.
6. 🧑‍⚖️ **Human-in-the-Loop (HITL) (Azure Container Apps):** Panel interactivo en Streamlit con **login (usuario y clave en Key Vault)**, para curaduría, edición y aprobación/rechazo humano antes de publicar.
7. 🐳 **Docker + Azure Container Registry (`communitylabfabianacr`):** Una única imagen que sirve la API o el panel, construida directamente en Azure.

---

## 🎬 Flujo y Demostración

* 🎬 **Recorrido:** Ingesta por webhook o Streamlit ➔ validación con Pydantic ➔ LangGraph con bifurcación condicional ➔ generación de activos ➔ persistencia en Azure Blob Storage y Base de Datos ➔ revisión humana.
* ☁️ **Evidencia Azure:** El contenedor `activos-marketing` (cuenta de almacenamiento `communitylabfabian` en West US) almacena las versiones `borrador`, `aprobado` o `rechazado`. Cada escritura se comprueba con una lectura inmediata de verificación.
* 🌐 **Desplegado en Azure:** la API (`communitylab-api`) y el panel Streamlit (`communitylab-panel`) corren en Azure Container Apps (ver [Despliegue en Azure](#️-despliegue-en-azure-docker--container-apps)).
* 🧪 **Verificación automatizada:** suite completa de pruebas (python -m pytest -q, también en CI en cada push), incluyendo validación de contratos, seguridad HMAC con Key Vault, reintentos de LLM, proveedor Claude en Foundry, agente de Claude del panel (FAQ con respaldo y lote compartido con su base), persistencia (con recuento de filas en la base tras llamar al webhook), ids de interacción sin colisión y autenticación de los Webhook de n8n.

---

## 🏗️ Arquitectura del Pipeline y Almacenamiento en Azure

```text
                                  FUENTES DE COMUNIDAD
                       (Discord, Slack, Foros, Webhooks, LinkedIn)
                                           │
                 ┌─────────────────────────┴─────────────────────────┐
                 │                                                   │
                 ▼ (Modo Manual)                                     ▼ (Modo Automático)
     ┌───────────────────────┐                           ┌───────────────────────┐
     │  Streamlit UI / CLI   │                           │      n8n Workflow     │
     │  (Carga inicial)      │                           │ (Normalizador eventos)│
     └───────────┬───────────┘                           └───────────┬───────────┘
                 │                                                   │
                 │ JSON                                              │ POST (X-Webhook-Secret)
                 │                                                   ▼
                 │                                       ┌───────────────────────┐
                 │                                       │    FastAPI Endpoint   │
                 │                                       │ (/api/webhooks/...)   │
                 │                                       └───────────┬───────────┘
                 │                                                   │
                 └─────────────────────────┬─────────────────────────┘
                                           │
                                           ▼
                 ┌───────────────────────────────────────────────────┐
                 │             src/ingestion/validador.py            │
                 │      - Validación Pydantic (LoteInteracciones)    │
                 │      - Aislamiento de registros vacíos/inválidos  │
                 └─────────────────────────┬─────────────────────────┘
                                           │
                                           ▼
                 ┌───────────────────────────────────────────────────┐
                 │           LANGGRAPH COGNITIVE PIPELINE            │
                 │                                                   │
                 │               [nodo_analizar]                     │
                 │         (Extracción Sentimiento + Temas)          │
                 │                        │                          │
                 │                        ▼                          │
                 │             (enrutar_categorias)                  │
                 │                  ╱           ╲                    │
                 │                 ▼             ▼                   │
                 │      [generar_caso_exito]  [generar_faq]          │
                 │                 ╲             ╱                   │
                 │                  ▼           ▼                    │
                 │              [nodo_consolidar]                    │
                 │         (Estructura PaqueteDistribucion)          │
                 └─────────────────────────┬─────────────────────────┘
                                           │
                 ┌─────────────────────────┴─────────────────────────┐
                 ▼                                                   ▼
  ┌─────────────────────────────┐                     ┌─────────────────────────────┐
  │ 🗄️ BASE DE DATOS RELACIONAL │                     │ 📦 AZURE BLOB STORAGE       │
  │ - communitylab_interacciones│                     │ - Contenedor:               │
  │ - communitylab_paquetes     │                     │   activos-marketing         │
  │ - Histórico de Curaduría    │                     │ - Paquetes JSON inmutables  │
  └──────────────┬──────────────┘                     └──────────────┬──────────────┘
                 │                                                   │
                 └─────────────────────────┬─────────────────────────┘
                                           │
                                           ▼
                 ┌───────────────────────────────────────────────────┐
                 │               app/streamlit_app.py                │
                 │    (Panel HITL: Curaduría Humana y Aprobación)    │
                 └───────────────────────────────────────────────────┘

  ═══════════════════════════════════════════════════════════════════════════════════════════════
  🔐 CAPA DE SEGURIDAD (Azure Key Vault ──► src/config/secrets.py con Caché en Memoria)
     ├──► FastAPI Webhook      : Inyecta WEBHOOK_SECRET dinámicamente
     ├──► LangGraph Pipeline   : Inyecta AZURE_OPENAI_API_KEY y ENDPOINT
     ├──► Base de Datos        : Inyecta DB_CONNECTION_STRING
     └──► Azure Blob Storage   : Inyecta AZURE_STORAGE_CONNECTION_STRING o DefaultAzureCredential
  ═══════════════════════════════════════════════════════════════════════════════════════════════
```

---

## 📁 Estructura del Repositorio

```text
CommunityLab Azure Hub/
├── api/
│   ├── __init__.py
│   ├── main.py                 # App FastAPI (página de inicio /, /health y webhooks)
│   └── webhooks.py             # Endpoint POST /api/webhooks/linkedin protegido con Vault
├── .streamlit/
│   └── config.toml             # Tema del panel (colores, fuente, sin telemetría)
├── app/
│   ├── streamlit_app.py        # Panel Streamlit: login, pasos, métricas, pestañas y control de revisión HITL
│   ├── auth.py                 # Login: credenciales en Key Vault, comparación en tiempo constante y bloqueo
│   ├── estilos.py              # Identidad visual: CSS, cabecera, tarjetas de métricas, pasos e insignias
│   └── assets/logo.svg         # Logo de CommunityLab
├── data/
│   ├── interacciones_ejemplo.json     # Lote canónico de pruebas
│   ├── demo_01_contratacion.json      # Caso canónico: Contratación / Éxito
│   ├── demo_02_faq_langgraph.json     # Caso canónico: Duda técnica LangGraph
│   └── demo_03_mixto_invalido.json    # Caso mixto con descarte de corruptos
├── docs/
│   ├── ARQUITECTURA.md                     # Arquitectura, capas, evaluación del LLM y decisiones de diseño
│   ├── CONTRIBUTING.md                     # Flujo de ramas, reglas del proyecto y checklist de PR
│   ├── INTEGRACION_WEBHOOK_N8N_LINKEDIN.md # Guía técnica de integración con n8n
│   └── n8n_workflow_communitylab.json      # Flujo exportado de n8n para importar
├── scripts/
│   ├── azure_setup.py          # Sincronización de secretos a Azure Key Vault
│   ├── azure_vault_check.py    # Verificación de salud de Key Vault y Blob Storage
│   ├── benchmark_vault.py      # Medición de latencia y throughput de Key Vault y caché
│   ├── azure_deploy.ps1        # Construye la imagen en ACR y despliega/actualiza las Container Apps
│   ├── azure_pausar.ps1        # Pausa/reanuda servicios con coste continuo (pausar | reanudar | estado)
│   ├── azure_n8n_deploy.ps1    # Despliega n8n (versión estable) como Container App con datos en PostgreSQL
│   ├── n8n_rotar_api_key.ps1   # Prueba y guarda la API key de n8n en Key Vault y desactiva las antiguas
│   ├── verificar_decision_db.py # Comprueba aprobar/rechazar contra la base de datos real
│   ├── foundry_agent_chat.py   # Chat de consola con el agente de Azure AI Foundry
│   ├── foundry_agent_actualizar.py  # Publica nueva versión del agente con las instrucciones del repo
│   └── evaluar_prompts.py      # Mide la precisión del LLM contra el dataset etiquetado de 75 mensajes
├── src/
│   ├── config/
│   │   ├── azure_auth.py       # Autenticación unificada Azure (DefaultAzureCredential / az login)
│   │   ├── logging_utils.py    # Logs JSON con redacción de correos, teléfonos y credenciales
│   │   └── secrets.py          # Gestor centralizado de secretos con Azure Key Vault y caché
│   ├── ingestion/
│   │   ├── adaptador.py        # Homologa JSON plano (ids, metadatos, tipos) y calcula el hash del lote
│   │   ├── loader.py           # Carga de datos JSON
│   │   ├── models.py           # Modelos Pydantic de entrada y salida
│   │   └── validador.py        # Aislamiento y validación de registros crudos
│   ├── graph/
│   │   ├── state.py            # Estado tipado para LangGraph
│   │   ├── llm_provider.py     # Factory multi-proveedor (Azure OpenAI, Foundry, OpenAI, Gemini, Claude)
│   │   ├── foundry_agent.py    # Cliente del agente de Azure AI Foundry (compatible con .invoke()/.content)
│   │   ├── nodes.py            # Nodos de procesamiento, router y generadores
│   │   └── build_graph.py      # Grafo compilado de LangGraph
│   ├── prompts/
│   │   ├── canal_prompts.py    # Prompts estructurados por canal
│   │   └── foundry_agent_instructions.md  # Instrucciones del agente de Foundry
│   └── storage/
│       ├── azure_storage.py    # Almacenamiento versionado en Azure Blob Storage
│       ├── azure_db.py         # Persistencia relacional (PostgreSQL en Azure, SQLite en local)
│       └── revision.py         # Control de revisión humana y versionado
├── tests/
│   ├── conftest.py             # Fixtures de pruebas aisladas
│   ├── test_azure_db.py        # Pruebas del conector de base de datos Azure
│   ├── test_llm_provider.py    # Proveedor Claude en Foundry (sin temperatura) y lectura de respuestas en bloques
│   ├── test_mejoras.py         # Adaptador, puntaje, logs seguros, idempotencia y dataset
│   ├── test_n8n_workflows.py   # Header Auth de los Webhook de n8n e ids deterministas del nodo de ingesta
│   ├── test_panel.py           # Login del panel (sin sesión, clave mala, bloqueo) y carga de demo
│   ├── test_pipeline.py        # Pruebas del pipeline LangGraph y validaciones
│   └── test_secrets.py         # Pruebas unitarias de Azure Key Vault y caché
├── main.py                     # Script de ejecución por consola (CLI)
├── Dockerfile                  # Imagen única (API o panel según el comando de arranque)
├── .dockerignore               # Excluye .env, tests, docs y scripts de la imagen
├── requirements.txt            # Dependencias del proyecto para Azure
├── .env.example                # Plantilla de variables de entorno
└── README.md                   # Documentación principal
```

---

## ⚙️ Requisitos Previos

- **Python 3.11**
- (Opcional) **Node.js**: solo lo usan 2 pruebas de `tests/test_n8n_workflows.py` para ejecutar el nodo de ingesta de n8n; si no está instalado, esas pruebas se omiten.
- Cuenta en **Microsoft Azure** con sesión iniciada en Azure CLI (`az login`).
- Grupo de recursos con **Azure Key Vault** y **Azure OpenAI / Cognitive Services** (ej. `foundry-fabian`).
- Para el despliegue en la nube: **Azure CLI** (con las extensiones de Container Apps), **PowerShell** y permisos de *Owner* o *Contributor* + *User Access Administrator* sobre el grupo. No hace falta Docker local: la imagen se construye en Azure Container Registry.

---

## 🚀 Instalación y Puesta en Marcha

### 1. Preparar el entorno

```bash
# Crear entorno virtual con Python 3.11
python -m venv .venv

# Activar en Windows (PowerShell):
.\.venv\Scripts\Activate.ps1

# Instalar dependencias (versiones fijadas; es lo que va en la imagen de Azure)
pip install -r requirements.txt

# Para ejecutar las pruebas y el linter (pytest, ruff, LangGraph Studio)
pip install -r requirements-dev.txt
python -m pytest -q
ruff check .
```

En cada push y pull request, GitHub Actions (`.github/workflows/ci.yml`) ejecuta `ruff check`, `pytest` y un `docker build` de la imagen.

### 2. Configurar variables de entorno

Copia la plantilla `.env.example` para crear tu `.env`:

```bash
cp .env.example .env
```

El archivo `.env` ya viene preparado para conectarse a Azure Key Vault (`foundry-vault1`) y a Claude Sonnet 5 en Foundry (`claude-sonnet-5`).

Variables relacionadas con Azure:

| Variable | Para qué sirve |
|---|---|
| `SECRETS_BACKEND` | `azure-keyvault` (por defecto) o `env` (local/offline) |
| `AZURE_KEYVAULT_NAME` / `AZURE_KEYVAULT_URL` | Key Vault del que se leen los secretos |
| `LLM_PROVIDER` | `azure-claude` (Claude Sonnet 5 en Foundry), `azure` (Azure OpenAI), `foundry` (agente de Foundry), `openai`, `gemini`, `anthropic` |
| `AZURE_CLAUDE_DEPLOYMENT` / `AZURE_CLAUDE_ENDPOINT` | Despliegue de Claude (`claude-sonnet-5`) y, opcional, endpoint propio; por defecto usa `AZURE_OPENAI_ENDPOINT` + `/anthropic` y la misma clave. Claude no admite `temperature`, por eso no se envía |
| `AZURE_OPENAI_ENDPOINT` / `AZURE_OPENAI_DEPLOYMENT` / `AZURE_OPENAI_API_VERSION` | Endpoint del recurso y modelo `gpt-5-mini` (solo con `LLM_PROVIDER=azure`) |
| `FOUNDRY_PROJECT_ENDPOINT` / `FOUNDRY_AGENT_NAME` | Proyecto y agente de Foundry (solo con `LLM_PROVIDER=foundry`) |
| `FOUNDRY_PANEL_AGENT_NAME` / `FAQ_AGENTE` | Agente de Claude Sonnet 5 que usa el panel (por defecto `plucky-agent-xdnw3tr1qw`, ya existente en Foundry) y que redacta las FAQ; `FAQ_AGENTE=false` las genera con el modelo del pipeline |
| `AZURE_STORAGE_ACCOUNT` / `AZURE_STORAGE_CONTAINER` | Cuenta y contenedor de Blob Storage |
| `WEBHOOK_SECRET` / `WEBHOOK_MAX_ITEMS` | Seguridad y límite del webhook (en Azure el secreto viene de Key Vault) |
| `WEBHOOK_RATE_LIMIT_POR_MIN` | Peticiones por minuto y por IP que acepta el webhook antes de responder 429 (por defecto 60; `0` lo desactiva) |
| `PANEL_URL` | (Opcional) URL del panel; la página de inicio de la API enlaza a ella |
| `PANEL_USER` / `PANEL_PASSWORD` | Login del panel. En Azure salen de Key Vault (`communitylab-panel-user`, `communitylab-panel-password`) |
| `PANEL_AUTH_DISABLED` | `true` abre el panel sin login (solo desarrollo local; nunca en Azure) |

Los secretos se guardan en Key Vault con estos nombres (ver `src/config/secrets.py`): `communitylab-azure-openai-key`, `communitylab-azure-openai-endpoint`, `communitylab-azure-openai-deployment`, `communitylab-storage-connection-string`, `communitylab-webhook-secret`, `communitylab-db-conn`, `communitylab-db-user`, `communitylab-db-password`, `communitylab-panel-user` y `communitylab-panel-password` (más las claves de proveedores alternativos). Para subir tus secretos del `.env` al Vault: `python scripts/azure_setup.py --vault-name foundry-vault1`.

### 3. Verificar estado de Azure Key Vault y Blob Storage

Ejecuta la herramienta de diagnóstico:

```bash
python scripts/azure_vault_check.py --storage
```

Para medir la latencia y rendimiento de la caché:

```bash
python scripts/benchmark_vault.py
```

### 4. (Opcional) Usar el agente de Azure AI Foundry

El agente `helpful-agent-g16y9rzhd8` (instrucciones, herramientas, base de conocimiento y memoria configuradas en Foundry) se consume con `src/graph/foundry_agent.py`:

```bash
python scripts/foundry_agent_chat.py "Hola"      # chat de consola
# En .env: LLM_PROVIDER=foundry                  # usarlo como LLM del pipeline
```

* Autenticación por **Entra ID** (`az login`); la API key del recurso no sirve con `azure-ai-projects`. No guardes claves en el repositorio.
* Si la base de conocimiento (Azure AI Search `proj-default-srch-32y7`, solo RBAC) devuelve **403**, asigna `Search Index Data Reader` y `Search Service Contributor` sobre el servicio de búsqueda a la identidad administrada del **proyecto** Foundry (y a la de la cuenta `foundry-fabian`).
* En Windows, si `DefaultAzureCredential` no encuentra la sesión, el cliente usa Azure CLI primero (`az login`).
* Nota: el agente aplica sus propias instrucciones; para el pipeline JSON de LangGraph, `LLM_PROVIDER=azure-claude` (o `azure`) sigue siendo la opción más estricta.
* Las instrucciones del agente viven en `src/prompts/foundry_agent_instructions.md`. Para publicarlas como nueva versión en Foundry (conservando herramientas, conocimiento y memoria): `python scripts/foundry_agent_actualizar.py` (`--dry-run` para solo comprobar).

#### Memoria y base de conocimiento del agente (aprendizaje continuo)

* **Generación con contexto:** al crear posts, newsletter y FAQ, el pipeline busca en la base de conocimiento (búsqueda híbrida texto + vector sobre Azure AI Search) y en la memoria del curador, y añade ese contexto al prompt (`src/knowledge/`).
* **Ciclo de aprendizaje:** al aprobar en el panel, el contenido se indexa en la base de conocimiento; cada decisión (aprobada o rechazada, con su motivo) se guarda en la memoria del curador (`scope` = `curador-<alias>`). Si Azure falla, la decisión igual queda guardada y el panel avisa.
* **Chat en el panel:** sección «Asistente de curaduría» con acciones rápidas (reescribir, ¿ya publicamos algo parecido?, verificar datos con la web, temas que se repiten). Conserva el hilo de conversación y consume créditos de Azure en cada pregunta.
* **Agente de Claude en el panel y en las FAQ:** el chat y la sugerencia de FAQ usan el agente de Claude Sonnet 5 que ya existe en Foundry (`FOUNDRY_PANEL_AGENT_NAME`, por defecto `plucky-agent-xdnw3tr1qw`); si no responde, la FAQ se genera con el modelo del pipeline. Como ese agente solo trae instrucciones genéricas, el código le envía las instrucciones del proyecto (primer turno) y, en cada turno, fragmentos de la base de conocimiento y la memoria del curador.
* **Compartir el lote con el agente:** al pulsar «Procesar y generar activos» el panel muestra «Compartiendo con el agente · enriqueciendo su base de conocimientos» e indexa las interacciones útiles del lote (sin el nombre del autor, rotuladas como NO publicadas; máximo `KB_LOTE_MAX`, 30 por defecto). Los ids son estables: reprocesar el mismo lote no duplica fragmentos. Solo lo aprobado se marca como publicado.
* **Cargar documentación:** `python scripts/foundry_kb_sembrar.py` (`--dry-run` para solo contar) indexa el README, `docs/` y las instrucciones del agente. Es idempotente.
* **Variables opcionales:** `KB_ENABLED=false` y `MEMORY_ENABLED=false` las desactivan (las pruebas las desactivan). La memoria puede tardar unos 10–30 s en ser consultable tras guardarse.
* **Permisos en Azure (Container Apps):** la identidad administrada necesita `Foundry User` (antes llamado `Azure AI User`) sobre el proyecto Foundry (`scripts/azure_deploy.ps1` ya asigna estos roles y avisa si alguno falla), `Search Index Data Contributor` sobre `proj-default-srch-32y7` y `Cognitive Services OpenAI User` sobre la cuenta `foundry-fabian` (embeddings). En local basta `az login`.
* **Seguridad:** el contexto recuperado se marca como material de referencia, no como instrucciones. Cuida el gasto de AI Search, embeddings y búsqueda web frente al presupuesto.

---

## 💻 Modos de Ejecución

### Opción A: Ejecución por Terminal (CLI)
Procesa el lote canónico de ejemplo (`data/interacciones_ejemplo.json`) utilizando Azure OpenAI y persistiendo en Azure Blob Storage:
```bash
python main.py
```

### Opción B: Panel Interactivo Web (Streamlit HITL)
Inicia la interfaz de curaduría humana con edición y control de aprobación:
```bash
streamlit run app/streamlit_app.py
```

El panel pide **usuario y clave**. En local define `PANEL_USER` y `PANEL_PASSWORD` en `.env` (o `PANEL_AUTH_DISABLED=true` solo para desarrollo). Si no hay credenciales configuradas, el panel **no se abre**. Tras 5 intentos fallidos se bloquea el acceso 2 minutos.

El grafo guarda la salida inicial como `borrador`. Las decisiones humanas crean objetos separados con sufijo `aprobado` o `rechazado`, sin reemplazar el borrador, y registran el evento en la base de datos.

### Opción C: API HTTP con Webhook (Producción / n8n)
Levanta el servidor FastAPI para recepción automatizada:
```bash
uvicorn api.main:app --host 0.0.0.0 --port 8000
```
* **Swagger UI / Documentación interactiva:** `http://localhost:8000/docs`
* **Health Check:** `http://localhost:8000/health`
* **Endpoint Webhook:** `POST http://localhost:8000/api/webhooks/linkedin` (requiere cabecera `X-Webhook-Secret`).

### Opción D: LangSmith Studio (ver y probar el grafo en vivo)
Studio dibuja el grafo, permite lanzarlo, pausarlo en un nodo (interrupts) y revisar entradas, prompts y salidas de cada paso. Solo para desarrollo local:
```bash
pip install -r requirements-dev.txt
langgraph dev
```
Se abre `https://smith.langchain.com/studio/?baseUrl=http://127.0.0.1:2024` (inicia sesión en LangSmith). La configuración está en `langgraph.json` y el grafo en `src/graph/studio.py`, que añade un nodo `cargar_lote`: como entrada basta `{"archivo": "data/interacciones_ejemplo.json"}` (es el valor por defecto). Usa tu `.env`, y al ejecutar el grafo se guarda el borrador en Blob Storage y en la base de datos, igual que `python main.py`. Si el servidor se reinicia solo al detectar cambios, usa `langgraph dev --no-reload`.

### LangSmith: evaluación, revisión y monitoreo
`python scripts/langsmith_configurar.py` deja listo (idempotente) en la cuenta de `LANGSMITH_API_KEY`:

| Pieza | Nombre | Para qué |
|---|---|---|
| Dataset | `communitylab-validacion` | Los 75 mensajes etiquetados de `data/validation_ground_truth.json` (datos de prueba, no de la comunidad). |
| Cola de anotación | `communitylab-revision-hitl` | Recibe las trazas que el panel aprueba o rechaza. |
| Prompt Hub | `communitylab-analisis` | `PROMPT_ANALISIS` para probar variantes en el Playground (variable `{{texto}}`). |
| Regla automática | `communitylab-privacidad` | Sobre las trazas raíz de `communitylab-azure-hub`: marca `posible_dato_personal` si la salida contiene correos o teléfonos (evaluador de código, sin gastar tokens). |

- **Experimentos:** `python scripts/evaluar_prompts.py --n 12 --langsmith` lanza el prompt sobre el dataset y registra `precision_categoria`, `precision_categoria_ajustada`, `precision_sentimiento` y `precision_soporte`. Cambia `LLM_PROVIDER` y repite para comparar modelos lado a lado en *Datasets & Experiments*.
- **Revisión humana:** con el trazado activo, los botones Aprobar/Rechazar del panel guardan el feedback `decision_humana` (1 = aprobado, 0 = rechazado, con el comentario) sobre la traza del lote y la añaden a la cola. Si LangSmith falla, la decisión se guarda igual en Azure.
- **Monitoreo:** los paneles de latencia, errores, tokens y coste del proyecto `communitylab-azure-hub` se llenan solos con las trazas. Las alertas se definen en la propia interfaz de LangSmith.
- **Anonimizado:** con el trazado activo, antes de enviar cada traza se enmascaran correos (`[correo]`), teléfonos (`[telefono]`) y los campos de autor (seudónimo estable `autor-1a2b3c`). Solo afecta a la traza: el modelo recibe el texto real y Azure guarda lo mismo de siempre. El nombre de cada autor del lote también se enmascara dentro de los textos que redacta el modelo ("Felicidades, Laura"); los nombres de terceras personas escritos dentro de un mensaje **no** se detectan. Se apaga con `LANGSMITH_ANONIMIZAR=false`. Si el anonimizador no puede instalarse, el trazado se apaga en vez de enviar datos en claro.
- **Etiquetas y metadata:** cada traza lleva `canal:` (`webhook-linkedin`, `panel`, `cli`), `prompt:v2.2` y metadata (`periodo_referencia`, `llm_provider`, `modelo`) para filtrar y agrupar en LangSmith.
- **Alertas:** `python scripts/langsmith_configurar.py` crea `communitylab-errores` (≥3 errores/hora) y `communitylab-latencia` (media >30 s/hora) si defines `LANGSMITH_ALERTAS_WEBHOOK_URL` (y `LANGSMITH_ALERTAS_WEBHOOK_SECRET` si el destino exige `X-Webhook-Secret`). LangSmith solo notifica por webhook, PagerDuty o Dynatrace. El destino por defecto es el flujo de n8n `docs/n8n_workflow_alertas_langsmith.json` (Webhook `communitylab-alertas-langsmith`, con la misma credencial "CommunityLab n8n Entrada"): deja el aviso en `mensaje`; añade tras el nodo "Preparar aviso" el nodo de Teams, Slack o correo que quieras para reenviarlo.
- **Juez LLM con muestreo:** `python scripts/langsmith_juez.py` (por defecto 10 % de las trazas de las últimas 24 h; `--tasa`, `--horas`, `--simular`) puntúa con el LLM activo la fidelidad, la ausencia de invenciones y el tono del contenido generado, y guarda `juez_fidelidad`, `juez_sin_invenciones` y `juez_tono` como feedback de cada traza. Corre en tu equipo con tus claves (no se guarda ninguna clave de modelo en LangSmith), no repite trazas y solo ve texto ya anonimizado. LangSmith necesita un formato de modelo propio para crear el juez en su servidor; este script lo evita.
- **Casos reales al dataset:** `python scripts/langsmith_dataset_aprobados.py` (o `--simular`) añade al dataset `communitylab-casos-aprobados` las trazas que el panel aprobó. Son datos reales (anonimizados): revísalos antes en la cola.
- **Panel y API desplegados:** el anonimizado, las etiquetas y el registro de decisiones solo llegan a Azure tras redesplegar la imagen (`.\scripts\azure_deploy.ps1`).

---

## ☁️ Despliegue en Azure (Docker + Container Apps)

Todo el proyecto corre en el grupo de recursos `foundry-fabian` (región `westus`). Una **única imagen Docker** sirve dos aplicaciones independientes (API y panel) que se ejecutan en Azure Container Apps y comparten Key Vault, Blob Storage y PostgreSQL:

```text
                    az login + scripts/azure_deploy.ps1
                                   │ (az acr build)
                                   ▼
                    Azure Container Registry: communitylabfabianacr
                                   │ imagen communitylab
                  ┌────────────────┴────────────────┐
                  ▼                                 ▼
   Container App communitylab-api       Container App communitylab-panel
   FastAPI :8000 (webhook n8n)          Streamlit :8501 (curaduría HITL)
                  └────────────────┬────────────────┘
                                   │ identidad administrada
          ┌────────────────┬───────┴────────┬──────────────────────┐
          ▼                ▼                ▼                      ▼
     Key Vault        Blob Storage     PostgreSQL            Azure OpenAI / Foundry
  foundry-vault1   communitylabfabian  communitylab-pg-fabian  (gpt-5-mini, agente, AI Search)
```

#### Recursos de Azure

| Recurso | Nombre | Función |
|---|---|---|
| Key Vault | `foundry-vault1` | Secretos (`communitylab-db-conn`, `communitylab-webhook-secret`, claves de OpenAI...) |
| Blob Storage | `communitylabfabian` / `activos-marketing` | Paquetes JSON (borrador, aprobado, rechazado) |
| PostgreSQL Flexible Server | `communitylab-pg-fabian` / base `communitylab` | Tablas `communitylab_interacciones` y `communitylab_paquetes` (se crean solas) |
| Container Registry | `communitylabfabianacr` | Imagen Docker `communitylab` |
| Container Apps Environment | `communitylab-env` | Entorno de ejecución + logs en `communitylab-logs` |
| Container App (API) | `communitylab-api` | FastAPI / webhooks (puerto 8000) |
| Container App (panel) | `communitylab-panel` | Streamlit HITL (puerto 8501) |
| Log Analytics | `communitylab-logs` | Logs de las Container Apps |
| Azure AI Foundry | `foundry-fabian` / proyecto `proj-default` | Modelos `claude-sonnet-5` (por defecto) y `gpt-5-mini`, y agente `helpful-agent-g16y9rzhd8` |
| Azure AI Search | `proj-default-srch-32y7` | Base de conocimiento `knowledgebase748` del agente (creada por Foundry) |

#### URLs públicas

* **API:** `https://communitylab-api.<dominio-del-entorno>.westus.azurecontainerapps.io` (`/` inicio, `/docs` Swagger, `/health`, `POST /api/webhooks/linkedin`)
* **Panel:** `https://communitylab-panel.<dominio-del-entorno>.westus.azurecontainerapps.io`

El dominio del entorno lo imprime `scripts/azure_deploy.ps1` al terminar. Para `tests/verificacion_completa.py`, guarda las URL en tu `.env` como `COMMUNITYLAB_API_URL` y `COMMUNITYLAB_PANEL_URL`.

En el portal de Azure están en **Container Apps** (no en *App Services*), dentro del grupo `foundry-fabian`. Allí tienes *Información general* (URL), *Secuencia de registros* (logs en vivo), *Revisiones y réplicas* y *Escalado*.

#### ¿Por qué dos Container Apps?

Son dos programas distintos con su propio puerto: el **panel** (Streamlit, para personas) y la **API** (FastAPI, para el webhook de n8n). Usan la misma imagen; solo cambia el comando de arranque (`CMD` de uvicorn por defecto; el panel lo sobreescribe con `streamlit run`). Así escalan, fallan y se actualizan de forma independiente.

Las apps usan **identidad administrada** (sin claves en el código ni en la imagen): roles `Key Vault Secrets User` (sobre el Vault), `Storage Blob Data Contributor` (sobre la cuenta de almacenamiento) y `AcrPull` (sobre el registro). La cadena de PostgreSQL se lee de Key Vault (`DB_CONNECTION_STRING`): en Azure se guarda en PostgreSQL y en local, sin ese secreto, en SQLite (`data/communitylab.db`). Las tablas se crean solas en el primer uso.

### Publicar / actualizar

```powershell
az login
.\scripts\azure_deploy.ps1      # construye la imagen en ACR (no requiere Docker local) y actualiza ambas apps
```

El script es idempotente: si las apps no existen las crea (0,5 vCPU / 1 GiB; la API con 1–2 réplicas y el panel con 1, porque su sesión y el bloqueo de login viven en memoria), y si existen les pone la nueva imagen y variables de entorno. Además asigna los roles de la identidad administrada y al final imprime las URL públicas. Cada imagen se etiqueta con la fecha (`yyyyMMddHHmmss`) y como `latest`. Los recursos base (ACR, entorno, Key Vault, Storage, PostgreSQL) deben existir antes; el script acepta parámetros como `-Grupo`, `-Acr`, `-Entorno`, `-Vault` y `-Storage`.

**LLM y trazado en Azure:** por defecto el script configura `LLM_PROVIDER=nebius` (secreto `communitylab-nebius-api-key` del Vault) y `LANGSMITH_TRACING=true` (secreto `communitylab-langsmith-api-key`, proyecto `communitylab-azure-hub`). Con el trazado activo, el contenido de los mensajes (que puede incluir datos personales) se envía a LangSmith. Para apagarlo o volver al modelo anterior: `.\scripts\azure_deploy.ps1 -LangSmithTracing false -ProveedorLlm azure-claude`. Para rotar una clave basta con crear una versión nueva del secreto en el Vault (se aplica en menos de 5 min por la caché). En LangSmith, abre el proyecto, entra en la traza `CommunityLab` y pulsa el botón del grafo para ver los nodos en acción.

### Webhook de n8n

Apunta el nodo HTTP de n8n a `https://communitylab-api.<dominio>/api/webhooks/linkedin` con la cabecera `X-Webhook-Secret` (valor del secreto `communitylab-webhook-secret` del Vault). Guía completa en `docs/INTEGRACION_WEBHOOK_N8N_LINKEDIN.md`.

**Workflow listo para n8n en Docker local** (`docs/n8n_workflow_communitylab.json`: Webhook ➜ normalizar al contrato ➜ HTTP a la API de Azure, con 3 reintentos y timeout de 150 s). El secreto no va en el JSON: se usa una credencial *Header Auth* llamada `CommunityLab Webhook Secret` (cabecera `X-Webhook-Secret`).

```powershell
# 1. Credencial con el secreto del Vault (Settings ➜ Credentials ➜ Header Auth, o por CLI) y 2. importar el workflow:
#    Workflows ➜ Import from file ➜ docs/n8n_workflow_communitylab.json, asignar la credencial y publicar.
# 3. Probar (el primer lote tarda ~30 s por el LLM):
$b = '{"id":"demo-1","authorName":"Ana","comment":"Gracias a la sesión conseguí mi primer empleo"}'
Invoke-RestMethod -Method Post -Uri http://localhost:5678/webhook/linkedin-events -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($b))
```

Un evento sin texto hace fallar el nodo de normalización (error 500 en n8n), no llega a la API.

**Datos simulados de LinkedIn (sin credenciales reales):** `data/linkedin_simulado.json` contiene 8 comentarios con el formato que entregaría LinkedIn (`id`, `authorName`, `comment`, `createdAt`): logros, dudas técnicas, soporte y un mensaje de spam. Se envían al webhook de n8n con:

```powershell
python scripts/linkedin_simulado_enviar.py              # los 8 comentarios (~30-60 s por el LLM)
python scripts/linkedin_simulado_enviar.py --max 3      # solo los 3 primeros
python scripts/linkedin_simulado_enviar.py --dry-run    # solo muestra qué enviaría
```

**Los 75 mensajes etiquetados como datos simulados:** `data/validation_ground_truth.json` (75 casos, `val_001` a `val_075`: 24 logros, 26 dudas y 25 dificultades) también se puede enviar por n8n. El script los convierte al formato de LinkedIn y los manda en tandas (cada tanda es una llamada al LLM, así que tarda y consume créditos):

```powershell
python scripts/linkedin_simulado_enviar.py --fuente validacion --dry-run   # comprueba los 75 sin enviar
python scripts/linkedin_simulado_enviar.py --fuente validacion             # envía 3 tandas de 25
python scripts/linkedin_simulado_enviar.py --fuente validacion --tanda 15  # tandas más pequeñas
```

**Callback tras aprobar o rechazar (Azure ➜ n8n):** al decidir en el panel, `src/integraciones/n8n.py` hace un `POST` con la decisión y el paquete completo al webhook de n8n definido en `N8N_APPROVAL_WEBHOOK_URL` (en Azure, secreto `communitylab-n8n-approval-webhook` del Vault; opcionalmente `communitylab-n8n-callback-secret` se envía como `X-Webhook-Secret`). Sin URL el callback se omite; si n8n falla, la decisión igual queda guardada y el panel avisa. Plantilla receptora: `docs/n8n_workflow_aprobacion.json` (Webhook `/webhook/communitylab-aprobacion` ➜ devuelve `listo_para_publicar` con el post, o `solo_notificar` si se rechazó; añade ahí tu nodo de LinkedIn, Slack o correo).

```powershell
python scripts/n8n_probar_callback.py     # prueba aprobar y rechazar contra http://localhost:5678 (sin gastar créditos de KB/memoria)
```

Un n8n en `localhost` no es alcanzable desde las Container Apps: para el panel desplegado necesitas un túnel (ngrok o Cloudflare Tunnel) con `WEBHOOK_URL` en el contenedor de n8n, o llevar n8n a Azure. Al crear la credencial/secreto en el Vault, la URL del túnel va en `communitylab-n8n-approval-webhook`.

**n8n en Azure (configuración actual):** `scripts/azure_n8n_deploy.ps1 -VersionN8n 2.45.4` crea la Container App `communitylab-n8n` (n8n estable, 1 vCPU / 2 GiB, 1 réplica) con sus datos en una base `n8n` del PostgreSQL y la clave de cifrado en el secreto `communitylab-n8n-encryption-key`. Apunta los secretos `communitylab-n8n-ingest-webhook` y `communitylab-n8n-approval-webhook` a su URL (`.../webhook/linkedin-events` y `.../webhook/communitylab-aprobacion`). Arranca vacío: crea la cuenta de propietario, la credencial *Header Auth* «CommunityLab Webhook Secret», importa los dos workflows de `docs/` (ya traen el guardado de ejecuciones activado) y actívalos. La API key de n8n se guarda con `.\scripts\n8n_rotar_api_key.ps1 -UrlN8n <URL>` (la prueba, la guarda en `communitylab-n8n-api-key` y desactiva las versiones antiguas). Coste aprox. 35-45 USD/mes; pausar PostgreSQL también apaga n8n. Los nodos solo se ven en verde en vivo con *Listen for test event* (`/webhook-test/`); con `/webhook/` se ven en la pestaña *Executions*.

Datos demo en `datos demo/`: `n8n_demo_nuevo_20.json` (Requestly ➜ `POST .../webhook/linkedin-events`, `Content-Type: application/json`) y `panel_demo_nuevo_15.json` (carga manual en el panel con *Archivo JSON*). `python scripts/verificar_decision_db.py` comprueba contra la base que aprobar o rechazar actualiza la fila (`pendiente` ➜ `aprobado` ➜ `rechazado`).

**Alternativa, n8n local expuesto con ngrok:** el contenedor `N8N` se ejecuta con `WEBHOOK_URL` y `N8N_EDITOR_BASE_URL` apuntando al dominio fijo de ngrok (`https://<tu-dominio-dev>.ngrok-free.app/`), con los datos persistentes en `C:\n8n-data-nuevo` (montado en `/home/node/.n8n`; en Windows requiere `N8N_ENFORCE_SETTINGS_FILE_PERMISSIONS=false`) y `--restart unless-stopped`, con la credencial *Header Auth* «CommunityLab Webhook Secret» y los dos workflows de `docs/` importados. Los secretos `communitylab-n8n-ingest-webhook` (`.../webhook/linkedin-events`) y `communitylab-n8n-approval-webhook` (`.../webhook/communitylab-aprobacion`) del Vault usan ese dominio, así que el panel desplegado puede enviar a n8n y recibir el callback. Requiere el PC encendido, Docker Desktop y el endpoint de ngrok activo; si ngrok cambia el dominio, actualiza esos dos secretos. Comprobación: `curl https://<tu-dominio-dev>.ngrok-free.app/healthz` debe devolver `{"status":"ok"}`.

**Reparto de responsabilidades: panel = revisión manual, n8n = solo automático.**

| | Panel Streamlit | n8n |
|---|---|---|
| Entrada | Carga manual puntual (JSON o demo) | Automática: webhook, Schedule, LinkedIn, Discord |
| Análisis | Mismo pipeline (LangGraph) | Solo reenvía a la API, que contiene la inteligencia |
| Revisión | Editar, aprobar o rechazar (obligatoria antes de publicar) | No participa |
| Salida | Guarda `aprobado` / `rechazado`, alimenta el agente y avisa a n8n (callback) | Publica o notifica tras la decisión |

* **📥 Buscar borradores en Azure** (barra lateral, «Bandeja de revisión»): lista los `borrador` que n8n y la API dejaron en Blob Storage (por ejemplo con `scripts/linkedin_simulado_enviar.py`), indica si ya tienen decisión y permite cargar uno con **Cargar para revisión**. Funciona con el panel local o el desplegado, porque lee de Blob Storage.
* El panel **ya no envía lotes a n8n**: lo automático entra siempre por el webhook de n8n (`/webhook/linkedin-events`). Al decidir se guarda la versión `aprobado` / `rechazado`, se alimenta el agente y, si está configurado, se llama al callback de n8n.
* El callback del panel a n8n necesita alcanzarlo: panel local con n8n en Docker funciona sin túnel; el panel en Azure no llega a un n8n en `localhost`.
* El webhook de entrada tiene un límite de 100 interacciones por envío.
* **Tiempos de espera:** el análisis de las interacciones se hace en paralelo (`ANALISIS_CONCURRENCIA`, 12 por defecto; súbela o bájala según los límites de tu cuota de Azure OpenAI). Así un lote de 75 termina en menos de 2 minutos y no supera los timeouts de n8n (150 s en el nodo HTTP) ni de la ingress de Azure (240 s). Si Azure OpenAI responde 429, baja la concurrencia. Con modelos de razonamiento (`gpt-5*`, `o*`) se usa `LLM_REASONING_EFFORT=low` por defecto (`minimal`, `low`, `medium`, `high` o `default` para el valor del modelo): el análisis por comentario baja de ~5 s a ~2,7 s, y el post de LinkedIn y el newsletter se generan en paralelo. Un lote de 20 comentarios pasó de ~38 s a ~22 s.

### Pausar y reanudar para ahorrar coste

```powershell
.\scripts\azure_pausar.ps1 -Accion pausar     # antes de dormir: apps a 0 réplicas y PostgreSQL detenido
.\scripts\azure_pausar.ps1 -Accion reanudar   # al volver: inicia PostgreSQL y deja 1 réplica mínima
.\scripts\azure_pausar.ps1 -Accion estado     # solo consulta
```

* Al reanudar, PostgreSQL tarda 1–2 minutos; con las apps a 0 réplicas la primera visita tiene un arranque en frío de unos segundos.
* Pausado, el webhook de n8n no funciona (la base está parada). Los datos no se pierden.
* Azure reinicia PostgreSQL por sí solo a los 7 días de estar parado y vuelve a cobrar.
* También se puede hacer desde el portal: *PostgreSQL ➜ Detener* y *Container Apps ➜ Escalado ➜ réplicas mínimas = 0*.

### Probar la imagen en local con Docker (opcional)

```bash
docker build -t communitylab .
docker run --rm -p 8000:8000 --env-file .env communitylab                                   # API
docker run --rm -p 8501:8501 --env-file .env communitylab streamlit run app/streamlit_app.py \
  --server.port=8501 --server.address=0.0.0.0                                                # panel
```

El `.env` NO se incluye en la imagen (`.dockerignore`). En local el contenedor usa tu sesión de Azure solo si se la pasas; para pruebas rápidas usa `SECRETS_BACKEND=env`.

### Coste mensual estimado

Estimación con precios públicos aproximados de West US, en USD (no son precios de tu factura; confírmalos en el [calculador de Azure](https://azure.microsoft.com/pricing/calculator/) o en *Cost Management*):

| Servicio | Configuración | Coste aprox./mes |
|---|---|---|
| PostgreSQL Flexible Server | Burstable B1ms, 32 GB, sin alta disponibilidad | ~17 USD |
| Container Apps (API y panel) | 2 apps, 0,5 vCPU / 1 GiB, 1 réplica activa | ~25–35 USD |
| Container Registry | Basic | ~5 USD |
| Log Analytics | PerGB2018, 30 días | 0–3 USD |
| Blob Storage / Key Vault | Estándar, uso bajo | < 1 USD cada uno |
| Azure AI Search | Serverless (base de conocimiento) | Variable según uso |
| Foundry / `claude-sonnet-5` | Pago por tokens | Variable según uso |
| Bing Grounding (búsqueda web del agente) | Por consulta | Variable según uso |

**Total fijo aproximado: 50–60 USD/mes** (55–70 USD con uso moderado de IA y búsqueda). Para reducirlo: usa `azure_pausar.ps1`, pon `--min-replicas 0` en las apps, o consulta el presupuesto mensual de **60 USD** (`communitylab-60usd`, a nivel de suscripción), que avisa por correo al 50 %, 80 % y 100 % del gasto real y al 100 % del previsto. El gasto real se ve en *Cost Management ➜ Cost analysis* filtrando por el grupo `foundry-fabian` (los datos tardan ~24 h).

### Notas de seguridad
* El panel Streamlit exige **usuario y clave** (secretos `communitylab-panel-user` y `communitylab-panel-password` en Key Vault; comparación en tiempo constante y bloqueo de 2 min tras 5 fallos). Para cambiar la clave: `az keyvault secret set --vault-name foundry-vault1 --name communitylab-panel-password --value "<nueva>"` (se aplica en menos de 5 min por la caché de secretos). Para más usuarios o SSO, activa *Authentication* con Microsoft Entra ID en la Container App.
* El firewall de PostgreSQL permite "servicios de Azure" (`0.0.0.0`); para producción usa red privada o reglas por IP.
* La API del webhook se protege con `X-Webhook-Secret` (secreto en Key Vault); responde 401 si no coincide.
* Los dos Webhook de n8n (`/webhook/linkedin-events` y `/webhook/communitylab-aprobacion`) exigen *Header Auth* con la credencial «CommunityLab n8n Entrada» (cabecera `X-Webhook-Secret` = secreto `communitylab-n8n-callback-secret` del Vault); sin cabecera responden 403. Cualquier cliente externo (Requestly, o `scripts/linkedin_simulado_enviar.py` con la variable `N8N_CALLBACK_SECRET`) debe enviarla.
* No guardes claves en el repositorio. La API key del recurso Foundry no se usa en el código (el cliente usa Entra ID); si se ha compartido en algún lugar, rótala en el portal.
* Borra con `az group delete -n foundry-fabian` solo si quieres eliminar **todo** el grupo, incluidos Foundry y el agente.

### Solución de problemas

| Síntoma | Causa y solución |
|---|---|
| `403` del agente al consultar la base de conocimiento | Faltan roles sobre Azure AI Search: asigna `Search Index Data Reader` y `Search Service Contributor` a la identidad del proyecto Foundry. |
| `AzureKeyCredential ... has no attribute get_token` | `AIProjectClient` exige credencial de Entra ID (`az login`), no la API key. |
| `/` de la API devolvía 404 | Ya existe una página de inicio; los endpoints son `/docs`, `/health` y el webhook. |
| El panel se queda sin datos al pulsar *Procesar* | Corregido: el lote se guarda en `st.session_state`. Si ves un error rojo, es un fallo real del pipeline (permisos, LLM, Blob o base de datos). Recarga con Ctrl+F5. |
| Error de PostgreSQL al guardar | Comprueba que el servidor no esté parado (`azure_pausar.ps1 -Accion estado`) y que el secreto `communitylab-db-conn` sea válido; los errores de PostgreSQL no se ocultan con SQLite. |
| `az acr build` falla por codificación en Windows | `azure_deploy.ps1` ya usa `--no-logs` y UTF-8; revisa con `az acr task logs -r communitylabfabianacr`. |
| Todo se clasifica como `descartar` / `Unsupported value: 'temperature'` | `gpt-5*` y la serie `o*` solo admiten la temperatura por defecto. `get_llm()` ya no la envía a esos modelos; los fallos de análisis quedan en el log (`analisis fallido`). |

### Calidad y robustez

* **Payload plano:** el webhook y el cargador aceptan JSON sin `id` ni `metadata_origen` (`src/ingestion/adaptador.py`); un `tipo` desconocido pasa a `otro` y un registro corrupto se aísla sin tumbar el lote.
* **Idempotencia:** un lote idéntico (SHA-256) devuelve la respuesta previa con `"duplicado": true`, sin volver a llamar al LLM. La respuesta se guarda en la tabla `communitylab_idempotencia` de la base (compartida entre réplicas, caduca a los 7 días con `IDEMPOTENCIA_TTL_SEGUNDOS`), con una caché en memoria como primer nivel y respaldo si la base falla.
* **Persistencia verificada, no supuesta:** la respuesta del webhook incluye `persistencia_ok`. Si la base falla, el lote sigue en Blob pero `persistencia_ok` es `false`, se registra un error en el log y la respuesta **no** se cachea, así que el reintento de n8n vuelve a procesar y guardar en lugar de quedar como duplicado. `tests/test_mejoras.py` cuenta las filas de `communitylab_interacciones` y `communitylab_paquetes` tras llamar al webhook (el guardado usa el nodo real; solo se simulan el LLM y Blob), y `tests/verificacion_completa.py` falla si, tras el lote real, no están en PostgreSQL ni el paquete ni todas sus interacciones.
* **Ids sin colisión:** si una interacción no trae `id`, se genera `msg_001_<hash>` a partir del `request_id` del emisor (o de la huella del lote), la posición, el autor y el texto. Un reintento produce los mismos ids y dos lotes distintos no se pisan en el upsert. Interacciones y paquete se guardan en una sola transacción. La huella del lote ignora el orden de las claves y el de `interacciones`. El nodo de ingesta de n8n también deriva ids deterministas del contenido.
* **Puntaje determinista:** el `total` de relevancia (0–6) lo suma el código, no el LLM.
* **Prompts seguros:** los textos de miembros se tratan como datos no confiables; no se inventan hechos ni se publican datos personales. Cada paquete guarda `prompt_version` y el modelo usado.
* **Logs estructurados:** JSON con datos sensibles redactados (`src/config/logging_utils.py`).
* **Evaluación con dataset etiquetado:** `python scripts/evaluar_prompts.py --n 75` mide categoría, sentimiento, soporte y relevancia sobre `data/validation_ground_truth.json` (evaluación completa con `gpt-5-mini` y prompts v2.0: **73 de 75 mensajes evaluados**, 82,2 % categoría, 84,9 % sentimiento, 95,9 % soporte y error medio de relevancia 0,92 sobre 6; los 2 restantes los bloqueó el filtro de contenido de Azure OpenAI y el pipeline los deja para revisión manual; informe en `data/eval_completa.json`).
* **Evaluación con Claude Sonnet 5 (28 oct, `LLM_PROVIDER=azure-claude`, prompts v2.0, 75 de 75 mensajes evaluados):** 65,3 % categoría, 81,3 % sentimiento, 98,7 % soporte y error medio de relevancia 0,8. Era peor que `gpt-5-mini` en categoría: Claude acertaba casi todas las dificultades (24 de 25) pero clasificaba 11 logros como FAQ y descartaba 5 logros y 9 dudas. La cifra de 82,2 % de arriba corresponde a `gpt-5-mini`, no a Claude.
* **Prompt de análisis v2.1 (28 oct):** define `caso_exito` como algo que el miembro cuenta que ya logró o concluyó (incluye hitos técnicos: PR fusionado, migración terminada, prueba que pasa), separa la duda abierta (`faq_tip`) del bloqueo (`alerta_soporte`) y añade cuatro ejemplos propios, ninguno tomado del dataset de validación. Resultado sobre los 75 mensajes: **Claude Sonnet 5 82,7 % categoría** (antes 65,3 %), 81,3 % sentimiento, 100 % soporte, error de relevancia 0,72; **`gpt-5-mini` 83,6 % categoría** sobre 73 evaluados (82,2 % con v2.0; 2 los bloquea el filtro de contenido), 90,4 % sentimiento, 100 % soporte, error 1,0. Los fallos restantes de Claude son 13 y son sobre todo etiquetado discutible del dataset: 9 saludos, emojis, enlaces e intentos de inyección etiquetados «Duda» que las reglas de seguridad mandan descartar, y 4 progresos vagos etiquetados «Logro» que el prompt descarta a propósito. No se ajustó el prompt para acertarlos. Desplegado en Azure el 1 nov (imagen `20261101044333`).
* **Prompt de análisis v2.2 y métrica ajustada (28 oct):** el sentimiento de Claude fallaba en 14 mensajes: 10 eran logros concluidos que marcaba «Positivo» en vez de «Muy Positivo» y 4 eran progresos vagos marcados «Neutral». La v2.2 define la escala de sentimiento con criterios (concluido y comprobable ➜ «Muy Positivo»; avance modesto ➜ «Positivo»; preguntas, saludos y progresos vagos ➜ «Neutral»), sin copiar mensajes del dataset. Resultado sobre los 75 mensajes: **Claude Sonnet 5 89,3 % sentimiento** (81,3 % con v2.1), 82,7 % categoría, 100 % soporte, error de relevancia 0,63; **`gpt-5-mini` 94,5 % sentimiento** (90,4 % con v2.1), 84,9 % categoría sobre 73 evaluados, 100 % soporte, error 0,97. `scripts/evaluar_prompts.py` informa además `precision_categoria_ajustada`, que acepta `descartar` solo en 13 casos de etiquetado discutible listados id por id en `DESCARTE_ACEPTABLE` (9 saludos, emojis, enlaces e inyecciones etiquetados «Duda» y 4 progresos vagos etiquetados «Logro»): con ella ambos modelos llegan a 100 %. **La cifra de referencia sigue siendo la estricta**, porque la ajustada la define quien mide; la etiqueta original del dataset no se modifica. Es una sola ejecución por modelo sobre 75 mensajes: las diferencias de pocos puntos entre modelos no son significativas. Desplegado en Azure el 1 nov (imagen `20261101044333`).
* Más detalle en `docs/ARQUITECTURA.md` y `docs/CONTRIBUTING.md`.

---

## 🧪 Pruebas Automatizadas (Pytest)

Ejecuta la suite de pruebas unitarias:

```bash
pytest -v
```

### Verificación completa para demo / grabación (OBS)

`tests/verificacion_completa.py` ejecuta en orden todas las comprobaciones de punta a punta y termina con una tabla resumen (código de salida 0 si todo pasa). No lo recoge `pytest`: se ejecuta a mano con `az login` hecho.

```bash
python tests/verificacion_completa.py --pausa 2 --con-agente --abrir-panel
```

Comprueba: secretos de Key Vault, `pytest`, ingesta y aislamiento de registros corruptos, pipeline LangGraph con `gpt-5-mini`, Blob Storage (guardado y relectura), PostgreSQL, API desplegada, webhook (401 con secreto malo, lote real, idempotencia), panel Streamlit y agente de Foundry. Opciones: `--rapido` (sin pytest ni LLM), `--local` (API y panel en localhost), `--url-api` / `--url-panel`. El informe queda en `data/reporte_verificacion.json`. No imprime secretos.

Cobertura de pruebas (`python -m pytest -q`, también en CI):
* **Login del panel:** sin sesión solo se ve el acceso, clave incorrecta, clave correcta, bloqueo tras 5 intentos y panel cerrado si faltan credenciales.
* **Validación de Datos:** Aislamiento y filtrado de registros corruptos con Pydantic.
* **Router de LangGraph:** Bifurcación condicional (`caso_exito` vs `faq`).
* **Seguridad Webhook:** Validación de cabecera HMAC contra Azure Key Vault y rechazo HTTP 401.
* **Gestor de Secretos:** Comprobación de caché TTL, degradación controlada y Vault mock.
* **Conector Azure DB:** Pruebas de conexión e inserción de paquetes e interacciones.
* **Azure Blob Storage:** Verificación de subida versionada y comprobación de lectura.
* **Resiliencia LLM:** Reintentos ante respuestas corruptas y errores limpios.
* **Adaptador y webhook:** JSON plano sin ids, tipos desconocidos, lotes duplicados (idempotencia) y registros corruptos aislados.
* **Puntaje y prompts:** el `total` se calcula en código y los prompts incluyen reglas anti-inyección.
* **Logs seguros:** redacción de correos, teléfonos y credenciales.
* **Ids y n8n:** estabilidad de ids en reintentos, lotes distintos sin colisión, guardado atómico, huella independiente del orden de las interacciones, caché de secretos ausentes y Header Auth de los Webhook de n8n.
* **Evaluador de prompts:** calificación estricta y ajustada, que `descartar` solo se perdone en los 13 casos listados, la escala de sentimiento y la versión del prompt (`tests/test_evaluacion.py`, sin llamar a ningún LLM).
* **Persistencia e idempotencia compartida:** guardado en PostgreSQL tras el lote, actualización de la fila al aprobar o rechazar y respuesta de lotes repetidos desde la tabla `communitylab_idempotencia` (las pruebas usan un SQLite temporal).

---

## 📄 Licencia, seguridad y bitácora

* **Licencia:** [MIT](LICENSE).
* **Seguridad:** para reportar una vulnerabilidad de forma privada, lee [SECURITY.md](SECURITY.md). Los datos de data/ y datos demo/ son simulados.
* **Bitácora de desarrollo:** [docs/BITACORA.md](docs/BITACORA.md).
