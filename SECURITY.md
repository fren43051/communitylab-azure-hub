# Política de seguridad

## Cómo reportar una vulnerabilidad

Si encuentras un fallo de seguridad, **no abras un issue público**. Usa el reporte privado de GitHub:
pestaña **Security ➜ Report a vulnerability** de este repositorio. Incluye los pasos para reproducirlo y el impacto que ves.

Es un proyecto personal: respondo en cuanto puedo, sin plazo garantizado.

## Qué no debe estar en el repositorio

- Contraseñas, claves de API, cadenas de conexión ni tokens. Los valores viven en Azure Key Vault; en el código solo aparecen sus **nombres**.
- Archivos `.env` ni bases de datos locales (`*.db`): están en `.gitignore`.
- Datos reales de personas. Los archivos de `data/` y `datos demo/` son simulados.

Si ves alguna credencial en el código o en el historial, avísame por el mismo canal privado para rotarla.

## Medidas ya aplicadas

- Secretos en Azure Key Vault, accedidos con identidad administrada.
- Webhook de la API protegido con `X-Webhook-Secret` (comparación con HMAC), límite de peticiones por cliente (respuesta 429) y Webhook de n8n con Header Auth.
- Panel con login y bloqueo tras varios intentos fallidos.
- Redacción de correos, teléfonos y credenciales en los logs y en las trazas de LangSmith.

## Limitaciones conocidas

- El límite de peticiones de la API (60 por minuto por IP, `WEBHOOK_RATE_LIMIT_POR_MIN`) vive en la memoria de cada réplica y se identifica por la IP del cliente; no sustituye a un WAF ni a un API Gateway. Además hay un máximo de 100 interacciones por lote.
- El bloqueo de login del panel es global, no por cliente.
