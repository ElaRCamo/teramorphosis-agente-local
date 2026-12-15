"""
Asistente local de Teramorphosis · Convierte y comprime un modelo al formato IR de OpenVINO
--------------------------------------------------------------------------
Usa Optimum Intel (optimum-cli export openvino). NNCF comprime los pesos durante
la misma exportación. Funciona sin internet: lee el modelo original que dejó
descargar_modelo.py en modelos\\originales\\Qwen3-1.7B

Uso:
    python convertir.py                         # INT4 (la misma copia sirve en CPU, GPU y NPU)
    python convertir.py --precision int8
    python convertir.py --modelo <org>/<modelo> --precision int4   # reto: otro modelo (con internet)

Resultado: ..\\modelos\\<nombre>-<precision>-mio\\ y evidencias\\conversion.csv
"""
from __future__ import annotations

import argparse
import csv
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import psutil

RAIZ = Path(__file__).resolve().parent
MODELOS = RAIZ / "modelos"
EVIDENCIAS = RAIZ / "evidencias"
GB = 1024 ** 3

# INT4 simétrico, ratio 1.0 y grupos de 128: lo que pide la NPU, y también corre en CPU y GPU.
OPCIONES = {
    "fp16": ["--weight-format", "fp16"],
    "int8": ["--weight-format", "int8"],
    "int4": ["--weight-format", "int4", "--sym", "--ratio", "1.0", "--group-size", "128"],
}


def tamano_gb(carpeta: Path) -> float:
    return sum(p.stat().st_size for p in carpeta.rglob("*") if p.is_file()) / GB


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--modelo", default=str(MODELOS / "originales" / "Qwen3-1.7B"),
                    help="Carpeta local o repositorio de Hugging Face")
    ap.add_argument("--precision", default="int4", choices=list(OPCIONES))
    args = ap.parse_args()

    try:
        import optimum.commands.optimum_cli  # noqa: F401
    except ImportError:
        print("No encuentro optimum-cli. Activa el entorno: .venv\\Scripts\\activate")
        return 1
    # Se llama a optimum-cli a través de python (firmado) y no con optimum-cli.exe:
    # el Control inteligente de aplicaciones de Windows bloquea ese .exe sin firma.
    cli = [sys.executable, "-c", "from optimum.commands.optimum_cli import main; main()"]

    base = Path(args.modelo).name.lower() if Path(args.modelo).exists() else args.modelo.split("/")[-1].lower()
    destino = MODELOS / f"{base}-{args.precision}-mio"
    if destino.exists():
        shutil.rmtree(destino, ignore_errors=True)
    argumentos = ["export", "openvino", "-m", args.modelo, "--task", "text-generation-with-past",
                  *OPCIONES[args.precision], str(destino)]
    comando = cli + argumentos
    print("\n> optimum-cli " + " ".join(argumentos) + "\n", flush=True)

    entorno = dict(os.environ)
    if Path(args.modelo).exists():
        entorno["HF_HUB_OFFLINE"] = "1"  # modelo local: no se necesita internet
    inicio = time.perf_counter()
    proceso = subprocess.Popen(comando, env=entorno)
    padre, pico = psutil.Process(proceso.pid), 0.0
    while proceso.poll() is None:  # mide la RAM pico de la conversión
        try:
            pico = max(pico, sum(p.memory_info().rss for p in [padre] + padre.children(recursive=True)) / GB)
        except psutil.Error:
            pass
        time.sleep(0.5)
    segundos = time.perf_counter() - inicio
    ok = proceso.returncode == 0 and (destino / "openvino_model.xml").exists()

    EVIDENCIAS.mkdir(exist_ok=True)
    archivo = EVIDENCIAS / "conversion.csv"
    nuevo = not archivo.exists()
    with archivo.open("a", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        if nuevo:
            w.writerow(["fecha", "modelo", "precision", "segundos", "ram_pico_gb", "tamano_gb", "carpeta", "resultado"])
        w.writerow([datetime.now().strftime("%Y-%m-%d %H:%M"), args.modelo, args.precision.upper(), round(segundos),
                    round(pico, 2), round(tamano_gb(destino), 2) if ok else 0, destino.name, "ok" if ok else "error"])
    if ok:
        original = Path(args.modelo)
        antes = tamano_gb(original) if original.exists() else 0
        print(f"\n[OK] {destino.name}: {segundos:.0f} s · RAM pico {pico:.1f} GB")
        if antes:
            print(f"     Tamaño antes (original {original.name}): {antes:.2f} GB  ->  después ({args.precision.upper()}): "
                  f"{tamano_gb(destino):.2f} GB  ({tamano_gb(destino) / antes:.0%} del original)")
        print("Siguiente: python inspeccionar_ir.py")
        return 0
    print(f"\n[FALLA] La conversión no terminó (código {proceso.returncode}). "
          "Si fue por memoria, cierra programas o usa el INT4 ya convertido: python descargar_modelo.py --ya-convertido")
    return 1


if __name__ == "__main__":
    sys.exit(main())
