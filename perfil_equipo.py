"""
Asistente local de Teramorphosis · Perfil del equipo
--------------------------------
Lee el hardware de tu computadora, calcula cuánta memoria necesita cada modelo
candidato y te dice en qué nivel (Tier A-D) está tu equipo.

Uso:
    python perfil_equipo.py

Genera:
    evidencias/perfil_equipo.md    (para tu entregable)
    evidencias/perfil_equipo.json  (lo usa el panel del asistente)

Nota: algunos datos (VRAM, tipo de disco) los reporta Windows de forma
aproximada. Confírmalos en el Administrador de tareas > Rendimiento.
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import psutil

RAIZ = Path(__file__).resolve().parent
EVIDENCIAS = RAIZ / "evidencias"
EVIDENCIAS.mkdir(exist_ok=True)
GB = 1024 ** 3

# Modelos candidatos: nombre, miles de millones de parámetros (aprox.)
CANDIDATOS = [
    ("Qwen3-0.6B", 0.8),
    ("Qwen3-1.7B", 2.0),
    ("Qwen3-4B", 4.0),
    ("Qwen3-8B", 8.2),
]
PRECISIONES = [("INT4", 4), ("INT8", 8), ("FP16", 16)]


# ---------------------------------------------------------------- utilidades
def powershell(comando: str) -> str:
    """Ejecuta un comando de PowerShell y regresa el texto (solo Windows)."""
    if platform.system() != "Windows":
        return ""
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command", comando],
            capture_output=True, text=True, timeout=30,
        )
        return r.stdout.strip()
    except Exception:
        return ""


def ps_json(comando: str) -> list[dict]:
    salida = powershell(comando + " | ConvertTo-Json -Compress")
    if not salida:
        return []
    try:
        datos = json.loads(salida)
    except json.JSONDecodeError:
        return []
    return datos if isinstance(datos, list) else [datos]


# ---------------------------------------------------------------- lectura
def leer_cpu() -> dict:
    nombre = platform.processor() or "desconocido"
    info = ps_json("Get-CimInstance Win32_Processor | Select-Object Name,NumberOfCores,NumberOfLogicalProcessors,MaxClockSpeed")
    if info:
        nombre = (info[0].get("Name") or nombre).strip()
    elif Path("/proc/cpuinfo").exists():
        for linea in Path("/proc/cpuinfo").read_text(errors="ignore").splitlines():
            if linea.startswith("model name"):
                nombre = linea.split(":", 1)[1].strip()
                break
    return {
        "nombre": nombre,
        "nucleos_fisicos": psutil.cpu_count(logical=False),
        "hilos": psutil.cpu_count(logical=True),
    }


def leer_gpu() -> list[dict]:
    gpus = []
    for g in ps_json("Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM"):
        nombre = (g.get("Name") or "").strip()
        if not nombre or "Basic" in nombre or "Remote" in nombre:
            continue
        dedicada = any(k in nombre for k in ("NVIDIA", "GeForce", "RTX", "Radeon RX", "Arc A", "Arc B", "Arc(TM) A", "Arc(TM) B"))
        vram = g.get("AdapterRAM") or 0
        gpus.append({
            "nombre": nombre,
            "tipo": "dedicada" if dedicada else "integrada",
            # AdapterRAM es un entero de 32 bits: nunca pasa de 4 GB aunque la tarjeta tenga más
            "vram_gb_reportada": round(vram / GB, 1) if dedicada and vram else 0,
        })
    return gpus


def leer_npu() -> str:
    filas = ps_json(
        "Get-PnpDevice -PresentOnly | Where-Object { $_.FriendlyName -match '\\bNPU\\b|AI Boost|Neural' } "
        "| Select-Object FriendlyName"
    )
    nombres = sorted({(f.get("FriendlyName") or "").strip() for f in filas if f.get("FriendlyName")})
    return ", ".join(nombres) if nombres else "No detectada"


def leer_disco() -> dict:
    uso = shutil.disk_usage(RAIZ)
    tipo = "desconocido"
    discos = ps_json("Get-PhysicalDisk | Select-Object FriendlyName,MediaType,BusType")
    if discos:
        descripciones = []
        for d in discos:
            bus, medio = str(d.get("BusType", "")), str(d.get("MediaType", ""))
            if bus in ("17", "NVMe"):
                descripciones.append("SSD NVMe")
            elif medio in ("4", "SSD"):
                descripciones.append("SSD SATA")
            elif medio in ("3", "HDD"):
                descripciones.append("HDD")
        if descripciones:
            tipo = " + ".join(sorted(set(descripciones)))
    return {"tipo": tipo, "libre_gb": round(uso.free / GB, 1), "total_gb": round(uso.total / GB, 1)}


def leer_openvino() -> list[str]:
    """Dispositivos que el Runtime de OpenVINO encuentra en este equipo."""
    try:
        import openvino as ov
        core = ov.Core()
        return [f"{d}: {core.get_property(d, 'FULL_DEVICE_NAME')}" for d in core.available_devices]
    except Exception:
        return []


def leer_docker() -> dict:
    """Docker Desktop corre dentro de una máquina virtual con un límite de RAM propio."""
    if not shutil.which("docker"):
        return {"instalado": False, "memoria_gb": None}
    try:
        r = subprocess.run(["docker", "info", "--format", "{{.MemTotal}}"],
                           capture_output=True, text=True, timeout=20)
        mem = int(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip().isdigit() else None
    except Exception:
        mem = None
    return {"instalado": True, "memoria_gb": round(mem / GB, 1) if mem else None}


# ---------------------------------------------------------------- cálculo
def memoria_modelo_gb(miles_de_millones: float, bits: int) -> float:
    """Fórmula del tema 5.1: parámetros x bits / (8 x 10^9) = GB de pesos."""
    return round(miles_de_millones * 1e9 * bits / (8 * 1e9), 2)


def clasificar_tier(ram_gb: float, gpus: list[dict]) -> tuple[str, str]:
    dedicada = max((g["vram_gb_reportada"] for g in gpus if g["tipo"] == "dedicada"), default=0)
    tiene_dedicada = any(g["tipo"] == "dedicada" for g in gpus)
    if tiene_dedicada and dedicada >= 16:
        return "D", "GPU dedicada con 16 GB o más de VRAM: modelos cuantizados de 13B-14B."
    if tiene_dedicada:
        return "C", "GPU dedicada (confirma su VRAM en el Administrador de tareas): modelos 7B-8B cuantizados."
    if ram_gb >= 14:
        return "B", "16 GB de RAM con GPU integrada: modelos de 3B cómodos; 7B-8B solo en INT4."
    return "A", "8 GB de RAM sin GPU dedicada: modelos pequeños (1-3B) en INT4/INT8 y contexto corto."


def veredicto(necesario: float, presupuesto: float) -> str:
    if presupuesto <= 0:
        return "sin dato"
    proporcion = necesario / presupuesto
    if proporcion <= 0.35:
        return "Cabe con holgura"
    if proporcion <= 0.7:
        return "Cabe"
    if proporcion <= 1.0:
        return "Muy justo"
    return "No cabe"


# ---------------------------------------------------------------- principal
def main() -> None:
    mem = psutil.virtual_memory()
    ram_total = round(mem.total / GB, 1)
    perfil = {
        "fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "equipo": platform.node(),
        "sistema": f"{platform.system()} {platform.release()} ({platform.version()})",
        "arquitectura": platform.machine(),
        "cpu": leer_cpu(),
        "gpu": leer_gpu(),
        "npu": leer_npu(),
        "ram_total_gb": ram_total,
        "ram_disponible_gb": round(mem.available / GB, 1),
        "disco": leer_disco(),
        "docker": leer_docker(),
        "openvino": leer_openvino(),
    }
    tier, explicacion = clasificar_tier(ram_total, perfil["gpu"])
    perfil["tier"] = tier
    perfil["tier_explicacion"] = explicacion

    # Presupuesto de memoria: 75 % de la RAM, y además el límite de Docker si existe
    presupuesto = ram_total * 0.75
    docker_gb = perfil["docker"]["memoria_gb"]
    if docker_gb:
        presupuesto = min(presupuesto, docker_gb)
    perfil["presupuesto_modelo_gb"] = round(presupuesto, 1)

    tabla = []
    for nombre, b in CANDIDATOS:
        for prec, bits in PRECISIONES:
            gb = memoria_modelo_gb(b, bits)
            tabla.append({"modelo": nombre, "precision": prec, "gb_pesos": gb,
                          "veredicto": veredicto(gb, presupuesto)})
    perfil["modelos"] = tabla

    (EVIDENCIAS / "perfil_equipo.json").write_text(json.dumps(perfil, indent=2, ensure_ascii=False), encoding="utf-8")
    escribir_markdown(perfil)
    imprimir(perfil)


def escribir_markdown(p: dict) -> None:
    gpus = "; ".join(f"{g['nombre']} ({g['tipo']})" for g in p["gpu"]) or "No detectada"
    docker = p["docker"]
    docker_txt = (f"{docker['memoria_gb']} GB asignados" if docker.get("memoria_gb")
                  else ("instalado, pero no está corriendo" if docker.get("instalado") else "no instalado"))
    lineas = [
        "# Perfil del equipo · Asistente local de Teramorphosis",
        "",
        f"Fecha: {p['fecha']}  ",
        f"Equipo: {p['equipo']}",
        "",
        "| Componente | Valor |",
        "|---|---|",
        f"| Sistema operativo | {p['sistema']} |",
        f"| Tipo de sistema | {p['arquitectura']} |",
        f"| CPU | {p['cpu']['nombre']} · {p['cpu']['nucleos_fisicos']} núcleos / {p['cpu']['hilos']} hilos |",
        f"| GPU | {gpus} |",
        "| VRAM | Confírmala en Administrador de tareas > Rendimiento > GPU |",
        f"| NPU | {p['npu']} |",
        f"| RAM | {p['ram_total_gb']} GB (libres ahora: {p['ram_disponible_gb']} GB) |",
        f"| Almacenamiento | {p['disco']['tipo']} · {p['disco']['libre_gb']} GB libres de {p['disco']['total_gb']} GB |",
        f"| Docker | {docker_txt} |",
        f"| Dispositivos que ve OpenVINO | {'; '.join(p['openvino']) or 'OpenVINO no instalado'} |",
        "",
        f"**Nivel del equipo: Tier {p['tier']}.** {p['tier_explicacion']}",
        "",
        f"Presupuesto de memoria para el modelo: **{p['presupuesto_modelo_gb']} GB** "
        "(75 % de la RAM, o el límite de Docker si es menor).",
        "",
        "## Memoria que necesitan los pesos de cada modelo",
        "",
        "Fórmula: parámetros x bits / (8 x 10^9). No incluye la caché KV, el contexto ni el runtime.",
        "",
        "| Modelo | Precisión | GB de pesos | Veredicto |",
        "|---|---|---:|---|",
    ]
    for f in p["modelos"]:
        lineas.append(f"| {f['modelo']} | {f['precision']} | {f['gb_pesos']} | {f['veredicto']} |")
    (EVIDENCIAS / "perfil_equipo.md").write_text("\n".join(lineas) + "\n", encoding="utf-8")


def imprimir(p: dict) -> None:
    print("\n=== PERFIL DEL EQUIPO ===")
    print(f"CPU   : {p['cpu']['nombre']} ({p['cpu']['nucleos_fisicos']} núcleos / {p['cpu']['hilos']} hilos)")
    for g in p["gpu"] or [{"nombre": "No detectada", "tipo": "-"}]:
        print(f"GPU   : {g['nombre']} ({g['tipo']})")
    print(f"NPU   : {p['npu']}")
    print(f"RAM   : {p['ram_total_gb']} GB (libres: {p['ram_disponible_gb']} GB)")
    print(f"Disco : {p['disco']['tipo']} · {p['disco']['libre_gb']} GB libres")
    d = p["docker"]
    print(f"Docker: {str(d['memoria_gb']) + ' GB asignados' if d.get('memoria_gb') else 'no disponible (no hace falta: el asistente usa OpenVINO GenAI, sin Docker)'}")
    print("OpenVINO ve: " + (", ".join(x.split(":")[0] for x in p["openvino"]) or "nada (activa el entorno)"))
    for x in p["openvino"]:
        print(f"   {x}")
    print(f"\nTier {p['tier']}: {p['tier_explicacion']}")
    print(f"Presupuesto para el modelo: {p['presupuesto_modelo_gb']} GB\n")
    print(f"{'Modelo':<12}{'Precisión':<11}{'GB pesos':>9}   Veredicto")
    for f in p["modelos"]:
        print(f"{f['modelo']:<12}{f['precision']:<11}{f['gb_pesos']:>9}   {f['veredicto']}")
    print("\nGuardado en evidencias/perfil_equipo.md\n")


if __name__ == "__main__":
    main()
