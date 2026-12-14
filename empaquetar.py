r"""
Asistente local de Teramorphosis · Empaquetar el agente con su SBOM
----------------------------------------------------------
Enfoque: entorno de Python reproducible (el más adecuado para desarrolladores).

Genera en dist\:
  requirements.lock          versiones exactas de todas las librerías del entorno
  sbom.cdx.json              lista de materiales de software (formato CycloneDX 1.5)
  MODELOS.md                 qué modelos usa, de dónde vienen y su huella SHA-256
  teramorphosis_local_v<ver>.zip  el paquete: código, skills aprobadas, política firmada y los tres archivos anteriores

Copia sbom.cdx.json, requirements.lock y MODELOS.md a sbom\ (esa carpeta SÍ se sube a GitHub).

Y revisa el paquete: sin .env, sin evidencias, sin tickets, sin modelos ni datos de clientes.

Uso:
    python empaquetar.py                 # versión 1.0.0
    python empaquetar.py --version 1.1.0
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import platform
import uuid
import zipfile
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

import mapa_datos
import skills as S
from inventario import sha256
from politica import Politica

RAIZ = Path(__file__).resolve().parent
ORIGEN_MODELO = "https://huggingface.co/OpenVINO/Qwen3-1.7B-int4-ov"  # base: https://huggingface.co/Qwen/Qwen3-1.7B
DIST = RAIZ / "dist"
SBOM_REPO = RAIZ / "sbom"
FUERA = {"sbom", "evidencias", "salidas", "tickets", "dist", "__pycache__", "skills_por_revisar", ".git", "modelos",
         ".venv", "venv"}


def librerias() -> list[tuple[str, str, str]]:
    vistas = {}
    for d in metadata.distributions():
        nombre = d.metadata.get("Name")
        if not nombre:
            continue
        licencia = d.metadata.get("License-Expression") or (d.metadata.get("License") or "").split("\n")[0][:60]
        if not licencia:
            licencia = next((c.split("::")[-1].strip() for c in d.metadata.get_all("Classifier") or []
                             if c.startswith("License ::")), "")
        vistas[nombre.lower()] = (nombre, d.version, licencia)
    return sorted(vistas.values(), key=lambda x: x[0].lower())


def huellas_de_modelos() -> dict[str, str]:
    """Reusa las huellas del inventario (bloque 2) para no volver a leer gigabytes."""
    archivo = RAIZ / "evidencias" / "inventario_activos.csv"
    if not archivo.exists():
        return {}
    with archivo.open(encoding="utf-8-sig") as f:
        return {r["activo"]: r["sha256"] for r in csv.DictReader(f) if r["categoria"] == "modelo"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="1.0.0")
    args = ap.parse_args()
    pol = Politica()          # no se empaqueta una política inválida o sin firma
    DIST.mkdir(exist_ok=True)
    print(f"\n=== Empaquetando el asistente local de Teramorphosis v{args.version} ===\n")

    libs = librerias()
    (DIST / "requirements.lock").write_text(
        f"# Asistente local de Teramorphosis v{args.version} · Python {platform.python_version()} · {datetime.now():%Y-%m-%d}\n"
        + "\n".join(f"{n}=={v}" for n, v, _ in libs) + "\n", encoding="utf-8")
    print(f"[OK] requirements.lock: {len(libs)} librerías con versión fija")

    huellas = huellas_de_modelos()
    a = pol.ajustables
    usados = [Path(a["modelo"]).name]
    origen = ORIGEN_MODELO
    modelos = [{"type": "machine-learning-model", "name": m, "supplier": {"name": "Qwen (Alibaba); versión INT4 publicada por OpenVINO"},
                "externalReferences": [{"type": "distribution", "url": origen}],
                "properties": [{"name": "precision", "value": "INT4 simétrico, group-size 128 (NNCF)"},
                               {"name": "licencia", "value": "Apache-2.0"}],
                **({"hashes": [{"alg": "SHA-256", "content": huellas[m]}]} if m in huellas else {})}
               for m in dict.fromkeys(usados)]
    aprobadas = S.Biblioteca(pol).skills
    componentes = [{"type": "library", "name": n, "version": v, "purl": f"pkg:pypi/{n.lower()}@{v}",
                    **({"licenses": [{"license": {"name": l}}]} if l else {})} for n, v, l in libs]
    componentes += modelos
    componentes += [{"type": "file", "name": f"skill {s.categoria}/{s.nombre}", "version": str(s.meta.get("version")),
                     "hashes": [{"alg": "SHA-256", "content": sha256(s.carpeta / "SKILL.md")}]} for s in aprobadas]
    componentes.append({"type": "file", "name": "politica/politica.yaml",
                        "hashes": [{"alg": "SHA-256", "content": sha256(RAIZ / "politica" / "politica.yaml")}]})
    sbom = {"bomFormat": "CycloneDX", "specVersion": "1.5", "serialNumber": f"urn:uuid:{uuid.uuid4()}", "version": 1,
            "metadata": {"timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                         "tools": [{"name": "empaquetar.py"}],
                         "component": {"type": "application", "name": "teramorphosis-agente-local", "version": args.version},
                         "properties": [{"name": "python", "value": platform.python_version()},
                                        {"name": "sistema_operativo", "value": f"{platform.system()} {platform.release()}"},
                                        {"name": "no_cubre", "value": "sistema operativo, drivers y hardware: se documentan en HARDWARE_PLAN.md"}]},
            "components": componentes}
    (DIST / "sbom.cdx.json").write_text(json.dumps(sbom, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] sbom.cdx.json: {len(libs)} librerías, {len(modelos)} modelo(s), {len(aprobadas)} skills y la política")

    md = [f"# Modelos del asistente local de Teramorphosis v{args.version}", "",
          "Los pesos NO van dentro del paquete. Se descargan con `python descargar_modelo.py`, se convierten con",
          "`python convertir.py` y se verifican con su huella.", "",
          "| Modelo | Uso | Origen | SHA-256 de openvino_model.bin |", "|---|---|---|---|"]
    for m in usados:
        md.append(f"| {m} | motor {a['motor']} (OpenVINO GenAI) en {a['dispositivo']} | {origen} | {huellas.get(m, 'corre inventario.py')} |")
    md += ["", "Licencia de Qwen3: Apache 2.0. Equipo probado: ver HARDWARE_PLAN.md.", ""]
    (DIST / "MODELOS.md").write_text("\n".join(md), encoding="utf-8")
    print("[OK] MODELOS.md: origen y huella de los modelos")

    SBOM_REPO.mkdir(exist_ok=True)
    for extra in ("requirements.lock", "sbom.cdx.json", "MODELOS.md"):
        (SBOM_REPO / extra).write_bytes((DIST / extra).read_bytes())
    print("[OK] copia para el repositorio en sbom\\")

    destino = DIST / f"teramorphosis_local_v{args.version}.zip"
    raiz_zip = f"teramorphosis_local_v{args.version}"
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(RAIZ.rglob("*")):
            rel = p.relative_to(RAIZ)
            if p.is_dir() or FUERA & set(rel.parts) or p.name == ".env" or p.suffix in (".pyc", ".zip"):
                continue
            z.write(p, f"{raiz_zip}/{rel.as_posix()}")
        for extra in ("requirements.lock", "sbom.cdx.json", "MODELOS.md"):
            z.write(DIST / extra, f"{raiz_zip}/{extra}")
        for carpeta in ("tickets", "salidas", "evidencias", "modelos"):
            z.writestr(f"{raiz_zip}/{carpeta}/LEEME.txt",
                       "Carpeta vacía a propósito: los tickets de clientes y los pesos del modelo no se distribuyen con el agente.\n")
    print(f"[OK] {destino.relative_to(RAIZ)} ({destino.stat().st_size / 1024:.0f} KB)")

    print("\nVerificando el paquete...")
    clientes = mapa_datos.nombres_de_clientes()
    with zipfile.ZipFile(destino) as z:
        nombres = z.namelist()
        problemas = [n for n in nombres if n.endswith("/.env") or "skills_por_revisar" in n
                     or any(f"/{c}/" in n and not n.endswith("LEEME.txt") for c in ("evidencias", "salidas", "tickets", "modelos"))]
        for n in nombres:
            if n.endswith((".py", ".md", ".txt", ".yaml", ".json", ".lock")):
                texto = z.read(n).decode("utf-8", errors="ignore")
                problemas += [f"{n}: menciona a {c}" for c in clientes if c in texto]
    revisiones = [
        ("La política está firmada y es válida", True),
        ("requirements.lock fija todas las versiones", all("==" in l for l in (DIST / "requirements.lock").read_text(encoding="utf-8").splitlines()[1:] if l)),
        ("El SBOM existe y lista librerías y modelos", bool(libs) and bool(modelos)),
        ("Los modelos tienen huella SHA-256", all("hashes" in m for m in modelos)),
        ("Sin .env, evidencias, tickets, modelos, skills sin aprobar ni datos de clientes", not problemas),
    ]
    for texto, ok in revisiones:
        print(f"  [{'OK' if ok else 'FALLA'}] {texto}")
    for p in problemas[:10]:
        print(f"      - {p}")
    if not all(ok for _, ok in revisiones[3:4]):
        print("      (corre primero python inventario.py para calcular las huellas)")
    huella_zip = sha256(destino)
    (DIST / "SHA256SUMS.txt").write_text(f"{huella_zip}  {destino.name}\n", encoding="utf-8")
    print(f"\nSHA-256 del paquete: {huella_zip}\n(guardado en dist\\SHA256SUMS.txt; compruébalo en otro equipo con:"
          f" Get-FileHash {destino.name} -Algorithm SHA256)")
    print(f"\nEl paquete tiene {len(nombres)} archivos. Siguiente: python prueba_soberania.py\n")


if __name__ == "__main__":
    main()
