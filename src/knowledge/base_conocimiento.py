"""
Base de conocimiento del agente de Foundry (Azure AI Search) para CommunityLab.

La base `knowledgebase748` usa una fuente de archivos cuyo indice (`ks-file-406-index`)
guarda fragmentos de texto (`snippet`) y su vector (`snippet_vector`, text-embedding-3-small).
Este modulo permite:
  - publicar en ese indice cada paquete APROBADO por un curador (el agente aprende de lo ya publicado);
  - buscar contexto (hibrido texto + vector) para apoyar la generacion de FAQ.

Todas las funciones degradan sin lanzar excepciones: si Azure no responde, el pipeline sigue.
Variables de entorno (opcionales):
  KB_ENABLED            "false" desactiva por completo la base de conocimiento (por defecto activa)
  KB_SEARCH_ENDPOINT    Endpoint de Azure AI Search
  KB_SEARCH_INDEX       Nombre del indice
  KB_EMBEDDING_ENDPOINT Endpoint de Azure OpenAI para embeddings
  KB_EMBEDDING_DEPLOYMENT  Despliegue de embeddings
"""
import hashlib
import os
import time
from typing import Optional

from src.config.logging_utils import log_evento, obtener_logger

LOGGER = obtener_logger("communitylab.knowledge")

API_VERSION = "2025-09-01"
ENDPOINT_BUSQUEDA = "https://proj-default-srch-32y7.search.windows.net"
INDICE = "ks-file-406-index"
ENDPOINT_EMBEDDINGS = "https://foundry-fabian.openai.azure.com"
DEPLOYMENT_EMBEDDINGS = "text-embedding-3-small"
ETIQUETA_APROBADO = "communitylab-aprobado"
ETIQUETA_LOTE = "communitylab-lote"
MAX_FRAGMENTOS_LOTE = 30


def kb_activa() -> bool:
    return os.getenv("KB_ENABLED", "true").lower().strip() not in ("0", "false", "no", "off")


def _cfg(nombre: str, defecto: str) -> str:
    return (os.getenv(nombre) or defecto).rstrip("/")


_CREDENCIAL = None
_CLIENTE_EMBEDDINGS = None


class _CredencialConCache:
    """Guarda cada token hasta poco antes de caducar (AzureCliCredential lanza `az` en cada llamada)."""

    def __init__(self, base):
        self._base = base
        self._tokens: dict = {}

    def get_token(self, *ambitos, **kwargs):
        clave = tuple(ambitos)
        token = self._tokens.get(clave)
        if token is None or token.expires_on - time.time() < 300:
            token = self._base.get_token(*ambitos, **kwargs)
            self._tokens[clave] = token
        return token


def _credencial():
    """Credencial unica reutilizada, con cache de tokens."""
    global _CREDENCIAL
    if _CREDENCIAL is None:
        from src.graph.foundry_agent import _crear_credencial

        _CREDENCIAL = _CredencialConCache(_crear_credencial())
    return _CREDENCIAL


def _token(ambito: str) -> str:
    return _credencial().get_token(ambito).token


def _embedding(texto: str) -> list[float]:
    global _CLIENTE_EMBEDDINGS
    if _CLIENTE_EMBEDDINGS is None:
        from azure.identity import get_bearer_token_provider
        from openai import AzureOpenAI

        _CLIENTE_EMBEDDINGS = AzureOpenAI(
            azure_endpoint=_cfg("KB_EMBEDDING_ENDPOINT", ENDPOINT_EMBEDDINGS),
            api_version="2024-10-21",
            azure_ad_token_provider=get_bearer_token_provider(
                _credencial(), "https://cognitiveservices.azure.com/.default",
            ),
        )
    respuesta = _CLIENTE_EMBEDDINGS.embeddings.create(
        model=os.getenv("KB_EMBEDDING_DEPLOYMENT", DEPLOYMENT_EMBEDDINGS), input=texto[:8000],
    )
    return list(respuesta.data[0].embedding)


def _url(ruta: str) -> str:
    return f"{_cfg('KB_SEARCH_ENDPOINT', ENDPOINT_BUSQUEDA)}/indexes/{os.getenv('KB_SEARCH_INDEX', INDICE)}/{ruta}?api-version={API_VERSION}"


def _cabeceras() -> dict:
    return {"Authorization": f"Bearer {_token('https://search.azure.com/.default')}", "Content-Type": "application/json"}


def paquete_a_documentos(paquete, periodo_referencia: str, revisor: str, comentarios: Optional[str] = None) -> list[dict]:
    """Convierte un paquete aprobado en fragmentos de texto (uno por activo) listos para indexar."""
    activos = paquete.activos_distribucion_generados
    resumen = paquete.resumen_comunidad
    base = f"Periodo {periodo_referencia}. Aprobado por {revisor}."
    if comentarios:
        base += f" Comentarios del curador: {comentarios}."
    temas = ", ".join(resumen.temas_principales) if resumen.temas_principales else "sin temas"

    fragmentos: list[tuple[str, str]] = []
    if activos.post_linkedin:
        p = activos.post_linkedin
        fragmentos.append(("post_linkedin", f"[Post de LinkedIn publicado] {p.titulo}\n{p.cuerpo}"))
    if activos.destaque_newsletter_semanal:
        n = activos.destaque_newsletter_semanal
        fragmentos.append(("newsletter", f"[Newsletter publicado] {n.titular}\n{n.resumen}"))
    if activos.sugerencia_contenido_faq:
        f = activos.sugerencia_contenido_faq
        respuesta = getattr(f, "respuesta", None) or getattr(f, "respuesta_sugerida", None) or ""
        fragmentos.append(("faq", f"[FAQ aprobada] Tema: {f.tema}\nOrigen: {f.origen}\n{respuesta}".strip()))

    documentos = []
    for tipo, texto in fragmentos:
        contenido = f"{texto}\n\n{base} Temas de la comunidad: {temas}."
        uid = "cl-" + hashlib.sha256(f"{periodo_referencia}|{tipo}|{contenido}".encode("utf-8")).hexdigest()[:32]
        documentos.append({
            "uid": uid,
            "snippet_parent_id": f"{ETIQUETA_APROBADO}/{periodo_referencia}/{tipo}",
            "snippet": contenido,
            "h1_header": f"CommunityLab - {tipo} aprobado",
            "metadata_storage_path": f"{ETIQUETA_APROBADO}/{periodo_referencia}/{tipo}.md",
        })
    return documentos


def analisis_a_documentos(analisis: list, periodo_referencia: str, maximo: Optional[int] = None) -> list[dict]:
    """Convierte las interacciones analizadas de un lote (aun no publicadas) en fragmentos para el agente.

    Se omiten las descartadas y las que fallaron al analizar; no se guarda el nombre del autor.
    Quedan rotuladas como NO publicadas para que el agente no las confunda con lo aprobado.
    """
    if maximo is None:
        try:
            maximo = int(os.getenv("KB_LOTE_MAX", str(MAX_FRAGMENTOS_LOTE)))
        except ValueError:
            maximo = MAX_FRAGMENTOS_LOTE
    utiles = [
        a for a in analisis
        if a.categoria_accion != "descartar" and "analisis_no_disponible" not in (a.temas or [])
    ]
    utiles.sort(key=lambda a: a.score_relevancia, reverse=True)
    documentos = []
    for a in utiles[:max(0, maximo)]:
        temas = ", ".join(a.temas) if a.temas else "sin temas"
        contenido = (
            f"[Interaccion de la comunidad analizada, aun NO publicada] Categoria: {a.categoria_accion}. "
            f"Sentimiento: {a.sentimiento}.\n{a.texto[:1500]}\n\nPeriodo {periodo_referencia}. Temas: {temas}."
        )
        uid = "cl-" + hashlib.sha256(f"{periodo_referencia}|{a.id}|{a.texto}".encode("utf-8")).hexdigest()[:32]
        documentos.append({
            "uid": uid,
            "snippet_parent_id": f"{ETIQUETA_LOTE}/{periodo_referencia}/{a.id}",
            "snippet": contenido,
            "h1_header": "CommunityLab - interaccion analizada",
            "metadata_storage_path": f"{ETIQUETA_LOTE}/{periodo_referencia}/{a.id}.md",
        })
    return documentos


def indexar_documentos(documentos: list[dict], lote: int = 16) -> dict:
    """Calcula los vectores y sube los documentos al indice (mergeOrUpload). Lanza excepcion si falla."""
    import requests

    for inicio in range(0, len(documentos), lote):
        trozo = documentos[inicio:inicio + lote]
        for doc in trozo:
            doc["snippet_vector"] = _embedding(doc["snippet"])
            doc["@search.action"] = "mergeOrUpload"
        r = requests.post(_url("docs/index"), headers=_cabeceras(), json={"value": trozo}, timeout=120)
        r.raise_for_status()
        fallidos = [x for x in r.json().get("value", []) if not x.get("status")]
        if fallidos:
            raise RuntimeError(f"{len(fallidos)} documento(s) rechazados por el indice")
    return {"status": "indexado", "documentos": len(documentos), "ids": [d["uid"] for d in documentos]}


def publicar_aprobado(paquete, periodo_referencia: str, revisor: str, comentarios: Optional[str] = None) -> dict:
    """Indexa lo aprobado en la base de conocimiento del agente. Nunca lanza excepciones."""
    if not kb_activa():
        return {"status": "omitido", "detalle": "KB_ENABLED=false", "documentos": 0}
    try:
        documentos = paquete_a_documentos(paquete, periodo_referencia, revisor, comentarios)
        if not documentos:
            return {"status": "omitido", "detalle": "El paquete no tiene activos publicables", "documentos": 0}
        resultado = indexar_documentos(documentos)
        log_evento(LOGGER, "aprobado indexado en la base de conocimiento", documentos=len(documentos))
        return resultado
    except Exception as error:
        log_evento(LOGGER, "no se pudo indexar en la base de conocimiento", error=str(error)[:300])
        return {"status": "error", "detalle": str(error)[:300], "documentos": 0}


def compartir_lote(analisis: list, periodo_referencia: str) -> dict:
    """Comparte con el agente las interacciones analizadas del lote (enriquece su base). Nunca lanza excepciones."""
    if not kb_activa():
        return {"status": "omitido", "detalle": "KB_ENABLED=false", "documentos": 0}
    try:
        documentos = analisis_a_documentos(analisis, periodo_referencia)
        if not documentos:
            return {"status": "omitido", "detalle": "El lote no tiene interacciones utiles para compartir", "documentos": 0}
        resultado = indexar_documentos(documentos)
        log_evento(LOGGER, "lote compartido con la base de conocimiento", documentos=len(documentos))
        return resultado
    except Exception as error:
        log_evento(LOGGER, "no se pudo compartir el lote con la base de conocimiento", error=str(error)[:300])
        return {"status": "error", "detalle": str(error)[:300], "documentos": 0}


def buscar_conocimiento(consulta: str, k: int = 3) -> list[str]:
    """Busqueda hibrida (texto + vector). Devuelve hasta k fragmentos o [] si falla."""
    if not kb_activa() or not (consulta or "").strip():
        return []
    try:
        import requests

        cuerpo = {
            "search": consulta[:1000],
            "top": k,
            "select": "snippet,h1_header",
            "vectorQueries": [{"kind": "vector", "vector": _embedding(consulta), "fields": "snippet_vector", "k": k}],
        }
        r = requests.post(_url("docs/search"), headers=_cabeceras(), json=cuerpo, timeout=30)
        r.raise_for_status()
        return [d["snippet"][:1200] for d in r.json().get("value", []) if d.get("snippet")]
    except Exception as error:
        log_evento(LOGGER, "busqueda en la base de conocimiento fallida", error=str(error)[:300])
        return []
