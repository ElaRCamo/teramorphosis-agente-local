"""
Teramorphosis · Compara precisiones y dispositivos con las mismas 5 preguntas sobre tickets
---------------------------------------------------------------------------
Para cada combinación de modelo y dispositivo mide:
  - tiempo de carga (incluye compilar el modelo para el dispositivo)
  - RAM que ocupa el modelo dentro del programa
  - tiempo al primer token (TTFT) y tokens por segundo
  - aciertos en 5 preguntas con respuesta conocida (calidad)

Uso:
    python comparar.py                                  # todos los modelos de modelos/ en CPU
    python comparar.py --dispositivos CPU GPU NPU --modelos qwen3-0.6b-int4

Guarda evidencias/comparacion.csv y evidencias/comparacion.md
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import re
import sys
import unicodedata
from datetime import datetime

import motor as motores

EXP = motores.RAIZ / "tickets"
EVIDENCIAS = motores.RAIZ / "evidencias"


def doc(nombre: str) -> str:
    return (EXP / nombre).read_text(encoding="utf-8")


# Pregunta, documento que se le da como contexto y palabras que debe contener la respuesta
PRUEBAS = [
    ("¿Cuánto cuesta migrar un sitio a otro hosting?", "servicios_y_tarifas.txt", ["3500"]),
    ("¿Qué día venció el certificado SSL del consultorio?", "TCK-2026-102_consultorio.txt", ["8", "noviembre"]),
    ("¿Qué respaldos están pendientes en este ticket?", "TCK-2026-103_ferreteria.txt", ["respaldo"]),
    ("¿Cuál fue la causa de que no llegaran los correos del formulario?", "TCK-2026-101_panaderia.txt", ["spf"]),
    ("¿A qué giro pertenece el negocio de este ticket?", "TCK-2026-104_estetica.txt", ["estetica"]),
]

SISTEMA = ("Eres el asistente de soporte de Teramorphosis, una agencia web. Responde en español, "
           "en una o dos oraciones, usando solo el documento que se te da.")


def normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFD", texto.lower())
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    return re.sub(r"(?<=\d)[,.](?=\d{3})", "", texto)  # 4,800 -> 4800


def evaluar(m) -> dict:
    aciertos, ttfts, velocidades, segundos, respuestas = 0, [], [], 0.0, []
    m.chat([{"role": "user", "content": "Hola"}], max_tokens=8)  # calentamiento: no se mide
    for pregunta, archivo, claves in PRUEBAS:
        mensajes = [{"role": "system", "content": SISTEMA},
                    {"role": "user", "content": f"Documento:\n{doc(archivo)}\n\nPregunta: {pregunta}"}]
        texto, met = m.chat(mensajes, max_tokens=120)
        ok = all(c in normalizar(texto) for c in claves)
        aciertos += ok
        segundos += met["segundos"]
        velocidades.append(met["tokens_por_segundo"])
        if met.get("ttft_ms") is not None:
            ttfts.append(met["ttft_ms"])
        respuestas.append(f"{'OK ' if ok else 'MAL'} {pregunta} -> {texto[:160]}")
        print(f"   {'[OK] ' if ok else '[MAL]'} {pregunta}\n         {texto[:140]}")
    return {
        "aciertos": f"{aciertos}/{len(PRUEBAS)}",
        "ttft_ms": round(sum(ttfts) / len(ttfts)) if ttfts else None,
        "tokens_por_segundo": round(sum(velocidades) / len(velocidades), 1),
        "segundos_5_preguntas": round(segundos, 1),
        "respuestas": respuestas,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--modelos", nargs="*", help="Carpetas dentro de modelos/ (por defecto, todas)")
    ap.add_argument("--dispositivos", nargs="*", default=["CPU"])
    ap.add_argument("--ovms", action="store_true", help="Incluir OVMS en localhost:8000")
    ap.add_argument("--interno", nargs=2, metavar=("MODELO", "DISPOSITIVO"), help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.interno:
        return medir_uno(*args.interno)

    def orden(nombre: str) -> tuple:
        for i, p in enumerate(("fp32", "fp16", "int8", "int4")):
            if f"-{p}" in nombre:
                return (nombre.split(f"-{p}")[0], i, nombre)
        return (nombre, 9, nombre)
    carpetas = args.modelos or sorted(
        (c.name for c in motores.MODELOS.iterdir() if (c / "openvino_model.xml").exists()), key=orden)
    if not carpetas and not args.ovms:
        print("No hay modelos en modelos/. Corre el kit de preparación o convertir.py")
        return 1

    try:
        import openvino as ov
        disponibles = ov.Core().available_devices
    except Exception:
        disponibles = []
    print(f"Dispositivos que ve OpenVINO en tu equipo: {', '.join(disponibles) or 'ninguno'}")

    filas = []
    for disp in args.dispositivos:
        if disponibles and not any(d.startswith(disp.upper()) for d in disponibles):
            print(f"\n{disp}: OpenVINO no lo detecta en este equipo. Se omite.")
            continue
        for nombre in carpetas:
            print(f"\n=== {nombre} en {disp.upper()} ===", flush=True)
            # Cada combinación corre en un proceso nuevo: así la RAM medida es solo la de ese modelo
            proceso = subprocess.Popen([sys.executable, __file__, "--interno", nombre, disp],
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                       encoding="utf-8", errors="replace",
                                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            fila = None
            for linea in proceso.stdout:  # se muestra en vivo
                linea = linea.rstrip()
                if linea.startswith("RESULTADO:"):
                    fila = json.loads(linea[len("RESULTADO:"):])
                else:
                    print(linea, flush=True)
            proceso.stderr_texto = proceso.stderr.read()
            proceso.wait()
            if fila is None:
                lineas_error = [l for l in proceso.stderr_texto.strip().splitlines() if l.strip()]
                error = lineas_error[-1] if lineas_error else f"el proceso terminó sin mensaje (código {proceso.returncode})"
                print(f"   No se pudo medir: {error}")
                fila = {"motor": "GenAI", "modelo": nombre, "dispositivo": disp.upper(), "error": error[:200]}
            filas.append(fila)

    if args.ovms:
        url = os.getenv("OVMS_URL", "http://localhost:8000/v3")
        modelo = os.getenv("OVMS_MODELO", "OpenVINO/Qwen3-0.6B-int4-ov")
        print(f"\n=== OVMS {modelo} en {url} ===")
        try:
            r = evaluar(motores.MotorOVMS(url, modelo))
            filas.append({"motor": "OVMS", "modelo": modelo.split("/")[-1], "dispositivo": "CPU (Docker)",
                          "carga_s": None, "ram_modelo_gb": None, **r})
        except Exception as e:
            print(f"   OVMS no respondió: {e}")

    guardar(filas)
    return 0


def medir_uno(nombre: str, disp: str) -> int:
    m = motores.MotorGenAI(motores.MODELOS / nombre, disp)
    print(f"   Cargado en {m.segundos_carga:.1f} s · RAM del modelo {m.ram_modelo_gb:.2f} GB", flush=True)
    r = evaluar(m)
    fila = {"motor": "GenAI", "modelo": nombre, "dispositivo": disp.upper(),
            "carga_s": round(m.segundos_carga, 1), "ram_modelo_gb": round(m.ram_modelo_gb, 2), **r}
    print("RESULTADO:" + json.dumps(fila, ensure_ascii=False), flush=True)
    return 0


def guardar(filas: list[dict]) -> None:
    EVIDENCIAS.mkdir(exist_ok=True)
    campos = ["fecha", "motor", "modelo", "dispositivo", "carga_s", "ram_modelo_gb", "ttft_ms",
              "tokens_por_segundo", "segundos_5_preguntas", "aciertos", "error"]
    archivo = EVIDENCIAS / "comparacion.csv"
    nuevo = not archivo.exists()
    fecha = datetime.now().strftime("%Y-%m-%d %H:%M")
    with archivo.open("a", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=campos, extrasaction="ignore")
        if nuevo:
            w.writeheader()
        for fila in filas:
            w.writerow({"fecha": fecha, **fila})

    lineas = [f"# Comparación de modelos · Teramorphosis · {fecha}", "",
              "| Motor | Modelo | Dispositivo | Carga (s) | RAM modelo (GB) | TTFT (ms) | Tokens/s | Aciertos |",
              "|---|---|---|---:|---:|---:|---:|---|"]
    for f in filas:
        if f.get("error"):
            lineas.append(f"| {f['motor']} | {f['modelo']} | {f['dispositivo']} | - | - | - | - | error: {f['error'][:60]} |")
        else:
            lineas.append(f"| {f['motor']} | {f['modelo']} | {f['dispositivo']} | {f['carga_s'] or '-'} | "
                          f"{f['ram_modelo_gb'] or '-'} | {f['ttft_ms'] or '-'} | {f['tokens_por_segundo']} | {f['aciertos']} |")
    lineas += ["", "## Respuestas", ""]
    for f in filas:
        for r in f.get("respuestas", []):
            lineas.append(f"- {f['modelo']} · {f['dispositivo']} · {r}")
    (EVIDENCIAS / "comparacion.md").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    print("\n" + "\n".join(lineas[2:2 + len(filas) + 2]))
    print("\nGuardado en evidencias/comparacion.csv y evidencias/comparacion.md")


if __name__ == "__main__":
    sys.exit(main())
