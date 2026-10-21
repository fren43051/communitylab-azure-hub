# Guía de contribución

## Flujo de trabajo

1. Crea una rama desde `main`: `feat/<tema>`, `fix/<tema>` o `docs/<tema>`.
2. Haz commits pequeños con mensajes en imperativo (`feat: adaptador de payload plano`).
3. Antes de abrir el PR ejecuta `pytest -q`. Debe pasar todo.
4. Si tocas prompts o el modelo, sube `PROMPT_VERSION` en `src/prompts/canal_prompts.py` y ejecuta `python scripts/evaluar_prompts.py`. Pega el resultado en el PR.

## Reglas del proyecto

- **Cero hechos inventados:** todo activo generado debe llevar `source_ids` no vacíos.
- **Contratos de datos:** los modelos Pydantic de `src/ingestion/models.py` son la única fuente de verdad. Un cambio de esquema exige actualizar tests y subir `schema_version`.
- **Sin secretos en el repositorio:** usa Key Vault (`src/config/secrets.py`) o `.env` local, que está ignorado por git.
- **Logs:** usa `src/config/logging_utils.py`. No imprimas textos de miembros ni credenciales con `print`.
- **Pruebas sin red:** `tests/conftest.py` fuerza `SECRETS_BACKEND=env`. Simula el LLM y el grafo; no llames a Azure desde los tests.

## Despliegue

Ver [README](../README.md#️-despliegue-en-azure-docker--container-apps). Resumen: `az login` y `.\scripts\azure_deploy.ps1`.
