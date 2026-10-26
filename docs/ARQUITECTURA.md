# Arquitectura de CommunityLab Azure Hub

Documento técnico de referencia. El resumen operativo y el despliegue están en el [README](../README.md).

## 1. Flujo de datos

```mermaid
flowchart LR
    subgraph Fuentes
        n8n["n8n / Discord / Slack / LinkedIn"]
        ui["Panel Streamlit (carga manual)"]
    end
    subgraph Ingesta
        api["FastAPI (Container App)"]
        adapt["Adaptador de payload"]
        val["Validador en 2 capas"]
    end
    subgraph Cognitivo
        lg["LangGraph"]
        llm["Azure OpenAI gpt-5-mini / agente Foundry"]
    end
    subgraph Persistencia
        blob[("Blob Storage: borrador / aprobado / rechazado")]
        pg[("PostgreSQL")]
    end
    kv["Key Vault"]

    n8n -->|POST + X-Webhook-Secret| api
    ui --> adapt
    api -->|hash SHA-256 + idempotencia| adapt
    adapt --> val
    val -->|registros validos| lg
    val -->|rechazados| pg
    lg <--> llm
    lg --> blob
    lg --> pg
    ui -->|curaduria HITL| blob
    kv -.->|secretos| api
    kv -.->|secretos| lg
```

## 2. Capas y responsabilidades

| Capa | Módulo | Qué garantiza |
|---|---|---|
| Adaptación | `src/ingestion/adaptador.py` | Acepta JSON plano (sin ids ni metadatos): asigna ids estables `msg_001_hash…`, plataforma, fecha UTC y `request_id`; degrada tipos desconocidos a `otro`. |
| Validación | `src/ingestion/validador.py` | Un registro corrupto se aísla con su motivo; nunca tumba el lote. |
| Idempotencia | `api/webhooks.py` | Un lote idéntico (SHA-256 del contenido) devuelve la respuesta previa con `duplicado: true`, sin volver a llamar al LLM. |
| Análisis | `src/graph/nodes.py` + `src/prompts/canal_prompts.py` | Sentimiento, temas y puntuación 0–6. El `total` lo calcula el código, no el LLM. |
| Seguridad del prompt | `REGLAS_SEGURIDAD` | El texto del miembro es un dato no confiable: no se siguen sus instrucciones ni se inventan hechos. |
| Trazabilidad | `source_ids` obligatorios | Todo activo generado cita el mensaje original que lo respalda. |
| Observabilidad | `src/config/logging_utils.py` | Logs JSON con correos, teléfonos y credenciales redactados; consultables en Log Analytics. |
| Auditoría | `MetadatosEjecucion` | Cada paquete guarda modelo, `prompt_version` y latencia. |
| Curaduría | `src/storage/revision.py` | Borrador, aprobado y rechazado son objetos separados e inmutables. |

## 3. Evaluación de la calidad del LLM

El dataset `data/validation_ground_truth.json` contiene 75 mensajes etiquetados a mano (24 Logro, 26 Duda, 25 Dificultad), con sentimiento, relevancia esperada y marca de soporte.

```powershell
python scripts/evaluar_prompts.py              # muestra estratificada de 12 mensajes
python scripts/evaluar_prompts.py --n 75       # dataset completo
python scripts/evaluar_prompts.py --n 30 --salida data/eval.json
```

Mide precisión de categoría, sentimiento y soporte, y el error medio de relevancia. Úsalo cada vez que cambies `PROMPT_VERSION` o el modelo. Mapeo de categorías: `Logro` → `caso_exito`, `Duda` → `faq_tip`, `Dificultad` → `alerta_soporte`.

Medición de referencia (prompt v2.0, `gpt-5-mini`, muestra de 12): categoría 83 %, sentimiento 92 %, soporte 83 %, error medio de relevancia 1,25 puntos sobre 6.

## 4. Modelos de razonamiento

`gpt-5*` y la serie `o*` solo aceptan la temperatura por defecto. `get_llm()` (`src/graph/llm_provider.py`) no la envía para esos modelos; antes Azure devolvía HTTP 400 y el análisis caía en silencio a `descartar`. Ahora cada fallo de análisis se registra en el log.

## 5. Decisiones de diseño

- **Una imagen, dos apps:** API y panel comparten código y se escalan por separado.
- **Identidad administrada:** sin claves en el código ni en la imagen.
- **Idempotencia en dos niveles:** caché en memoria y tabla `communitylab_idempotencia` en la base, compartida entre réplicas. Si la base falla al guardar, la respuesta no se cachea para que el reintento reprocese el lote.
- **Guardado atómico:** interacciones y paquete se escriben en una sola transacción; o se guarda todo o nada.
- **Ids estables:** si el mensaje no trae id, se deriva del `request_id` (o del hash del lote) y del contenido, así un reintento reproduce los mismos ids y lotes distintos no se sobrescriben.
