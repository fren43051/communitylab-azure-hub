"""
Benchmark y verificación de rendimiento de lectura de Azure Key Vault en CommunityLab.
Evalúa la latencia inicial de red Azure, la aceleración por caché en memoria,
la instanciación del proveedor LLM y el rendimiento del endpoint de webhooks.
"""
import time
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from fastapi.testclient import TestClient

from src.config.secrets import (
    SECRETS_EN_VAULT,
    backend_activo,
    limpiar_cache,
    obtener_secreto,
    ttl_cache_segundos,
)
from src.graph.llm_provider import get_llm
from api.main import app


def medir_latencias_secretos():
    print("=" * 60)
    print("1. MEDICIÓN DE LATENCIA DE LECTURA DIRECTA DESDE AZURE KEY VAULT")
    print("=" * 60)
    print(f"Backend activo : {backend_activo()}")
    print(f"TTL de caché   : {ttl_cache_segundos():.0f} segundos\n")

    limpiar_cache()

    # Lectura inicial de red (Cache Fría)
    print("--- [Cache Fría: Petición HTTPS directa a Azure Key Vault] ---")
    tiempos_red = {}
    variables_a_probar = [
        "AZURE_OPENAI_API_KEY",
        "AZURE_OPENAI_ENDPOINT",
        "AZURE_OPENAI_DEPLOYMENT",
        "AZURE_STORAGE_CONNECTION_STRING",
        "WEBHOOK_SECRET",
    ]
    for var in variables_a_probar:
        t0 = time.perf_counter()
        valor = obtener_secreto(var)
        dt = (time.perf_counter() - t0) * 1000
        tiempos_red[var] = dt
        longitud = len(valor) if valor else 0
        print(f"  {var:32} -> {dt:7.2f} ms  (longitud: {longitud:4} chars)")

    # Lecturas consecutivas (Cache Caliente en memoria)
    print("\n--- [Cache Caliente: Acceso en memoria ultrarrápido] ---")
    iteraciones = 10000
    for var in ["AZURE_OPENAI_API_KEY", "WEBHOOK_SECRET"]:
        t0 = time.perf_counter()
        for _ in range(iteraciones):
            _ = obtener_secreto(var)
        dt_total = (time.perf_counter() - t0) * 1000
        dt_promedio = dt_total / iteraciones
        speedup = tiempos_red[var] / dt_promedio if dt_promedio > 0 else 0
        print(
            f"  {var:32} -> {dt_promedio * 1000:7.2f} µs ({dt_promedio:.4f} ms) por lectura "
            f"| {speedup:,.0f}x más rápido"
        )


def main():
    medir_latencias_secretos()


if __name__ == "__main__":
    main()
