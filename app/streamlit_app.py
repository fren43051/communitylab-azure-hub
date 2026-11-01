"""
Panel de curaduria CommunityLab (Streamlit).
Acceso con usuario y clave (ver app/auth.py). Permite cargar un lote de interacciones,
ver los registros aislados por validacion, el analisis, los activos generados (con
trazabilidad source_ids), y aplicar el control de revision humana (aprobar/rechazar
con comentarios) antes de publicar.
"""
import sys
from pathlib import Path

# Asegurar que la raiz del proyecto este en sys.path al ejecutar via streamlit run
RAIZ_PROYECTO = Path(__file__).resolve().parent.parent
if str(RAIZ_PROYECTO) not in sys.path:
    sys.path.insert(0, str(RAIZ_PROYECTO))

import json
import uuid

import streamlit as st

from app import auth, estilos
from src.config.observabilidad import config_traza, registrar_decision_langsmith
from src.ingestion.adaptador import adaptar_payload, normalizar_entrada
from src.ingestion.loader import cargar_json
from src.ingestion.models import LoteInteraccionesCrudo
from src.ingestion.validador import validar_lote_crudo
from src.graph.build_graph import construir_grafo
from src.graph.foundry_agent import FoundryAgentClient, limpiar_citas, mensaje_con_contexto, nombre_agente_panel
from src.integraciones.n8n import resultado_desde_paquete
from src.knowledge.base_conocimiento import compartir_lote
from src.storage.azure_storage import leer_paquete_de_storage, listar_borradores
from src.storage.revision import (
    aplicar_decision_revision, persistir_decision_en_storage, registrar_aprendizaje,
)

st.set_page_config(
    page_title="CommunityLab · Panel de curaduría",
    page_icon="🚀",
    layout="wide",
)
estilos.aplicar_estilos()


# ------------------------------------------------------------------ login
def _pantalla_login() -> None:
    estilos.cabecera_login()
    _, centro, _ = st.columns([1, 1.2, 1])
    with centro:
        with st.form("login", clear_on_submit=False):
            usuario = st.text_input("Usuario", placeholder="usuario")
            clave = st.text_input("Clave", type="password", placeholder="••••••••")
            enviar = st.form_submit_button("Entrar", type="primary", use_container_width=True)
        if enviar:
            ok, mensaje = auth.verificar(usuario, clave)
            if ok:
                st.session_state["autenticado"] = True
                st.session_state["usuario"] = (usuario or "").strip() or "curador"
                st.rerun()
            else:
                st.error(mensaje)
        estilos.pie()


if not auth.autenticacion_desactivada() and not st.session_state.get("autenticado"):
    _pantalla_login()
    st.stop()

# ------------------------------------------------------------------ barra lateral
DEMOS = {
    "Ejemplo completo": "interacciones_ejemplo.json",
    "01 — Contratación": "demo_01_contratacion.json",
    "02 — FAQ LangGraph": "demo_02_faq_langgraph.json",
    "03 — Mixto e inválido": "demo_03_mixto_invalido.json",
}

with st.sidebar:
    st.markdown(
        f'<img src="{estilos.logo_data_uri()}" width="56" style="border-radius:14px"/>',
        unsafe_allow_html=True,
    )
    st.markdown("### CommunityLab")
    st.caption(f"Sesión: **{st.session_state.get('usuario', 'local')}**")
    if st.session_state.get("autenticado") and st.button("Cerrar sesión"):
        for clave_estado in list(st.session_state.keys()):
            del st.session_state[clave_estado]
        st.rerun()

    st.divider()
    st.markdown("#### 1 · Carga manual")
    st.caption("Para demos y pruebas puntuales. La entrada automática la hace n8n.")
    archivo = st.file_uploader("Archivo JSON", type=["json"])
    demo_seleccionado = st.selectbox("Demo del jurado", list(DEMOS))
    cargar_demo = st.button("Cargar demo")

    st.divider()
    st.markdown("#### 2 · Bandeja de revisión")
    st.caption("Borradores que n8n y la API procesaron solos y dejaron en Azure, pendientes de decisión humana.")
    buscar_borradores = st.button("📥 Buscar borradores en Azure", use_container_width=True)
    cargar_borrador = False
    ruta_borrador = None
    borradores_disponibles = st.session_state.get("borradores", [])
    if borradores_disponibles:
        etiquetas_borradores = {
            b["ruta"]: f"{b['periodo']} · {b['fecha']:%d/%m %H:%M} · {b['estado']}"
            for b in borradores_disponibles
        }
        ruta_borrador = st.selectbox("Borradores", list(etiquetas_borradores), format_func=etiquetas_borradores.get)
        cargar_borrador = st.button("Cargar para revisión", type="primary", use_container_width=True)
    if st.session_state.get("borradores_msg"):
        st.caption(st.session_state["borradores_msg"])

    st.divider()
    st.markdown("#### Identidad del curador")
    nombre_revisor = st.text_input(
        "Tu nombre o alias",
        value=st.session_state.get("usuario", "") if st.session_state.get("autenticado") else "",
        placeholder="ej. nelson.reyes",
    )


def _limpiar_resultado() -> None:
    st.session_state.pop("resultado", None)
    st.session_state.pop("decision_aplicada", None)
    st.session_state.pop("aviso_n8n", None)
    for clave in ("titulo_li", "copy_li", "titular_nl", "resumen_nl", "tema_faq", "origen_faq", "compartido_agente"):
        st.session_state.pop(clave, None)


# Streamlit re-ejecuta el script en cada clic: el lote cargado debe guardarse en
# session_state, o desaparece (junto con el boton Procesar) al pulsar cualquier boton.
if archivo is not None:
    firma_archivo = f"{archivo.name}:{archivo.size}"
    if st.session_state.get("firma_archivo") != firma_archivo:
        try:
            crudo = LoteInteraccionesCrudo.model_validate(
                adaptar_payload(normalizar_entrada(json.load(archivo)))
            )
            st.session_state["lote"] = validar_lote_crudo(crudo)
            st.session_state["firma_archivo"] = firma_archivo
            _limpiar_resultado()
        except Exception as exc:
            st.sidebar.error(f"No se pudo leer el archivo JSON: {exc}")
else:
    st.session_state.pop("firma_archivo", None)

if cargar_demo:
    try:
        ruta_demo = RAIZ_PROYECTO / "data" / DEMOS[demo_seleccionado]
        st.session_state["lote"] = cargar_json(str(ruta_demo))
        _limpiar_resultado()
    except Exception as exc:
        st.sidebar.error(f"No se pudo cargar la demo: {exc}")

if buscar_borradores:
    with st.spinner("Buscando borradores en Azure Blob Storage..."):
        lista_borradores, error_borradores = listar_borradores()
    st.session_state["borradores"] = lista_borradores
    if error_borradores:
        st.session_state["borradores_msg"] = f"⚠️ No se pudo leer Azure: {error_borradores}"
    elif not lista_borradores:
        st.session_state["borradores_msg"] = "No hay borradores guardados todavía."
    else:
        st.session_state["borradores_msg"] = f"{len(lista_borradores)} borrador(es) encontrados."
    st.rerun()

if cargar_borrador and ruta_borrador:
    try:
        with st.spinner("Descargando el borrador..."):
            paquete_recibido = leer_paquete_de_storage(ruta_borrador)
        periodo_recibido = next(b["periodo"] for b in borradores_disponibles if b["ruta"] == ruta_borrador)
        _limpiar_resultado()
        st.session_state["resultado"] = resultado_desde_paquete(paquete_recibido, periodo_recibido)
        st.session_state["aviso_n8n"] = f"Borrador «{periodo_recibido}» recibido desde Azure. Revísalo y decide abajo."
        st.rerun()
    except Exception as exc:
        st.sidebar.error(f"No se pudo cargar el borrador: {exc}")

lote_validado, rechazados = st.session_state.get("lote", (None, []))
resultado_actual = st.session_state.get("resultado")
decidido = "decision_aplicada" in st.session_state

# ------------------------------------------------------------------ cabecera y pasos
estilos.cabecera("Motor inteligente de transformación y distribución para comunidades digitales")
paso = 4 if decidido else 3 if resultado_actual else 2 if lote_validado else 1
resultado_final = None
if decidido:
    _decision, _storage = st.session_state["decision_aplicada"]
    guardado_ok = _decision == "aprobado" and (_storage or {}).get("status") == "guardado_con_exito"
    resultado_final = "ok" if guardado_ok else "error"
estilos.pasos(paso, resultado_final)
if st.session_state.get("aviso_n8n"):
    st.success(st.session_state["aviso_n8n"])

if lote_validado is None:
    st.info(
        "Revisa lo que n8n ya procesó con **Buscar borradores en Azure**, o sube un archivo JSON / pulsa "
        "**Cargar demo** en la barra lateral para una carga manual."
    )

# ------------------------------------------------------------------ lote cargado
if lote_validado:
    estilos.seccion(f"Lote · {lote_validado.origen_comunidad} — {lote_validado.periodo_referencia}")
    estilos.tarjetas([
        ("Interacciones válidas", len(lote_validado.interacciones), "ok"),
        ("Aisladas por validación", len(rechazados), "warn" if rechazados else ""),
        ("Comunidad", lote_validado.origen_comunidad, "teal"),
        ("Periodo", lote_validado.periodo_referencia, ""),
    ])

    if rechazados:
        with st.expander(f"⚠️ {len(rechazados)} registro(s) aislado(s) por validación", expanded=False):
            st.dataframe(rechazados, use_container_width=True)

    with st.expander("Ver interacciones del lote", expanded=resultado_actual is None):
        st.dataframe([i.model_dump() for i in lote_validado.interacciones], use_container_width=True)

    sin_validas = not lote_validado.interacciones
    if sin_validas:
        st.warning(
            "Ninguna interacción del archivo pasó la validación (por ejemplo, texto vacío o campos no "
            "reconocidos). Revisa el detalle de «registros aislados» arriba y sube un archivo con los "
            "campos `autor`/`texto` (o `authorName`/`comment`)."
        )

    procesar = st.button(
        "⚡ Procesar y generar activos", type="primary", use_container_width=True, disabled=sin_validas,
    )

    if procesar:
        try:
            with st.status("Procesando el lote...", expanded=True) as progreso:
                st.write("🔎 Analizando interacciones y generando activos (FAQ con el agente de Claude)...")
                grafo = construir_grafo()
                estado_inicial = {
                    "lote": lote_validado, "rechazados": rechazados, "analisis": [],
                    "activos_generados": [], "paquete_final": None, "storage_resultado": None,
                    "curador": nombre_revisor or st.session_state.get("usuario"),
                }
                run_id_traza = uuid.uuid4()
                resultado = grafo.invoke(estado_inicial, config=config_traza(
                    "panel", lote_validado.periodo_referencia, run_id=run_id_traza,
                    autores=[i.autor for i in lote_validado.interacciones],
                ))
                st.session_state["run_id_traza"] = run_id_traza
                st.write("🤝 Compartiendo con el agente · enriqueciendo su base de conocimientos...")
                compartido = compartir_lote(resultado.get("analisis", []), lote_validado.periodo_referencia)
                progreso.update(label="Lote procesado y compartido con el agente", state="complete", expanded=False)
            _limpiar_resultado()
            st.session_state["resultado"] = resultado
            st.session_state["compartido_agente"] = compartido
            st.rerun()
        except Exception as exc:
            st.error(f"Error al procesar el lote: {exc}")

# ------------------------------------------------------------------ resultado
if "resultado" in st.session_state:
    resultado = st.session_state["resultado"]
    paquete = resultado["paquete_final"]
    resumen = paquete.resumen_comunidad
    meta = paquete.metadatos_ejecucion

    st.success("Procesamiento completado")
    compartido = st.session_state.get("compartido_agente")
    if compartido:
        if compartido.get("status") == "indexado":
            st.caption(
                f"🤝 Compartido con el agente: {compartido.get('documentos', 0)} fragmento(s) del lote "
                "enriquecen su base de conocimientos."
            )
        elif compartido.get("status") == "error":
            st.warning(
                "No se pudo compartir el lote con el agente (revisa permisos en Azure). "
                f"El procesamiento sí terminó. Detalle: {compartido.get('detalle')}"
            )
        else:
            st.caption(f"🤝 No se compartió con el agente: {compartido.get('detalle')}.")
    estilos.tarjetas([
        ("Procesadas", resumen.total_interacciones_procesadas, ""),
        ("Válidas", resumen.registros_validos, "ok"),
        ("Rechazadas", resumen.registros_rechazados, "bad" if resumen.registros_rechazados else ""),
        ("Sentimiento", resumen.sentimiento_predominante, "teal"),
        ("Modelo", meta.modelo if meta else "—", ""),
        ("Latencia", f"{meta.latencia_ms / 1000:.1f} s" if meta else "—", ""),
    ])

    if resumen.temas_principales:
        st.markdown("**Temas principales:** " + " · ".join(f"`{t}`" for t in resumen.temas_principales))
    if resumen.alertas_soporte:
        st.warning(f"Alertas de soporte: {', '.join(resumen.alertas_soporte)}")

    tab_activos, tab_analisis, tab_storage = st.tabs(["✍️ Activos generados", "🔎 Análisis por interacción", "☁️ Almacenamiento Azure"])

    with tab_activos:
        activos = paquete.activos_distribucion_generados
        if not (activos.post_linkedin or activos.destaque_newsletter_semanal or activos.sugerencia_contenido_faq):
            st.info("Este lote no generó activos publicables.")

        if activos.post_linkedin:
            with st.expander("📱 Post LinkedIn", expanded=True):
                post = activos.post_linkedin
                st.session_state.setdefault("titulo_li", post.titulo)
                st.session_state.setdefault("copy_li", post.cuerpo)
                st.text_input("Título", key="titulo_li")
                st.text_area("Copy", height=170, key="copy_li")
                post.titulo = st.session_state["titulo_li"]
                post.cuerpo = st.session_state["copy_li"]
                st.caption(f"Engagement potencial: **{post.potencial_engagement}** · Fuente: {post.source_ids}")

        if activos.destaque_newsletter_semanal:
            with st.expander("📰 Newsletter semanal", expanded=True):
                nl = activos.destaque_newsletter_semanal
                st.session_state.setdefault("titular_nl", nl.titular)
                st.session_state.setdefault("resumen_nl", nl.resumen)
                st.text_input("Titular", key="titular_nl")
                st.text_area("Resumen", height=110, key="resumen_nl")
                nl.titular = st.session_state["titular_nl"]
                nl.resumen = st.session_state["resumen_nl"]
                st.caption(f"Fuente: {nl.source_ids}")

        if activos.sugerencia_contenido_faq:
            with st.expander("❓ Sugerencia FAQ", expanded=True):
                faq = activos.sugerencia_contenido_faq
                st.session_state.setdefault("tema_faq", faq.tema)
                st.session_state.setdefault("origen_faq", faq.origen)
                st.text_input("Tema", key="tema_faq")
                st.text_area("Origen", key="origen_faq")
                faq.tema = st.session_state["tema_faq"]
                faq.origen = st.session_state["origen_faq"]
                st.caption(f"Fuente: {faq.source_ids}")

    with tab_analisis:
        filas = []
        for a in resultado.get("analisis", []):
            filas.append({
                "id": a.id, "autor": a.autor, "canal": a.canal, "sentimiento": a.sentimiento,
                "categoría": a.categoria_accion, "relevancia (0-6)": a.puntuacion_relevancia.total,
                "soporte": "Sí" if a.requiere_soporte else "No", "temas": ", ".join(a.temas),
                "motivo": a.motivo_seleccion,
            })
        if filas:
            st.dataframe(filas, use_container_width=True, hide_index=True)
        else:
            st.info(
                "Este paquete no incluye el análisis por interacción. Los borradores generados antes de esta "
                "versión solo guardaban el resumen; vuelve a procesar el lote para ver el detalle."
            )

    with tab_storage:
        st.json(resultado["storage_resultado"])

    st.download_button(
        "⬇️ Descargar paquete (JSON)",
        data=paquete.model_dump_json(indent=2),
        file_name=f"paquete_{lote_validado.periodo_referencia if lote_validado else 'lote'}.json",
        mime="application/json",
    )

    # ------------------------------------------------------------- revision humana
    estilos.seccion("🧑‍⚖️ Control de revisión humana")

    rc = paquete.control_revision_humana
    st.markdown(
        f"{estilos.insignia(rc.estado_decision)} &nbsp; **Revisión N°** {rc.numero_revision}",
        unsafe_allow_html=True,
    )
    if rc.revisor:
        st.caption(f"Última decisión por: {rc.revisor} — {rc.fecha_decision}")
    if rc.comentarios:
        st.caption(f"Comentarios previos: {rc.comentarios}")

    comentarios_revision = st.text_area(
        "Comentarios de revisión (motivo obligatorio al rechazar)",
        key="comentarios_revision",
        placeholder="Describe los cambios o el motivo de rechazo",
    )

    col_aprobar, col_rechazar = st.columns(2)

    with col_aprobar:
        if st.button("✅ Aprobar y guardar versión final", type="primary", use_container_width=True):
            if not nombre_revisor:
                st.error("Ingresa tu nombre o alias en la barra lateral antes de decidir.")
            else:
                paquete_actualizado = aplicar_decision_revision(
                    paquete, estado_decision="aprobado",
                    revisor=nombre_revisor, comentarios=comentarios_revision or None,
                )
                resultado_storage = persistir_decision_en_storage(
                    paquete_actualizado,
                    periodo_referencia=st.session_state["resultado"]["lote"].periodo_referencia,
                    sufijo="aprobado",
                )
                st.session_state["resultado"]["paquete_final"] = paquete_actualizado
                st.session_state["resultado"]["storage_resultado"] = resultado_storage
                with st.spinner("Enseñando al agente lo aprobado..."):
                    st.session_state["aprendizaje"] = registrar_aprendizaje(
                        paquete_actualizado, st.session_state["resultado"]["lote"].periodo_referencia,
                        "aprobado", nombre_revisor, comentarios_revision or None,
                    )
                registrar_decision_langsmith(
                    st.session_state.get("run_id_traza"), "aprobado", nombre_revisor, comentarios_revision or None,
                )
                st.session_state["decision_aplicada"] = ("aprobado", resultado_storage)
                st.rerun()

    with col_rechazar:
        if st.button("❌ Rechazar", use_container_width=True):
            if not nombre_revisor:
                st.error("Ingresa tu nombre o alias en la barra lateral antes de decidir.")
            elif not (comentarios_revision or "").strip():
                st.error("El rechazo requiere un motivo en los comentarios de revisión.")
            else:
                paquete_actualizado = aplicar_decision_revision(
                    paquete, estado_decision="rechazado",
                    revisor=nombre_revisor, comentarios=comentarios_revision or None,
                )
                resultado_storage = persistir_decision_en_storage(
                    paquete_actualizado,
                    periodo_referencia=st.session_state["resultado"]["lote"].periodo_referencia,
                    sufijo="rechazado",
                )
                st.session_state["resultado"]["paquete_final"] = paquete_actualizado
                st.session_state["resultado"]["storage_resultado"] = resultado_storage
                with st.spinner("Guardando el motivo en la memoria del agente..."):
                    st.session_state["aprendizaje"] = registrar_aprendizaje(
                        paquete_actualizado, st.session_state["resultado"]["lote"].periodo_referencia,
                        "rechazado", nombre_revisor, comentarios_revision or None,
                    )
                registrar_decision_langsmith(
                    st.session_state.get("run_id_traza"), "rechazado", nombre_revisor, comentarios_revision or None,
                )
                st.session_state["decision_aplicada"] = ("rechazado", resultado_storage)
                st.rerun()

    if "decision_aplicada" in st.session_state:
        decision, resultado_storage = st.session_state["decision_aplicada"]
        if decision == "aprobado" and resultado_storage.get("status") != "guardado_con_exito":
            st.error(f"El paquete se aprobó, pero NO se pudo guardar en Azure Blob Storage: {resultado_storage.get('detalle_error')}")
        elif decision == "aprobado":
            st.success(f"Paquete aprobado por {nombre_revisor} y republicado en Azure Blob Storage.")
        else:
            st.error(f"Paquete rechazado por {nombre_revisor}. Vuelve a generar los activos si es necesario.")
        st.json(resultado_storage)
        aprendizaje = st.session_state.get("aprendizaje")
        if aprendizaje:
            kb, mem = aprendizaje["base_conocimiento"], aprendizaje["memoria"]
            st.caption(
                f"🧠 Aprendizaje del agente · Base de conocimiento: **{kb.get('status')}** "
                f"({kb.get('documentos', 0)} doc.) · Memoria: **{mem.get('status')}**"
            )
            n8n_res = aprendizaje.get("n8n", {})
            if n8n_res.get("status") == "enviado":
                st.caption("🔗 n8n recibió la decisión (callback enviado).")
            elif n8n_res.get("status") == "error":
                st.warning(f"No se pudo avisar a n8n: {n8n_res.get('detalle')}. La decisión sí quedó guardada.")
            if kb.get("status") == "error" or mem.get("status") == "error":
                st.warning("El agente no pudo aprender esta decisión (revisa permisos en Azure). La decisión sí quedó guardada.")


# ------------------------------------------------------------------ asistente (agente de Foundry)
def _preguntar_al_agente(mensaje: str) -> str:
    curador = nombre_revisor or st.session_state.get("usuario")
    conversacion = st.session_state.get("agente_conversacion")
    # El agente de Claude solo trae instrucciones genericas: en el primer turno se le dan las del proyecto,
    # y en cada turno la base de conocimiento y la memoria del curador.
    consulta = mensaje_con_contexto(mensaje, curador, con_instrucciones=conversacion is None)
    with FoundryAgentClient(agent_name=nombre_agente_panel()) as cliente:
        cliente.conversacion_id = conversacion
        texto = cliente.preguntar(consulta)
        st.session_state["agente_conversacion"] = cliente.conversacion_id
    return limpiar_citas(texto)


def _enviar_al_agente(mensaje: str, visible: str | None = None) -> None:
    historial = st.session_state.setdefault("chat_agente", [])
    historial.append(("user", visible or mensaje))
    try:
        with st.spinner("El agente está consultando su base de conocimiento y su memoria..."):
            historial.append(("assistant", _preguntar_al_agente(mensaje)))
    except Exception as exc:
        historial.append(("assistant", f"⚠️ No pude consultar al agente: {exc}"))


estilos.seccion("💬 Asistente de curaduría (agente de Foundry · Claude Sonnet 5)")
st.caption(
    "Usa el agente de Claude de Foundry con la base de conocimiento, la memoria del curador, la búsqueda web y el "
    "intérprete de código. Cada pregunta consume créditos de Azure."
)

acciones = {}
if resultado_actual:
    _paquete = st.session_state["resultado"]["paquete_final"]
    _activos = _paquete.activos_distribucion_generados
    if _activos.post_linkedin:
        _post = _activos.post_linkedin
        _texto_post = f"{_post.titulo}\n{_post.cuerpo}"
        acciones["✂️ Reescribir el post más corto"] = (
            f"Reescribe este post de LinkedIn más corto y directo, manteniendo los hechos:\n\n{_texto_post}"
        )
        acciones["🔎 ¿Ya publicamos algo parecido?"] = (
            "Usa tu base de conocimiento: ¿ya publicamos algo parecido a este contenido? "
            f"Responde con lo que encuentres y dime si no hay respaldo.\n\n{_texto_post}"
        )
        acciones["🌐 Verificar datos actuales (web)"] = (
            f"Usa la búsqueda web para verificar los datos mencionados en este post y señala lo que no sea verificable:\n\n{_texto_post}"
        )
    acciones["📊 Temas que se repiten"] = (
        "Usa tu base de conocimiento y tu memoria: ¿qué temas se repiten en lo ya publicado y en las decisiones "
        f"del curador? Sugiere 3 ideas nuevas. Resumen del lote actual: {_paquete.resumen_comunidad.temas_principales}"
    )
else:
    acciones["📚 ¿Qué sabes de la comunidad?"] = (
        "Usa tu base de conocimiento: resume en pocas líneas qué temas y casos aprobados contiene."
    )

columnas_acciones = st.columns(len(acciones))
for columna, (etiqueta, prompt) in zip(columnas_acciones, acciones.items()):
    if columna.button(etiqueta, use_container_width=True):
        _enviar_al_agente(prompt, visible=etiqueta)

for rol, contenido in st.session_state.get("chat_agente", []):
    with st.chat_message(rol):
        st.markdown(contenido)

pregunta = st.chat_input("Pregunta al agente: «¿ya hablamos de LangGraph?», «reescribe con tono más cercano»...")
if pregunta:
    _enviar_al_agente(pregunta)
    st.rerun()

estilos.pie()
