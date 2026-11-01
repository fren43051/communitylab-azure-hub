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
* **Túnel y Pruebas:** Conexión validada entre n8n y la API mediante túnel seguro documentado en `docs/INTEGRACION_WEBHOOK_N8N_LINKEDIN.md`.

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

## 📅 Hito 6: n8n con ngrok, persistencia en PostgreSQL y prueba de extremo a extremo (2026-10-25)
* **n8n local expuesto por ngrok:** dominio fijo `https://<tu-dominio-dev>.ngrok-free.app/`. Actualizados `docker/n8n/.env.example` y el README. Secretos `communitylab-n8n-ingest-webhook` y `communitylab-n8n-approval-webhook` del Key Vault apuntan al dominio nuevo.
* **Workflows en n8n (activos):** «CommunityLab - Ingesta LinkedIn» (`/webhook/linkedin-events`) y «CommunityLab - Callback de aprobación» (`/webhook/communitylab-aprobacion`). Credencial Header Auth «CommunityLab Webhook Secret» creada y asignada.
* **Persistencia en PostgreSQL (bug corregido):** las funciones de `azure_db.py` existían pero nadie las llamaba. Se añadió `persistir_en_db()` (no lanza excepciones), se llama desde `nodo_guardar_storage` y desde `revision.py` al aprobar o rechazar. Id de paquete = periodo + fecha de generación. Dos pruebas nuevas (79 pasando).
* **Prueba completa:** `tests/verificacion_completa.py --con-agente` con 10 de 10 comprobaciones OK. `scripts/n8n_probar_callback.py` forzado a UTF-8.
* **Datos demo (`datos demo/`):** `panel_demo_25.json` (carga manual en el panel) y `n8n_demo_30.json` (Requestly ➜ webhook de ingesta). El workflow de aprobación lo llama el panel, no se alimenta a mano.
* **Requestly:** `POST` a `/webhook/linkedin-events` con `Content-Type: application/json`, `ngrok-skip-browser-warning: 1` y body JSON válido (comillas dobles).

* **Despliegue y verificación (1 nov):** imagen `20261101044333` desplegada en API y panel con las versiones fijas y los prompts v2.2. `tests/verificacion_completa.py` dio 10 de 10 contra Azure (filas del paquete e interacciones en PostgreSQL, idempotencia) y `scripts/verificar_decision_db.py` confirmó aprobar y rechazar en la base. Se borró la interacción de prueba `azure-n8n-1`. No se hizo el clic en la interfaz del panel ni se rotó la API key de n8n (decisión del usuario). `.junie/` y `.langgraph_api/` van al `.gitignore`.

### ⏭️ Pendiente para la próxima sesión
1. Rotar la API key de n8n: crear otra con scopes de lectura y escritura de workflows y guardarla en el Vault (`communitylab-n8n-api-key`) con `scripts/n8n_rotar_api_key.ps1`.
2. Probar desde el panel desplegado aprobar y rechazar, y comprobar que la fila pasa a `aprobado` o `rechazado` en PostgreSQL.
3. Borrar los paquetes de prueba en Blob y en la base («Prueba n8n», `prueba-db`, `demo-mixto-2026`).
4. Lotes anteriores al cambio solo están en Blob: decidir si se migran a la base.
5. La caché de idempotencia es en memoria por réplica: valorar moverla a la base o a Redis.
6. Todo depende de PC, Docker Desktop y ngrok encendidos: valorar llevar n8n a Azure.

---

## 📅 Hito 7: idempotencia compartida, verificación en PostgreSQL y n8n en Azure (2026-10-26)
* **Idempotencia compartida:** la respuesta de cada lote se guarda en la tabla `communitylab_idempotencia` (PostgreSQL), con la memoria como primer nivel. Un lote repetido se detecta aunque lo reciba otra réplica. Probado en la API desplegada: el segundo envío devolvió `duplicado: true`. 81 pruebas pasando; las pruebas usan un SQLite temporal (`tests/conftest.py`).
* **Aprobar y rechazar vs PostgreSQL:** `scripts/verificar_decision_db.py` (mismo código que el panel) comprueba contra la base real que la fila pasa `pendiente` ➜ `aprobado` ➜ `rechazado` sin duplicarse. Resultado: todo OK. No se hizo el clic en el panel desplegado.
* **Rotar la API key de n8n:** `scripts/n8n_rotar_api_key.ps1` pide la clave oculta, la prueba, la guarda en Key Vault y desactiva las versiones antiguas. La clave nueva solo se puede crear desde la interfaz de n8n.
* **n8n en Azure (desplegado):** `scripts/azure_n8n_deploy.ps1 -VersionN8n 2.45.4` creó la Container App `communitylab-n8n` (n8n 2.45.4 estable, 1 vCPU / 2 GiB, 1 réplica) en `https://communitylab-n8n.<dominio-del-entorno>.westus.azurecontainerapps.io/`. Datos en la base `n8n` del PostgreSQL, clave de cifrado en el secreto `communitylab-n8n-encryption-key` y secretos `communitylab-n8n-ingest-webhook` / `communitylab-n8n-approval-webhook` apuntando a la URL nueva. `/healthz` responde 200. Arranca vacío: faltan los pasos manuales de abajo. El n8n local con ngrok sigue activo pero el panel ya llama al de Azure.
* **Aviso:** al redeplegar, las apps quedaron con 0 réplicas (`Stopped`) pese a `min-replicas 1`; se arreglaron con `az containerapp revision restart`. PostgreSQL estaba detenido y hubo que iniciarlo.
* **Clave del n8n local retirada:** en el Vault, `communitylab-n8n-api-key` tiene 3 versiones; las dos antiguas (la del n8n local y otra anterior) están desactivadas y solo queda habilitada la del n8n de Azure. Key Vault no permite borrar versiones sueltas. El n8n local ya no responde por ngrok; si se enciende, hay que borrar su API key desde Settings ➜ n8n API.
* **Nodos en verde:** los dos workflows (y los JSON de `docs/`) tienen `saveExecutionProgress`, `saveManualExecutions` y guardado de ejecuciones correctas y fallidas en `all`. Para verlos: Executions ➜ clic en una ejecución (nodos en verde, rojo si fallan) con *Auto refresh* activado; en vivo solo con ejecución manual (*Execute workflow*) o *Listen for test event* (`/webhook-test/`).
* **Datos demo nuevos:** `datos demo/n8n_demo_nuevo_20.json` (20 comentarios, Requestly ➜ ingesta; probado: `procesado`, 20 interacciones, 38 s) y `datos demo/panel_demo_nuevo_15.json` (15 mensajes, carga manual en el panel).
* **Requestly:** misma configuración que antes, solo cambia la URL a `https://communitylab-n8n.<dominio-del-entorno>.westus.azurecontainerapps.io/webhook/linkedin-events`. La cabecera `ngrok-skip-browser-warning` ya no hace falta.
* **Velocidad:** los nodos de n8n tardan milisegundos (aprobación ~0,1 s; normalizar ~10 ms). Casi todo el tiempo era el nodo HTTP a la API, es decir `gpt-5-mini` razonando. Ahora `LLM_REASONING_EFFORT` (por defecto `low`; `default` restaura el anterior), `ANALISIS_CONCURRENCIA` pasó de 8 a 12 y el post de LinkedIn y el newsletter se generan en paralelo. Lote de 20 comentarios: de ~38 s a ~22 s con la misma clasificación (6 éxito, 6 FAQ, 3 descartar). Desplegado en API y panel.

* **Persistencia verificada (26 oct):** una revisión externa señaló que "pruebas en verde con Postgres vacío" es un clásico, y era cierto: `verificacion_completa.py` solo comprobaba que las tablas existieran y los tests del webhook usaban un grafo falso que se saltaba el guardado. Ahora: (1) el webhook devuelve `persistencia_ok` y no cachea lotes que no se guardaron en la base; (2) `tests/test_mejoras.py` cuenta filas reales tras llamar al webhook y prueba el reintento tras un fallo de base (83 pruebas); (3) `tests/verificacion_completa.py` exige en PostgreSQL la fila del paquete y todas las interacciones del lote enviado. Pendiente: los ids de interacción sin `id` explícito (`msg_001`...) se repiten entre lotes y el guardado hace upsert por id, así que un lote puede pisar las interacciones de otro.

* **Revisión de ingeniería (26 oct):** (1) ids de interacción sin `id` ahora son `msg_001_<hash>` (request_id del emisor o huella del lote + posición, autor y texto): ya no se pisan entre lotes y los reintentos siguen siendo idempotentes; (2) interacciones y paquete se guardan en una sola transacción; (3) la huella del lote ignora el orden de `interacciones`; (4) los secretos opcionales ausentes en Key Vault se cachean durante el TTL; (5) el panel va con una réplica (su sesión vive en memoria) y la API con hasta 2; (6) los dos Webhook de n8n exigen Header Auth («CommunityLab n8n Entrada», secreto `communitylab-n8n-callback-secret`, creado en el Vault) y el nodo de ingesta genera ids deterministas; los dos flujos activos en Azure se reimportaron y `linkedin_simulado_enviar.py` envía la cabecera con `N8N_CALLBACK_SECRET`. 94 pruebas pasando (`tests/test_n8n_workflows.py` usa Node.js si está instalado). Los lotes antiguos sin id propio conservan sus ids anteriores.

* **Migración a Claude Sonnet 5 (28 oct):** con la cuota ampliada, `claude-sonnet-5` está desplegado en `foundry-fabian` (GlobalStandard). Nuevo proveedor `LLM_PROVIDER=azure-claude` en `src/graph/llm_provider.py`: usa `ChatAnthropic` contra `<AZURE_OPENAI_ENDPOINT>/anthropic` con la misma clave del Vault (no hay secretos nuevos). Claude Sonnet 5 rechaza `temperature` (HTTP 400), por eso no se envía; `nodes.py` lee también respuestas en bloques de texto. `azure_deploy.ps1` y `.env.example` lo fijan por defecto; `gpt-5-mini` sigue disponible con `LLM_PROVIDER=azure`. Probado con una llamada real de análisis (JSON válido) y 100 pruebas pasando. Los contenedores ya desplegados siguen con `gpt-5-mini` hasta ejecutar `azure_deploy.ps1`.

* **Agente de Claude en el panel (28 oct):** en Foundry ya existía `plucky-agent-xdnw3tr1qw` (`claude-sonnet-5`, solo búsqueda web e intérprete de código); el agente anterior `helpful-agent-g16y9rzhd8` usaba `gpt-5-mini`. No se creó ningún agente nuevo ni se tocó Azure. El chat del panel y la generación de la FAQ usan ahora el agente de Claude (`FOUNDRY_PANEL_AGENT_NAME`; si falla, la FAQ cae al modelo del pipeline; `FAQ_AGENTE=false` lo desactiva). Como ese agente no trae base de conocimiento ni memoria, el código le antepone las instrucciones del proyecto, los fragmentos de la base y la memoria del curador. El botón «Procesar» muestra «Compartiendo con el agente · enriqueciendo su base de conocimientos» e indexa las interacciones útiles del lote en el índice de Azure AI Search (sin autor, rotuladas como NO publicadas). Probado con una FAQ real vía el agente; 110 pruebas pasando. Pendiente: desplegar con `azure_deploy.ps1`.

* **Despliegue y pruebas de extremo a extremo (28 oct):** imagen `20261028022959` desplegada en `communitylab-api` (1-2 réplicas) y `communitylab-panel` (1 réplica), ambas con el agente de Claude del panel. Probado: (1) indexado de un lote pequeño en Azure AI Search con `compartir_lote`: 2 fragmentos rotulados NO publicados y sin autor, recuperados por la búsqueda híbrida y borrados después; (2) callback de aprobación a n8n con `X-Webhook-Secret`: 200 para aprobado y rechazado (se ejecutó el mismo código del panel, no el clic en la interfaz); (3) evaluación con Claude Sonnet 5: 65,3 % de categoría frente al 82,2 % de `gpt-5-mini` (ver README). Pendiente: ajustar el prompt de análisis para Claude o decidir si se vuelve a `LLM_PROVIDER=azure` para el análisis.

* **Prompt de análisis v2.1 (28 oct):** reglas explícitas para `caso_exito` (incluye hitos técnicos concluidos), desempate duda/bloqueo y cuatro ejemplos propios (ninguno del dataset de validación). Evaluación de 75 mensajes: Claude Sonnet 5 pasa de 65,3 % a 82,7 % en categoría; `gpt-5-mini` de 82,2 % a 83,6 % (73 evaluados). Los errores restantes son etiquetado discutible (saludos, enlaces e inyecciones etiquetados «Duda»; progresos vagos etiquetados «Logro»), que se dejan sin forzar. `prompt_version` pasa a 2.1; los paquetes antiguos conservan 2.0. 110 pruebas pasando. Pendiente: desplegar con `azure_deploy.ps1` y subir a Git.

* **Prompt de análisis v2.2 y métrica ajustada (28 oct):** el sentimiento de Claude fallaba sobre todo por usar «Positivo» donde el dataset espera «Muy Positivo» (10 de 14 fallos). Se añadió a `PROMPT_ANALISIS` una definición de la escala de sentimiento (sin ejemplos del dataset). 75 mensajes: Claude sentimiento 81,3 % ➜ 89,3 % (categoría 82,7 %, relevancia 0,63); `gpt-5-mini` 90,4 % ➜ 94,5 % (categoría 84,9 %, 73 evaluados). `scripts/evaluar_prompts.py` guarda ahora el detalle de sentimiento e informa `precision_categoria_ajustada` (acepta `descartar` solo en 13 ids discutibles listados en `DESCARTE_ACEPTABLE`; la estricta sigue siendo la referencia y las etiquetas no se tocaron). Nueva prueba `tests/test_evaluacion.py`; 117 pruebas pasando. Una sola ejecución por modelo: diferencias pequeñas no son significativas. Pendiente: desplegar con `azure_deploy.ps1` y subir a Git.

* **CI y dependencias fijadas (1 nov):** nuevo `.github/workflows/ci.yml` (ruff, pytest con Node.js y `docker build`, en cada push y pull request). `requirements.txt` pasa a versiones exactas (las de la suite verde) y `pytest` se movió a `requirements-dev.txt` junto con ruff y LangGraph Studio, así que la imagen de Azure es más ligera. Nuevo `pyproject.toml` con ruff (reglas `E9` y `F`); `ruff --fix` eliminó 16 imports sin usar. El README ya no lleva cifras fijas de pruebas (había 83, 110 y 117; la suite tiene 142) y muestra el badge del CI. La imagen desplegada en Azure no se tocó: las versiones fijas se aplicarán en el próximo `azure_deploy.ps1`.

* **Límite de peticiones del webhook (1 nov):** `api/webhooks.py` rechaza con 429 (y `Retry-After`) a quien supere `WEBHOOK_RATE_LIMIT_POR_MIN` peticiones por minuto desde la misma IP (60 por defecto, `0` lo desactiva). Se aplica antes de validar el secreto, así también frena los intentos de adivinarlo. La ventana vive en memoria de cada réplica y rastrea hasta 1000 IP. Nuevas pruebas en `tests/test_rate_limit.py`. También se publicaron `LICENSE`, `SECURITY.md` y la bitácora pasó a `docs/`; `docs/SEGUIMIENTO_PI.md` (memoria local del agente) queda fuera de Git. Pendiente: desplegar con `azure_deploy.ps1`.

* **Despliegue del límite y prueba del panel (1 nov):** imagen `20261101060608` desplegada en API y panel con el límite de peticiones. Comprobado en la API real: 70 peticiones seguidas dieron 60 × 401 y 10 × 429. Prueba de extremo a extremo con un navegador automático contra el panel desplegado: login, «Buscar borradores en Azure», «Cargar para revisión», alias `prueba-e2e` y clic en «Aprobar y guardar versión final». Resultado: `paquete-distribucion-aprobado.json` creado en Blob y la fila `Semana_44_2026-20261101071707` pasó a `aprobado` en PostgreSQL con revisor y fecha. Se borraron de Blob 12 paquetes de prueba (`demo-*`, `verificacion-*`, `prueba-db`, `Semana_Prueba_Mejoras`); los 19 con nombre de periodo se conservaron. Las tres apps siguen con `minReplicas` 0 (arranque en frío en la primera visita).

### ⏭️ Pendiente
1. Crear la API key nueva en n8n, ejecutar `n8n_rotar_api_key.ps1` y eliminar la antigua en n8n.
2. ~~Configurar el n8n de Azure~~ **Hecho (26 oct):** cuenta creada, workflows importados, credencial Header Auth «CommunityLab Webhook Secret» creada por API y asignada al nodo HTTP de la ingesta, ambos workflows activos. Probado: ingesta ➜ API de Azure ➜ `procesado` y guardado en PostgreSQL; callback aprobar ➜ `listo_para_publicar`, rechazar ➜ `solo_notificar` (HTTP 200). API key del n8n de Azure guardada en `communitylab-n8n-api-key`. Coste aprox. 35-45 USD/mes. Falta rotar esa key. El lote de prueba `azure-n8n-1` ya se borró (1 nov).
3. ~~Borrar paquetes de prueba de Blob~~ **Hecho (1 nov).** Quedan 19 paquetes con nombre de periodo; revisar si alguno sobra.
4. Pausar PostgreSQL al terminar (`azure_pausar.ps1 -Accion pausar`) y reactivarlo con `-Accion reanudar` al volver a trabajar.
5. Añadir capturas o un GIF del panel en `docs/img/` y enlazarlas en el README.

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
