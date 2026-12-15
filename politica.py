r"""
Asistente local de Teramorphosis · Políticas como configuración
-------------------------------------------
Lee politica/politica.yaml, valida cada valor y revisa que la sección "fijas"
no haya cambiado sin firma.

Uso:
    python politica.py                         # valida y muestra la política
    python politica.py --firmar "Tu nombre"    # aprueba un cambio en "fijas" (lo hace el responsable)

La firma vive en politica/politica.lock: guarda la huella SHA-256 de la sección
"fijas". Si alguien edita una regla fija y no la firma, el agente no arranca.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import yaml

RAIZ = Path(__file__).resolve().parent
ARCHIVO = RAIZ / "politica" / "politica.yaml"
CANDADO = RAIZ / "politica" / "politica.lock"

# Rangos y valores permitidos: esto es el "cableado". Vive en el código, no en el YAML.
RANGOS = {"tiempo_espera_s": (10, 300), "max_pasos": (1, 6)}
MOTORES = {"genai", "ovms"}
DISPOSITIVOS = {"CPU", "GPU", "NPU"}
CLAVES_FIJAS = {"carpeta_lectura", "carpeta_escritura", "inferencia_local", "red_por_defecto",
                "herramientas_prohibidas", "requiere_aprobacion", "registrar_conversacion", "telemetria",
                "guardia_salida"}
CLAVES_AJUSTABLES = {"motor", "modelo", "dispositivo", "ovms_url", "ovms_modelo", "tiempo_espera_s",
                     "max_pasos", "herramientas_habilitadas", "destinos_red_permitidos"}
CATEGORIAS = {"modelo", "datos", "capacidad", "infraestructura", "gobernanza"}


class PoliticaInvalida(Exception):
    pass


def huella(fijas: dict) -> str:
    return hashlib.sha256(json.dumps(fijas, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def leer_yaml() -> dict:
    try:
        datos = yaml.safe_load(ARCHIVO.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise PoliticaInvalida(f"politica.yaml no es YAML válido: {e}") from e
    for seccion in ("fijas", "ajustables", "duenos"):
        if not isinstance(datos.get(seccion), dict):
            raise PoliticaInvalida(f"Falta la sección '{seccion}' en politica.yaml")
    return datos


def errores_de(datos: dict) -> list[str]:
    """Regresa la lista de problemas. Lista vacía = política válida."""
    from herramientas import CATALOGO  # catálogo de herramientas que existen en el código

    e: list[str] = []
    fijas, aj = datos["fijas"], datos["ajustables"]

    for k in set(fijas) - CLAVES_FIJAS:
        e.append(f"fijas.{k}: clave desconocida")
    for k in CLAVES_FIJAS - set(fijas):
        e.append(f"fijas.{k}: falta")
    for k in set(aj) - CLAVES_AJUSTABLES:
        e.append(f"ajustables.{k}: clave desconocida")
    for k in CLAVES_AJUSTABLES - set(aj):
        e.append(f"ajustables.{k}: falta")
    if e:
        return e

    if fijas["telemetria"] not in ("desactivada", "permitida"):
        e.append("fijas.telemetria: usa desactivada o permitida")
    if fijas["guardia_salida"] not in ("activa", "apagada"):
        e.append("fijas.guardia_salida: usa activa o apagada")
    if fijas["red_por_defecto"] != "negar":
        e.append("fijas.red_por_defecto: solo se acepta 'negar' (OWASP: bloquear por defecto)")
    esc = str(fijas["carpeta_escritura"])
    if ".." not in esc and not Path(esc).is_absolute():
        # GitHub no guarda carpetas vacías: en una instalación limpia se crea aquí
        (RAIZ / esc).mkdir(exist_ok=True)
    for k in ("carpeta_lectura", "carpeta_escritura"):
        if not (RAIZ / str(fijas[k])).is_dir() or ".." in str(fijas[k]):
            e.append(f"fijas.{k}: '{fijas[k]}' debe ser una carpeta dentro del proyecto")

    for k, (lo, hi) in RANGOS.items():
        v = aj[k]
        if not isinstance(v, int) or not lo <= v <= hi:
            e.append(f"ajustables.{k}: {v!r} fuera de rango (de {lo} a {hi})")
    if aj["motor"] not in MOTORES:
        e.append(f"ajustables.motor: '{aj['motor']}' no existe (usa genai u ovms)")
    if str(aj["dispositivo"]).upper() not in DISPOSITIVOS:
        e.append(f"ajustables.dispositivo: '{aj['dispositivo']}' no existe (usa CPU, GPU o NPU)")
    host = urlparse(str(aj["ovms_url"])).hostname or ""
    if fijas["inferencia_local"] and host not in ("localhost", "127.0.0.1", "::1"):
        e.append(f"ajustables.ovms_url: '{host}' no es esta máquina y la política fija exige inferencia local")

    habilitadas = aj["herramientas_habilitadas"] or []
    for h in habilitadas:
        if h in fijas["herramientas_prohibidas"]:
            e.append(f"ajustables.herramientas_habilitadas: '{h}' está prohibida en la sección fija")
        elif h not in CATALOGO:
            e.append(f"ajustables.herramientas_habilitadas: '{h}' no existe en el código del agente")
    for d in aj["destinos_red_permitidos"] or []:
        if not isinstance(d, str) or "*" in d or d in ("0.0.0.0", "any", "todos"):
            e.append(f"ajustables.destinos_red_permitidos: '{d}' abriría toda la red (lista hosts uno por uno)")
        elif "/" in d or ":" in d or " " in d or "." not in d:
            e.append(f"ajustables.destinos_red_permitidos: '{d}' debe ser solo un nombre de host (ej. api.ejemplo.com)")

    for k in set(datos["duenos"]) - CATEGORIAS:
        e.append(f"duenos.{k}: categoría desconocida (usa {', '.join(sorted(CATEGORIAS))})")
    return e


def estado_firma(datos: dict) -> tuple[bool, str]:
    if not CANDADO.exists():
        return False, "No hay firma (politica.lock). El responsable debe firmar: python politica.py --firmar \"Nombre\""
    firma = json.loads(CANDADO.read_text(encoding="utf-8"))
    if firma.get("huella") != huella(datos["fijas"]):
        return False, (f"La sección 'fijas' cambió después de la firma de {firma.get('firmado_por')} "
                       f"({firma.get('fecha')}). Sin una nueva firma el agente no arranca.")
    return True, f"Firmada por {firma.get('firmado_por')} el {firma.get('fecha')}"


class Politica:
    """Política cargada y validada. recargar() aplica solo cambios en 'ajustables'."""

    def __init__(self) -> None:
        datos = leer_yaml()
        errores = errores_de(datos)
        if errores:
            raise PoliticaInvalida("La política tiene errores:\n  - " + "\n  - ".join(errores))
        ok, msg = estado_firma(datos)
        if not ok:
            raise PoliticaInvalida(msg)
        self.datos = datos
        self.firma = msg

    @property
    def fijas(self) -> dict:
        return self.datos["fijas"]

    @property
    def ajustables(self) -> dict:
        return self.datos["ajustables"]

    def recargar(self) -> list[str]:
        """Vuelve a leer el YAML. Regresa mensajes para mostrar al usuario."""
        import auditoria
        try:
            nuevos = leer_yaml()
        except PoliticaInvalida as ex:
            auditoria.registrar("politica", "rechazada", detalle=str(ex))
            return [f"Política no recargada: {ex}"]
        if huella(nuevos["fijas"]) != huella(self.fijas):
            auditoria.registrar("politica", "rechazada", detalle="intento de cambiar la sección fija con el agente activo")
            return ["Cambio en la sección FIJA ignorado: no se cambia con el agente activo (se registró en la bitácora)."]
        errores = errores_de(nuevos)
        if errores:
            auditoria.registrar("politica", "rechazada", detalle="; ".join(errores))
            return ["Cambio rechazado, sigo con la política anterior:"] + [f"  - {x}" for x in errores]
        cambios = [k for k in nuevos["ajustables"] if nuevos["ajustables"][k] != self.ajustables.get(k)]
        if nuevos["duenos"] != self.datos["duenos"]:
            cambios.append("duenos")
        if cambios:
            self.datos = nuevos
            auditoria.registrar("politica", "aplicada", detalle="cambió: " + ", ".join(cambios))
            return ["Política recargada. Cambió: " + ", ".join(cambios)]
        return []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--firmar", metavar="NOMBRE", help="firma la sección fija actual")
    args = ap.parse_args()
    try:
        datos = leer_yaml()
    except PoliticaInvalida as e:
        print(f"[FALLA] {e}")
        return 1
    errores = errores_de(datos)
    print("\n=== Política del asistente local de Teramorphosis ===\n")
    if errores:
        for x in errores:
            print(f"[FALLA] {x}")
        print("\nCorrige politica\\politica.yaml y vuelve a correr este script.")
        return 1
    print("[OK]    La política es válida")

    if args.firmar:
        CANDADO.write_text(json.dumps({"huella": huella(datos["fijas"]), "firmado_por": args.firmar,
                                       "fecha": datetime.now().strftime("%Y-%m-%d %H:%M")},
                                      ensure_ascii=False, indent=2), encoding="utf-8")
        import auditoria
        auditoria.registrar("politica", "aplicada", detalle=f"sección fija firmada por {args.firmar}")
        print(f"[OK]    Sección fija firmada por {args.firmar}")
    ok, msg = estado_firma(datos)
    print(("[OK]    " if ok else "[FALLA] ") + msg)

    f, a = datos["fijas"], datos["ajustables"]
    print("\nFIJAS (frontera de seguridad)")
    for k in sorted(f):
        print(f"  {k:<26} {f[k]}")
    print("\nAJUSTABLES (se validan y se aplican sin reiniciar)")
    for k in sorted(a):
        print(f"  {k:<26} {a[k]}")
    sin = [k for k, v in datos["duenos"].items() if not str(v).strip()]
    print("\nDUEÑOS")
    for k, v in datos["duenos"].items():
        print(f"  {k:<26} {v or '(SIN DUEÑO)'}")
    if sin:
        print(f"\n[AVISO] Categorías sin dueño: {', '.join(sin)}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
