"""
Asistente local de Teramorphosis · ¿Qué hay dentro de un modelo en formato IR?
----------------------------------------------------------
Para cada carpeta de modelos/ muestra:
  - los archivos: el XML (estructura de la red) y el BIN (pesos), con su tamaño
  - cuántas capas tiene la red y de qué tipo
  - en qué precisión quedó cada parte de los pesos (FP16, INT8, INT4...)

Uso:
    python inspeccionar_ir.py

Guarda evidencias/inspeccion_ir.md
"""
from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from collections import Counter
from math import prod
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
MODELOS = RAIZ / "modelos"
EVIDENCIAS = RAIZ / "evidencias"
MB = 1024 ** 2

NOMBRES = {"f32": "FP32", "f16": "FP16", "bf16": "BF16", "i8": "INT8", "u8": "INT8 asimétrico",
           "i4": "INT4", "u4": "INT4 asimétrico", "nf4": "NF4"}


def analizar(carpeta: Path) -> dict:
    xml = carpeta / "openvino_model.xml"
    raiz = ET.parse(xml).getroot()
    tipos = Counter()
    pesos = Counter()
    for capa in raiz.iter("layer"):
        tipo = capa.get("type")
        tipos[tipo] += 1
        if tipo != "Const":
            continue
        datos = capa.find("data")
        if datos is None:
            continue
        forma = [int(x) for x in (datos.get("shape") or "").split(",") if x.strip().isdigit()]
        if len(forma) < 2:      # escalares y vectores pequeños no son "pesos"
            continue
        pesos[datos.get("element_type")] += prod(forma)
    total = sum(pesos.values()) or 1
    config = {}
    cfg = carpeta / "openvino_config.json"
    if cfg.exists():
        try:
            q = json.loads(cfg.read_text(encoding="utf-8")).get("quantization_config") or {}
            config = {k: q.get(k) for k in ("bits", "sym", "group_size", "ratio") if k in q}
        except json.JSONDecodeError:
            pass
    return {
        "nombre": carpeta.name,
        "xml_mb": xml.stat().st_size / MB,
        "bin_mb": (carpeta / "openvino_model.bin").stat().st_size / MB,
        "total_mb": sum(p.stat().st_size for p in carpeta.rglob("*") if p.is_file()) / MB,
        "archivos": sorted(p.name for p in carpeta.iterdir() if p.is_file()),
        "capas": sum(tipos.values()),
        "tipos": tipos.most_common(6),
        "parametros": total,
        "precisiones": [(NOMBRES.get(t, t), n / total * 100) for t, n in pesos.most_common()],
        "config": config,
    }


def main() -> None:
    carpetas = sorted(c for c in MODELOS.iterdir() if (c / "openvino_model.xml").exists()) if MODELOS.exists() else []
    if not carpetas:
        print("No hay modelos en la carpeta modelos/. Corre descargar_modelo.py y convertir.py")
        return
    lineas = ["# Inspección del formato IR · Asistente local de Teramorphosis", "",
              "| Modelo | XML (MB) | BIN (MB) | Carpeta completa (MB) | Capas | Parámetros (millones) | Precisión de los pesos |",
              "|---|---:|---:|---:|---:|---:|---|"]
    detalle = []
    for c in carpetas:
        a = analizar(c)
        prec = ", ".join(f"{n} {p:.0f} %" for n, p in a["precisiones"] if p >= 0.5)
        print(f"\n=== {a['nombre']} ===")
        print(f"openvino_model.xml : {a['xml_mb']:8.1f} MB  (estructura de la red)")
        print(f"openvino_model.bin : {a['bin_mb']:8.1f} MB  (pesos)")
        print(f"Carpeta completa   : {a['total_mb']:8.1f} MB  ({len(a['archivos'])} archivos, incluye el tokenizador)")
        print(f"Capas de la red    : {a['capas']}  ·  más comunes: " + ", ".join(f"{t} {n}" for t, n in a["tipos"]))
        print(f"Parámetros         : {a['parametros'] / 1e6:.0f} millones")
        print(f"Precisión de pesos : {prec}")
        if a["config"]:
            print(f"Compresión (NNCF)  : {a['config']}")
        lineas.append(f"| {a['nombre']} | {a['xml_mb']:.1f} | {a['bin_mb']:.1f} | {a['total_mb']:.1f} | {a['capas']} | "
                      f"{a['parametros'] / 1e6:.0f} | {prec} |")
        detalle.append(f"- **{a['nombre']}**: archivos {', '.join(a['archivos'])}"
                       + (f"; compresión {a['config']}" if a["config"] else ""))
    EVIDENCIAS.mkdir(exist_ok=True)
    (EVIDENCIAS / "inspeccion_ir.md").write_text("\n".join(lineas + ["", "## Archivos", ""] + detalle) + "\n",
                                                 encoding="utf-8")
    print("\nGuardado en evidencias/inspeccion_ir.md")


if __name__ == "__main__":
    main()
