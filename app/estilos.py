"""
Identidad visual del panel CommunityLab: logo, paleta y componentes HTML/CSS reutilizables.
"""
from __future__ import annotations

import base64
from html import escape
from pathlib import Path

import streamlit as st

ASSETS = Path(__file__).resolve().parent / "assets"
RUTA_LOGO = ASSETS / "logo.svg"

CSS = """
<style>
:root {
  --cl-navy: #0B1F3A;
  --cl-navy-2: #12305A;
  --cl-teal: #2DD4BF;
  --cl-blue: #3B82F6;
  --cl-ink: #0F172A;
  --cl-muted: #64748B;
  --cl-line: #E2E8F0;
  --cl-bg-soft: #F1F5F9;
}
#MainMenu, footer { visibility: hidden; }
.block-container { padding-top: 1.6rem; padding-bottom: 3rem; max-width: 1300px; }
html, body, [class*="css"] { font-family: "Inter", "Segoe UI", system-ui, sans-serif; }

/* Cabecera */
.cl-hero {
  display: flex; align-items: center; gap: 1.1rem;
  background: linear-gradient(120deg, var(--cl-navy) 0%, var(--cl-navy-2) 60%, #1D4ED8 130%);
  border-radius: 18px; padding: 1.35rem 1.7rem; margin-bottom: 1.2rem;
  box-shadow: 0 10px 30px rgba(11, 31, 58, .25);
}
.cl-hero img { width: 62px; height: 62px; border-radius: 16px; }
.cl-hero h1 { margin: 0; color: #fff; font-size: 1.65rem; font-weight: 800; letter-spacing: -.02em; }
.cl-hero p { margin: .15rem 0 0; color: #BFD3F2; font-size: .95rem; }
.cl-hero .cl-chip {
  margin-left: auto; background: rgba(45, 212, 191, .15); color: var(--cl-teal);
  border: 1px solid rgba(45, 212, 191, .45); padding: .3rem .8rem; border-radius: 999px;
  font-size: .78rem; font-weight: 600; white-space: nowrap;
}

/* Pasos del flujo */
.cl-steps { display: flex; gap: .6rem; margin: .2rem 0 1.2rem; flex-wrap: wrap; }
.cl-step {
  flex: 1; min-width: 150px; padding: .65rem .9rem; border-radius: 12px;
  border: 1px solid var(--cl-line); background: #fff; color: var(--cl-muted);
  font-size: .85rem; font-weight: 600;
}
.cl-step b { display: inline-flex; width: 1.5rem; height: 1.5rem; align-items: center; justify-content: center;
  border-radius: 50%; background: var(--cl-bg-soft); margin-right: .5rem; font-size: .8rem; }
.cl-step.on { border-color: var(--cl-blue); color: var(--cl-navy); background: #EFF6FF; }
.cl-step.on b { background: var(--cl-blue); color: #fff; }
.cl-step.done { border-color: #86EFAC; color: #166534; background: #F0FDF4; }
.cl-step.done b { background: #22C55E; color: #fff; }
.cl-step.bad { border-color: #FCA5A5; color: #991B1B; background: #FEF2F2; }
.cl-step.bad b { background: #EF4444; color: #fff; }

/* Tarjetas de metricas */
.cl-kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: .9rem; margin: .4rem 0 1rem; }
.cl-kpi {
  background: #fff; border: 1px solid var(--cl-line); border-radius: 14px; padding: 1rem 1.15rem;
  box-shadow: 0 1px 2px rgba(15, 23, 42, .04); border-top: 4px solid var(--cl-blue);
}
.cl-kpi.ok { border-top-color: #22C55E; }
.cl-kpi.warn { border-top-color: #F59E0B; }
.cl-kpi.bad { border-top-color: #EF4444; }
.cl-kpi.teal { border-top-color: var(--cl-teal); }
.cl-kpi span { display: block; color: var(--cl-muted); font-size: .78rem; font-weight: 600;
  text-transform: uppercase; letter-spacing: .05em; }
.cl-kpi strong { display: block; color: var(--cl-ink); font-size: 1.7rem; font-weight: 800; margin-top: .15rem; }

/* Insignias de estado */
.cl-badge { display: inline-block; padding: .25rem .8rem; border-radius: 999px; font-size: .8rem; font-weight: 700; }
.cl-badge.pendiente { background: #FEF3C7; color: #92400E; }
.cl-badge.aprobado { background: #DCFCE7; color: #166534; }
.cl-badge.rechazado { background: #FEE2E2; color: #991B1B; }

/* Secciones */
.cl-seccion { font-size: 1.15rem; font-weight: 800; color: var(--cl-navy); margin: 1.2rem 0 .5rem; }
.cl-nota { color: var(--cl-muted); font-size: .85rem; }

/* Botones */
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {
  border-radius: 10px; font-weight: 700; transition: transform .08s ease, box-shadow .15s ease;
}
.stButton > button:hover, .stFormSubmitButton > button:hover { transform: translateY(-1px); box-shadow: 0 6px 16px rgba(59, 130, 246, .25); }
button[kind="primary"], button[data-testid="stBaseButton-primary"], button[data-testid="stBaseButton-primaryFormSubmit"] {
  background: linear-gradient(120deg, #2563EB, #0EA5E9); border: 0; color: #fff;
}

/* Pestañas */
.stTabs [data-baseweb="tab-list"] { gap: .4rem; }
.stTabs [data-baseweb="tab"] { border-radius: 10px 10px 0 0; padding: .55rem 1rem; font-weight: 700; }

/* Barra lateral */
section[data-testid="stSidebar"] { background: #0B1F3A; }
section[data-testid="stSidebar"] * { color: #E2E8F0; }
section[data-testid="stSidebar"] h1, section[data-testid="stSidebar"] h2, section[data-testid="stSidebar"] h3 { color: #fff; }
section[data-testid="stSidebar"] label, section[data-testid="stSidebar"] p,
section[data-testid="stSidebar"] small, section[data-testid="stSidebar"] [data-testid="stWidgetLabel"] * { color: #E2E8F0 !important; }
section[data-testid="stSidebar"] [data-testid="stCaptionContainer"] * { color: #94A3B8 !important; }
section[data-testid="stSidebar"] hr { border-color: rgba(148, 163, 184, .25); }
/* Entradas de texto y selectores: fondo blanco, texto oscuro */
section[data-testid="stSidebar"] input, section[data-testid="stSidebar"] textarea { color: #0F172A !important; background: #FFFFFF !important; -webkit-text-fill-color: #0F172A; }
section[data-testid="stSidebar"] input::placeholder { color: #64748B !important; -webkit-text-fill-color: #64748B; }
section[data-testid="stSidebar"] [data-baseweb="select"] > div { background: #FFFFFF !important; }
section[data-testid="stSidebar"] [data-baseweb="select"] *, section[data-testid="stSidebar"] [data-baseweb="select"] svg { color: #0F172A !important; fill: #0F172A !important; }
/* Botones: fondo azul translucido con texto blanco legible */
section[data-testid="stSidebar"] .stButton > button {
  width: 100%; background: #1D4ED8 !important; border: 1px solid #60A5FA !important; color: #FFFFFF !important;
}
section[data-testid="stSidebar"] .stButton > button * { color: #FFFFFF !important; font-weight: 700; }
section[data-testid="stSidebar"] .stButton > button:hover { background: #2563EB !important; border-color: #93C5FD !important; }
/* Zona de carga de archivos: oscura con texto claro */
section[data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"] {
  background: #12305A !important; border: 1.5px dashed #60A5FA !important; border-radius: 12px;
}
section[data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"] *,
section[data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"] small { color: #E2E8F0 !important; }
section[data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"] button {
  background: #1D4ED8 !important; border: 1px solid #60A5FA !important; color: #FFFFFF !important;
}
section[data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"] button * { color: #FFFFFF !important; }
section[data-testid="stSidebar"] [data-testid="stFileUploaderFile"] * { color: #E2E8F0 !important; }
section[data-testid="stSidebar"] [data-testid="stSidebarCollapseButton"] * { color: #FFFFFF !important; }

/* Login */
.cl-login { text-align: center; margin: 2.5rem auto 1.2rem; max-width: 420px; }
.cl-login img { width: 84px; height: 84px; border-radius: 22px; box-shadow: 0 10px 28px rgba(11, 31, 58, .3); }
.cl-login h1 { margin: 1rem 0 .1rem; color: var(--cl-navy); font-size: 1.9rem; font-weight: 800; letter-spacing: -.02em; }
.cl-login p { color: var(--cl-muted); margin: 0; }
.cl-pie { text-align: center; color: var(--cl-muted); font-size: .78rem; margin-top: 2rem; }
</style>
"""


def logo_data_uri() -> str:
    datos = base64.b64encode(RUTA_LOGO.read_bytes()).decode()
    return f"data:image/svg+xml;base64,{datos}"


def aplicar_estilos() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def cabecera(subtitulo: str, etiqueta: str = "Azure + LangGraph") -> None:
    st.markdown(
        f'<div class="cl-hero"><img src="{logo_data_uri()}" alt="CommunityLab"/>'
        f'<div><h1>CommunityLab</h1><p>{escape(subtitulo)}</p></div>'
        f'<span class="cl-chip">{escape(etiqueta)}</span></div>',
        unsafe_allow_html=True,
    )


def cabecera_login() -> None:
    st.markdown(
        f'<div class="cl-login"><img src="{logo_data_uri()}" alt="CommunityLab"/>'
        '<h1>CommunityLab</h1><p>Panel de curaduría humana · acceso restringido</p></div>',
        unsafe_allow_html=True,
    )


def pie() -> None:
    st.markdown('<div class="cl-pie">CommunityLab · Microsoft Azure · Container Apps · Key Vault · Blob Storage · PostgreSQL</div>',
                unsafe_allow_html=True)


def pasos(paso_actual: int, resultado_final: str | None = None) -> None:
    """paso_actual: 1 cargar, 2 procesar, 3 revisar, 4 decidido.

    resultado_final (solo con paso 4): 'ok' deja el paso 4 en verde (aprobado y guardado en Azure),
    'error' lo deja en rojo (rechazado o fallo al guardar).
    """
    nombres = ["Cargar lote", "Procesar con IA", "Revisión humana", "Publicado en Azure"]
    html = ""
    for i, nombre in enumerate(nombres, start=1):
        if i == 4 and paso_actual == 4 and resultado_final == "ok":
            clase, marca = "done", "✓"
        elif i == 4 and paso_actual == 4 and resultado_final == "error":
            clase, marca = "bad", "✗"
        else:
            clase = "done" if i < paso_actual else ("on" if i == paso_actual else "")
            marca = "✓" if i < paso_actual else str(i)
        html += f'<div class="cl-step {clase}"><b>{marca}</b>{escape(nombre)}</div>'
    st.markdown(f'<div class="cl-steps">{html}</div>', unsafe_allow_html=True)


def tarjetas(items: list[tuple[str, object, str]]) -> None:
    """items: (etiqueta, valor, variante: '', ok, warn, bad, teal)."""
    html = "".join(
        f'<div class="cl-kpi {variante}"><span>{escape(str(etiqueta))}</span><strong>{escape(str(valor))}</strong></div>'
        for etiqueta, valor, variante in items
    )
    st.markdown(f'<div class="cl-kpis">{html}</div>', unsafe_allow_html=True)


def insignia(estado: str) -> str:
    return f'<span class="cl-badge {escape(estado)}">{escape(estado.upper())}</span>'


def seccion(titulo: str) -> None:
    st.markdown(f'<div class="cl-seccion">{escape(titulo)}</div>', unsafe_allow_html=True)
