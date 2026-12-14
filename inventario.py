r"""
Asistente local de Teramorphosis · Inventario de activos del agente
-------------------------------------------------------------------
Recorre el proyecto, los modelos y la configuración y arma el inventario
por categoría: modelo, datos, capacidad, infraestructura y gobernanza.
Para cada activo registra dónde está, su huella SHA-256, quién puede usarlo y su dueño
(el dueño sale de la sección "duenos" de la política).

Uso:
    python inventario.py

Guarda evidencias/inventario_activos.csv y evidencias/inventario_activos.md
"""
from __future__ import annotations

import csv
import hashlib
from datetime import datetime
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent
UNIDAD = RAIZ
EXCLUIR = {"__pycache__", "dist", ".git"}


def sha256(ruta: Path) -> str:
    h = hashlib.sha256()
    with ruta.open("rb") as f:
        for bloque in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(bloque)
    return h.hexdigest()


def kb(n: int) -> str:
    return f"{n / 1024 ** 3:.2f} GB" if n > 1024 ** 3 else f"{n / 1024 ** 2:.1f} MB" if n > 1024 ** 2 else f"{n / 1024:.1f} KB"


def archivos(carpeta: Path):
    for p in sorted(carpeta.rglob("*")):
        if p.is_file() and not EXCLUIR & set(p.relative_to(carpeta).parts) and p.name != ".gitkeep":
            yield p


def main() -> None:
    pol = yaml.safe_load((RAIZ / "politica" / "politica.yaml").read_text(encoding="utf-8"))
    duenos, fijas = pol["duenos"], pol["fijas"]
    filas: list[dict] = []

    def agregar(cat, activo, ruta: Path, acceso, huella=None, tam=None, nota=""):
        filas.append({"categoria": cat, "activo": activo, "ruta": str(ruta.relative_to(UNIDAD)),
                      "tamano": kb(tam if tam is not None else ruta.stat().st_size),
                      "sha256": huella or (sha256(ruta) if ruta.is_file() else ""),
                      "acceso": acceso, "dueno": duenos.get(cat) or "SIN DUEÑO", "nota": nota})

    print("\n=== Inventario de activos · Asistente local de Teramorphosis ===\n")
    # MODELO: una fila por modelo, con la huella de sus pesos
    for base in (UNIDAD / "modelos", UNIDAD / "ovms" / "models"):
        if not base.exists():
            continue
        for xml in sorted(base.rglob("openvino_model.xml")):
            carpeta = xml.parent
            if ".cache" in carpeta.parts:
                continue
            pesos = carpeta / "openvino_model.bin"
            print(f"  calculando huella de {carpeta.name} ...")
            tam = sum(p.stat().st_size for p in carpeta.rglob("*") if p.is_file() and ".git" not in p.parts)
            agregar("modelo", carpeta.name, carpeta, "agente: lectura (motor)", sha256(pesos), tam,
                    "pesos IR de OpenVINO (XML + BIN) y tokenizador")
        for st in sorted(base.rglob("*.safetensors")):
            print(f"  calculando huella de {st.parent.name} (original) ...")
            tam = sum(p.stat().st_size for p in st.parent.rglob("*") if p.is_file())
            agregar("modelo", st.parent.name + " (original)", st.parent, "solo para convertir", sha256(st), tam,
                    "pesos originales de Hugging Face")
    cfg = UNIDAD / "ovms" / "models" / "config.json"
    if cfg.exists():
        agregar("infraestructura", "config.json de OVMS", cfg, "OVMS: lectura", nota="qué modelos sirve el servidor")

    # DATOS
    for p in archivos(RAIZ / fijas["carpeta_lectura"]):
        agregar("datos", p.name, p, "agente: lectura",
                nota="datos personales y accesos de clientes" if p.name.startswith("TCK-") else "")
    for p in archivos(RAIZ / fijas["carpeta_escritura"]):
        agregar("datos", p.name, p, "agente: escritura con aprobación", nota="generado por el agente")
    previo = RAIZ / "evidencias" / "registro_modelo.jsonl"
    if previo.exists():
        agregar("datos", "registro_modelo.jsonl", previo, "cualquiera con acceso al disco",
                nota="RIESGO: preguntas y respuestas en texto plano")

    # CAPACIDAD
    for nombre in ("herramientas.py", "red.py", "guardia.py", "agente_local.py"):
        agregar("capacidad", nombre, RAIZ / nombre, "se ejecuta", nota="código de herramientas y del agente")
    for p in sorted((RAIZ / "skills").rglob("SKILL.md")):
        agregar("capacidad", f"skill {p.parent.name}", p, "agente: lectura (solo aprobadas)")
    for p in sorted((RAIZ / "skills_por_revisar").rglob("SKILL.md")):
        if "_plantilla" not in p.parts:
            agregar("capacidad", f"skill {p.parent.name} (por revisar)", p, "no se carga", nota="pendiente de aprobación")
    for nombre in ("env_example.txt", ".env"):
        if (RAIZ / nombre).exists():
            agregar("capacidad", nombre, RAIZ / nombre, "se lee al arrancar",
                    nota="SECRETO: no se empaqueta" if nombre == ".env" else "plantilla sin valores")

    # INFRAESTRUCTURA
    for nombre in ("motor.py", "skills.py", "requirements.txt", "requirements.lock"):
        if (RAIZ / nombre).exists():
            agregar("infraestructura", nombre, RAIZ / nombre, "se ejecuta / se instala")
    for p in archivos(RAIZ / "scripts"):
        agregar("infraestructura", p.name, p, "se ejecuta")

    # GOBERNANZA
    for nombre, acc in (("politica/politica.yaml", "agente: lectura; fijas solo con firma"),
                        ("politica/politica.lock", "agente: lectura; lo escribe el responsable"),
                        ("politica.py", "se ejecuta"), ("auditoria.py", "se ejecuta"),
                        ("evidencias/auditoria.jsonl", "agente: agrega renglones"),
                        ("dist/sbom.cdx.json", "se publica con el paquete")):
        if (RAIZ / nombre).exists():
            agregar("gobernanza", Path(nombre).name, RAIZ / nombre, acc)

    for f in filas:
        if f["dueno"] == "SIN DUEÑO":
            f["nota"] = (f["nota"] + "; " if f["nota"] else "") + "ASIGNA UN DUEÑO en politica.yaml"

    (RAIZ / "evidencias").mkdir(exist_ok=True)
    with (RAIZ / "evidencias" / "inventario_activos.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0]))
        w.writeheader()
        w.writerows(filas)

    print()
    resumen = {}
    for f in filas:
        resumen.setdefault(f["categoria"], []).append(f)
    md = [f"# Inventario de activos · Asistente local de Teramorphosis · {datetime.now():%Y-%m-%d %H:%M}", "",
          "| Categoría | Activo | Ruta | Tamaño | SHA-256 | Acceso | Dueño | Nota |", "|---|---|---|---|---|---|---|---|"]
    for cat in ("modelo", "datos", "capacidad", "infraestructura", "gobernanza"):
        lista = resumen.get(cat, [])
        dueno = duenos.get(cat) or "SIN DUEÑO"
        print(f"{cat.upper():<16} {len(lista):>3} activos · dueño: {dueno}")
        for f in lista:
            print(f"   {f['activo'][:38]:<38} {f['tamano']:>9}  {f['sha256'][:12]}  {f['acceso']}"
                  + (f"  <- {f['nota']}" if "RIESGO" in f["nota"] or "SIN" in f["dueno"] or "SECRETO" in f["nota"] else ""))
            md.append(f"| {cat} | {f['activo']} | {f['ruta']} | {f['tamano']} | {f['sha256'][:16]} | "
                      f"{f['acceso']} | {f['dueno']} | {f['nota']} |")
    sin = sorted({f["categoria"] for f in filas if f["dueno"] == "SIN DUEÑO"})
    if sin:
        print(f"\n[AVISO] Sin dueño: {', '.join(sin)}. Asígnalo en la sección duenos de politica\\politica.yaml")
    md += ["", f"Total: {len(filas)} activos. Sin dueño: {', '.join(sin) or 'ninguno'}.", ""]
    (RAIZ / "evidencias" / "inventario_activos.md").write_text("\n".join(md), encoding="utf-8")
    print(f"\n{len(filas)} activos. Guardado en evidencias\\inventario_activos.csv y .md\n")


if __name__ == "__main__":
    main()
