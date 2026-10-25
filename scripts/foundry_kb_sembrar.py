"""
Carga la documentacion del proyecto en la base de conocimiento del agente de Foundry
(indice de Azure AI Search `ks-file-406-index`), dividida en fragmentos por encabezado.

Es idempotente: el id de cada fragmento depende de su contenido, asi que volver a ejecutarlo
no duplica nada.

Uso:
    python scripts/foundry_kb_sembrar.py --dry-run     # solo muestra cuantos fragmentos se subirian
    python scripts/foundry_kb_sembrar.py               # sube README, docs/*.md e instrucciones del agente
"""
import argparse
import hashlib
import os
import re
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from src.knowledge.base_conocimiento import indexar_documentos  # noqa: E402

ARCHIVOS = [
    "README.md",
    "docs/ARQUITECTURA.md",
    "docs/CONTRIBUTING.md",
    "docs/INTEGRACION_WEBHOOK_N8N_LINKEDIN.md",
    "src/prompts/foundry_agent_instructions.md",
]
MAX_CARACTERES = 1800


def _fragmentar(texto: str) -> list[tuple[str, str]]:
    """Divide por encabezados (#, ##, ###) y parte las secciones largas por parrafos."""
    secciones: list[tuple[str, list[str]]] = [("Introduccion", [])]
    for linea in texto.splitlines():
        if re.match(r"^#{1,3}\s+\S", linea):
            secciones.append((linea.lstrip("# ").strip(), []))
        else:
            secciones[-1][1].append(linea)

    fragmentos = []
    for titulo, lineas in secciones:
        cuerpo = "\n".join(lineas).strip()
        if len(cuerpo) < 80:
            continue
        actual = ""
        for parrafo in re.split(r"\n\s*\n", cuerpo):
            if actual and len(actual) + len(parrafo) > MAX_CARACTERES:
                fragmentos.append((titulo, actual.strip()))
                actual = ""
            actual += parrafo + "\n\n"
        if actual.strip():
            fragmentos.append((titulo, actual.strip()))
    return fragmentos


def construir_documentos() -> list[dict]:
    documentos = []
    for ruta_rel in ARCHIVOS:
        ruta = os.path.join(RAIZ, *ruta_rel.split("/"))
        if not os.path.exists(ruta):
            print(f"[omitido] {ruta_rel} no existe")
            continue
        with open(ruta, encoding="utf-8") as f:
            texto = f.read()
        for titulo, contenido in _fragmentar(texto):
            snippet = f"[{ruta_rel}] {titulo}\n{contenido}"
            uid = "doc-" + hashlib.sha256(snippet.encode("utf-8")).hexdigest()[:32]
            documentos.append({
                "uid": uid,
                "snippet_parent_id": f"communitylab-docs/{ruta_rel}",
                "snippet": snippet,
                "h1_header": titulo[:200],
                "metadata_storage_path": f"communitylab-docs/{ruta_rel}",
            })
    return documentos


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    documentos = construir_documentos()
    print(f"{len(documentos)} fragmento(s) preparados desde {len(ARCHIVOS)} archivo(s).")
    if args.dry_run:
        return 0
    resultado = indexar_documentos(documentos)
    print(f"Indexados {resultado['documentos']} fragmento(s) en la base de conocimiento.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
