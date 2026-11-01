"""
Trazado opcional con LangSmith para el grafo de CommunityLab.

Desactivado por defecto: los mensajes de la comunidad pueden contener datos personales y,
con el trazado activo, el contenido de cada llamada al LLM se envia a LangSmith.
Se activa con LANGSMITH_TRACING=true y una clave LANGSMITH_API_KEY (Key Vault o entorno).
LangChain/LangGraph leen la configuracion de `os.environ`, por eso aqui se copia desde el gestor de secretos.
"""
import hashlib
import os
import re

from src.config.secrets import obtener_secreto

PROYECTO_POR_DEFECTO = "communitylab-azure-hub"
COLA_REVISION = "communitylab-revision-hitl"
CLAVE_FEEDBACK_DECISION = "decision_humana"
_VALORES_VERDADEROS = ("1", "true", "yes", "si", "on")
_VALORES_FALSOS = ("0", "false", "no", "off")

_CORREO = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
# Telefonos: grupos de 3 cifras (3-3-3/4), con prefijo opcional. No coincide con fechas (2026-10-02) ni ids.
_TELEFONO = re.compile(r"(?<!\d)(?:\+\d{1,3}[\s.-]?)?\d{3}[\s.-]?\d{3}[\s.-]?\d{3,4}(?!\d)")
_CLAVES_AUTOR = {"autor", "authorname", "author", "nombre_autor", "curador", "revisor"}
# Lineas "Autor: <nombre>" que el grafo escribe en los textos enviados al modelo.
_LINEA_AUTOR = re.compile(r"(?m)^(Autor:[ \t]*)(.+?)[ \t]*$")


def langsmith_solicitado() -> bool:
    return (os.getenv("LANGSMITH_TRACING") or "").strip().lower() in _VALORES_VERDADEROS


def _seudonimo(valor: str) -> str:
    return "autor-" + hashlib.sha256(valor.encode("utf-8")).hexdigest()[:6]


# Nombres de los autores del lote en curso: el modelo suele repetirlos en lo que redacta ("Felicidades, Laura").
_MAX_NOMBRES = 5000
_nombres: dict[str, str] = {}  # palabra (minusculas) -> seudonimo del autor completo
_patron_nombres: re.Pattern | None = None


def registrar_autores(autores) -> None:
    """
    Registra los nombres de los autores (completos y cada palabra de 3+ letras) para enmascararlos tambien cuando
    aparecen dentro de otros textos de la traza. Llamar justo antes de lanzar el grafo.
    """
    global _patron_nombres
    for autor in autores or []:
        autor = str(autor or "").strip()
        if len(autor) < 3 or autor.lower() in ("anonimo", "anonymous"):
            continue
        seudonimo = _seudonimo(autor)
        for palabra in [autor, *re.findall(r"[^\W\d_]{3,}", autor)]:
            if len(_nombres) < _MAX_NOMBRES:
                _nombres[palabra.lower()] = seudonimo
    if _nombres:
        claves = sorted(_nombres, key=len, reverse=True)
        _patron_nombres = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(k) for k in claves) + r")(?!\w)", re.IGNORECASE)


def _enmascarar_nombres(valor: str) -> str:
    if _patron_nombres is None:
        return valor
    return _patron_nombres.sub(lambda m: _nombres.get(m.group(0).lower(), "[autor]"), valor)


def anonimizar_texto(valor: str, ruta: list | None = None) -> str:
    """
    Enmascara datos personales de un texto antes de enviarlo a LangSmith: correos y telefonos pasan a
    `[correo]` / `[telefono]`, y los valores de campos de autor se sustituyen por un seudonimo estable
    (`autor-1a2b3c`, mismo autor -> mismo seudonimo) para poder agrupar sin saber quien es.
    Solo afecta a la traza; la llamada real al modelo y lo guardado en Azure no cambian.
    """
    if ruta and str(ruta[-1]).lower() in _CLAVES_AUTOR:
        return _seudonimo(valor)
    valor = _LINEA_AUTOR.sub(lambda m: m.group(1) + _seudonimo(m.group(2)), valor)
    valor = _enmascarar_nombres(valor)
    return _TELEFONO.sub("[telefono]", _CORREO.sub("[correo]", valor))


def anonimizado_activo() -> bool:
    return (os.getenv("LANGSMITH_ANONIMIZAR") or "true").strip().lower() not in _VALORES_FALSOS


def _instalar_anonimizador() -> None:
    """Crea el cliente compartido de LangSmith con anonimizador, antes de la primera traza."""
    from langsmith.anonymizer import create_anonymizer
    from langsmith.run_trees import get_cached_client

    get_cached_client(anonymizer=create_anonymizer(anonimizar_texto))


def config_traza(canal: str, periodo: str | None = None, run_id=None, autores=None, **extra) -> dict:
    """
    Config de `grafo.invoke(...)` con tags y metadata para filtrar y agrupar en LangSmith
    (canal, periodo, proveedor y modelo, version del prompt). Es inocua con el trazado apagado.
    `autores`: nombres del lote, que se enmascaran tambien dentro de los textos generados.
    """
    registrar_autores(autores)
    from src.graph.llm_provider import nombre_modelo_activo
    from src.prompts.canal_prompts import PROMPT_VERSION

    metadata = {
        "canal": canal,
        "periodo_referencia": periodo,
        "prompt_version": PROMPT_VERSION,
        "llm_provider": (os.getenv("LLM_PROVIDER") or "").strip().lower() or "por-defecto",
        "modelo": nombre_modelo_activo(),
        **extra,
    }
    config = {
        "tags": [f"canal:{canal}", f"prompt:v{PROMPT_VERSION}"],
        "metadata": {k: v for k, v in metadata.items() if v is not None},
    }
    if run_id is not None:
        config["run_id"] = run_id
    return config


def configurar_langsmith() -> bool:
    """Activa el trazado si fue solicitado y hay clave. Devuelve True si queda activo."""
    if not langsmith_solicitado():
        return False

    try:
        api_key = obtener_secreto("LANGSMITH_API_KEY")
    except Exception:
        # Key Vault no disponible (p. ej. sin sesion de Azure en local): se prueba la variable de entorno.
        api_key = os.getenv("LANGSMITH_API_KEY")
    if not api_key:
        os.environ["LANGSMITH_TRACING"] = "false"
        return False

    os.environ["LANGSMITH_API_KEY"] = api_key
    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ.setdefault("LANGSMITH_PROJECT", PROYECTO_POR_DEFECTO)
    if anonimizado_activo():
        try:
            _instalar_anonimizador()
        except Exception:  # noqa: BLE001
            # Sin anonimizador no se envian contenidos: es mas seguro apagar el trazado que mandarlos en claro.
            os.environ["LANGSMITH_TRACING"] = "false"
            return False
    return True


def registrar_decision_langsmith(run_id, decision: str, revisor: str | None = None,
                                 comentarios: str | None = None) -> dict:
    """
    Registra en LangSmith la decision humana (aprobado/rechazado) sobre la traza que genero el paquete:
    la guarda como feedback `decision_humana` (1 = aprobado, 0 = rechazado) y envia la traza a la cola de
    anotacion `communitylab-revision-hitl` (si existe; se crea con scripts/langsmith_configurar.py).
    Nunca lanza: un fallo de LangSmith no debe impedir guardar la decision en Azure.
    """
    if not run_id or not langsmith_solicitado():
        return {"status": "omitido"}
    try:
        from langsmith import Client

        cliente = Client()
        proyecto = os.getenv("LANGSMITH_PROJECT") or PROYECTO_POR_DEFECTO
        cliente.create_feedback(
            run_id,
            session_id=cliente.read_project(project_name=proyecto).id,
            key=CLAVE_FEEDBACK_DECISION,
            score=1 if decision == "aprobado" else 0,
            value=decision,
            comment=(comentarios or "")[:500] or None,
            source_info={"revisor": revisor or "desconocido"},
        )
        en_cola = False
        for cola in cliente.list_annotation_queues(name=COLA_REVISION):
            cliente.add_runs_to_annotation_queue(cola.id, run_ids=[run_id])
            en_cola = True
            break
        return {"status": "registrado", "en_cola": en_cola}
    except Exception as error:  # noqa: BLE001
        return {"status": "error", "detalle": f"{type(error).__name__}: {str(error)[:200]}"}
