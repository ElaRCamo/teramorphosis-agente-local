"""
Asistente local de Teramorphosis · Descarga el modelo una sola vez (con internet)
------------------------------------------------------------------------------
Es el ÚNICO paso que necesita internet. Después todo corre sin red.

Uso:
    python descargar_modelo.py                  # Qwen/Qwen3-1.7B original (~4 GB) para convertirlo tú
    python descargar_modelo.py --ya-convertido  # OpenVINO/Qwen3-1.7B-int4-ov (~1 GB), si tu RAM no alcanza
    python descargar_modelo.py --modelo Qwen/Qwen3-0.6B   # plan B, modelo más pequeño

Resultado: modelos\\originales\\<modelo>\\  o  modelos\\<modelo>-int4-ov\\
La ficha del modelo (licencia y origen) queda en https://huggingface.co/<organización>/<modelo>
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
MODELOS = RAIZ / "modelos"
GB = 1024 ** 3

# Sin estadísticas de uso hacia Hugging Face
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")


def tamano_gb(carpeta: Path) -> float:
    return sum(p.stat().st_size for p in carpeta.rglob("*") if p.is_file()) / GB


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--modelo", default="Qwen/Qwen3-1.7B", help="Repositorio de Hugging Face")
    ap.add_argument("--ya-convertido", action="store_true",
                    help="Descarga la versión INT4 que ya publicó OpenVINO (no hace falta convertir)")
    args = ap.parse_args()

    try:
        from huggingface_hub import snapshot_download
    except ImportError:
        print("Falta huggingface_hub. Activa el entorno (.venv\\Scripts\\activate) e instala requirements.txt")
        return 1

    nombre = args.modelo.split("/")[-1]
    if args.ya_convertido:
        repo = f"OpenVINO/{nombre}-int4-ov"
        destino = MODELOS / f"{nombre.lower()}-int4-ov"
    else:
        repo = args.modelo
        destino = MODELOS / "originales" / nombre
    destino.mkdir(parents=True, exist_ok=True)
    print(f"Descargando {repo}\n  ficha: https://huggingface.co/{repo}\n  destino: {destino}\n")
    inicio = time.perf_counter()
    try:
        snapshot_download(repo_id=repo, local_dir=str(destino),
                          allow_patterns=["*.json", "*.safetensors", "*.txt", "*.model", "*.xml", "*.bin",
                                          "*.jinja", "LICENSE*", "README*"])
    except Exception as e:
        print(f"No se pudo descargar: {e}\n¿Tienes internet? ¿El nombre del modelo es correcto?")
        return 1
    print(f"\nListo en {time.perf_counter() - inicio:.0f} s · tamaño en disco: {tamano_gb(destino):.2f} GB")
    if args.ya_convertido:
        print("Ya está en formato OpenVINO. En politica\\politica.yaml pon:\n"
              f"  modelo: modelos/{destino.name}")
    else:
        print("Siguiente paso (ya sin internet): python convertir.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
