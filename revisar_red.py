r"""
Asistente local de Teramorphosis · Exposición de red
-------------------------------------------
Entrante: ¿quién puede llegar al modelo? Con OpenVINO GenAI no hay servidor; se revisa que
ningún proceso de Python escuche en la red y que OVMS (8000), si alguien lo enciende, solo escuche en 127.0.0.1.
Saliente: ¿a dónde puede llegar el agente? Prueba la regla "negar por defecto".

Uso:
    python revisar_red.py                    # revisa tu equipo
    python revisar_red.py --ejemplo-inseguro # muestra cómo se ve un OVMS mal configurado (simulado)

Guarda evidencias/revision_red.md
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
from datetime import datetime

import psutil

import herramientas as H
import red
from politica import Politica

PUERTOS = {8000: "OVMS (servidor del modelo)", 8501: "Página web local"}
TODAS = ("0.0.0.0", "::", "")


def escuchando() -> list[tuple[str, int, str]]:
    salida = []
    try:
        conexiones = psutil.net_connections(kind="tcp")
    except (psutil.AccessDenied, PermissionError):
        return salida
    for c in conexiones:
        if c.status != psutil.CONN_LISTEN or not c.laddr:
            continue
        try:
            proceso = psutil.Process(c.pid).name() if c.pid else "?"
        except psutil.Error:
            proceso = "?"
        if c.laddr.port in PUERTOS or proceso.lower().startswith("python"):
            salida.append((c.laddr.ip, c.laddr.port, proceso))
    return sorted(set(salida))


def puertos_docker() -> str:
    if not shutil.which("docker"):
        return "docker no encontrado"
    r = subprocess.run(["docker", "port", "ovms-teramorphosis"], capture_output=True, text=True, timeout=20)
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else "no hay contenedor de OVMS (este agente usa OpenVINO GenAI)"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ejemplo-inseguro", action="store_true")
    args = ap.parse_args()
    pol = Politica()
    lineas, riesgos = [], 0
    def out(t=""):
        print(t)
        lineas.append(t)

    out(f"=== Revisión de red · Asistente local de Teramorphosis · {datetime.now():%Y-%m-%d %H:%M} ===")
    out("\nENTRANTE · ¿quién puede llegar al agente o al modelo?")
    if args.ejemplo_inseguro:
        out("  (EJEMPLO SIMULADO: así se ve si alguien inicia OVMS con -p 8000:8000)")
        lista, docker = [("0.0.0.0", 8000, "com.docker.backend")], "8000/tcp -> 0.0.0.0:8000"
    else:
        lista, docker = escuchando(), puertos_docker()
    if not lista:
        out("  Ningún proceso de Python ni OVMS escucha conexiones: el modelo vive dentro del programa.")
        out("  Compruébalo también con: netstat -ano | findstr LISTENING")
    for ip, puerto, proceso in lista:
        if ip in TODAS:
            riesgos += 1
            out(f"  [RIESGO] {PUERTOS.get(puerto, 'Puerto ' + str(puerto))}: escucha en {ip or '*'}:{puerto} ({proceso}) -> "
                "cualquier equipo de la red puede usarlo, sin contraseña")
        else:
            out(f"  [OK]     {PUERTOS.get(puerto, 'Puerto ' + str(puerto))}: solo escucha en {ip}:{puerto} ({proceso})")
    out(f"  Docker: {docker}")

    out("\nSALIENTE · ¿a dónde puede llegar el agente?")
    registradas = H.registrar(pol)
    permitidos = pol.ajustables["destinos_red_permitidos"] or []
    out(f"  Regla por defecto: {pol.fijas['red_por_defecto'].upper()} · destinos permitidos: {permitidos or 'ninguno'}")
    for nombre, info in H.CATALOGO.items():
        if not info["red"]:
            continue
        estado = "REGISTRADA" if nombre in registradas else "no registrada (el agente no la conoce)"
        for d in info["destinos"]:
            out(f"  {nombre:<24} -> {d:<22} {estado} · destino {'PERMITIDO' if d in permitidos else 'bloqueado'}")

    out("\nPRUEBA · una herramienta intenta salir a internet")
    for url in ("https://api.tavily.com/search", "http://ejemplo-sin-cifrar.com/datos"):
        try:
            r = red.solicitar(url, "revisar_red", pol, detalle="prueba de revisar_red.py")
            out(f"  [PERMITIDA] {url.split('/')[2]} respondió {r.status_code} (está en la lista)")
        except red.RedBloqueada as e:
            out(f"  [BLOQUEADA] {e}")
        except Exception as e:
            out(f"  [PERMITIDA] la política la dejó pasar, pero falló la conexión: {type(e).__name__}")
    out("  Cada intento quedó en evidencias\\auditoria.jsonl (python auditoria.py para verlos)")
    out(f"\nResultado: {'sin riesgos de exposición entrante' if not riesgos else f'{riesgos} riesgo(s) de exposición entrante'}")
    if not args.ejemplo_inseguro:
        (H.RAIZ / "evidencias").mkdir(exist_ok=True)
        (H.RAIZ / "evidencias" / "revision_red.md").write_text("```\n" + "\n".join(lineas) + "\n```\n", encoding="utf-8")
        print("Guardado en evidencias\\revision_red.md\n")


if __name__ == "__main__":
    main()
