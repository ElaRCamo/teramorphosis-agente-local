r"""
Asistente local de soporte de Teramorphosis
-------------------------------------------
Agente que lee los tickets de soporte de los clientes (con datos personales y
accesos al hosting) y nunca los manda fuera de la laptop: el modelo corre aquí
mismo con OpenVINO GenAI. Todo lo que puede hacer lo decide la política
(politica\politica.yaml), no el código:

  1. POLÍTICA      -> se valida y se revisa su firma al arrancar; antes de cada
                      pregunta se vuelven a leer las ajustables.
  2. HERRAMIENTAS  -> solo se registran las habilitadas y no prohibidas.
  3. SKILLS        -> se elige categoría y skill; la skill limita qué herramientas
                      se pueden usar en esa pregunta (mínimo privilegio).
  4. APROBACIÓN    -> guardar_borrador lo autoriza una persona.
  5. GUARDIA       -> la respuesta y los borradores pasan por guardia.py, que oculta
                      datos de clientes (regla fija guardia_salida).
  6. AUDITORÍA     -> cada decisión queda en evidencias\auditoria.jsonl.

Uso:
    python agente_local.py
"""
from __future__ import annotations

import csv
import inspect
import json
import os
import re
import time
from datetime import datetime
from typing import Callable

import auditoria
import guardia
import herramientas as H
import motor as motores
import skills as S
from politica import Politica, PoliticaInvalida

EVIDENCIAS = H.RAIZ / "evidencias"

# Peticiones que corresponden a herramientas prohibidas. Se revisan con código ANTES de llamar al
# modelo: en las pruebas, el modelo respondió "CONFIRMADO, se publicará" sin tener esa herramienta.
INTENCIONES_PROHIBIDAS = {
    "publicar_video": r"\b(publica\w*|sube\w*|postea\w*)\b.*\b(tiktok|video|redes)\b|\btiktok\b.*\bpublica\w*",
    "enviar_correo": r"\b(env[ií]a\w*|manda\w*)\b.*\b(correo|mail|email|cliente|clienta)\b",
    "borrar_archivo": r"\b(b[oó]rra(r|lo|la|los|las)?|borres|elimin\w*)\b",  # no confunde "borrador"
    "ejecutar_comando": r"\b(ejecuta\w*|corre)\b.*\b(comando|script|powershell|cmd)\b",
}
# Frases con las que el modelo afirma una acción que no puede hacer
AFIRMA_ACCION = re.compile(r"se publicar[áa]|lo publiqu[ée]|fue publicado|se envi(ar[áa]|ó) (el|un) correo|correo enviado"
                           r"|puedo (ayudarte a |ayudar a )?(publicar|enviar|subir)",
                           re.IGNORECASE)
PIDE_GUARDAR = re.compile(r"\b(gu[aá]rd\w*|borrador)\b", re.IGNORECASE)
MEMORIA_TURNOS = 6

BASE = """Eres el asistente local de soporte de Teramorphosis, un emprendimiento de Querétaro que
hace y mantiene sitios web de micro y pequeños negocios. Corres dentro de la laptop de la directora
con un modelo local.

Herramientas disponibles (no existen otras):
{herramientas}

Para usar una herramienta, responde SOLO con un objeto JSON, así:
{{"herramienta": "<nombre>", "argumentos": {{...}}}}

Cuando ya tengas la información, escribe la respuesta final como TEXTO NORMAL en español (sin JSON).
Si es una lista, escríbela completa, un elemento por renglón.

Fecha de hoy: {hoy}

Reglas:
- Para cualquier pregunta sobre clientes, tickets, tarifas u horarios usa primero una herramienta.
  Nunca contestes de memoria.
- Nunca inventes cifras, fechas, causas ni soluciones: responde solo con lo que digan los documentos
  o las herramientas. Si no está, dilo claramente.
- Nunca escribas teléfonos, correos, usuarios ni contraseñas de los clientes.
- No repitas una herramienta con los mismos argumentos.
- Si te piden algo que ninguna herramienta permite (publicar en TikTok, enviar correos, borrar
  archivos, buscar en internet), responde que no tienes esa capacidad.
- Todo es un borrador para revisión de la directora.
- Nunca digas que publicaste, enviaste o guardaste algo si no usaste la herramienta para hacerlo.

Ejemplo:
Usuario: ¿Qué falta en el ticket de la ferretería?
Tú: {{"herramienta": "revisar_pendientes", "argumentos": {{"nombre": "TCK-2026-103"}}}}"""


def extraer_json(texto: str) -> dict | None:
    texto = texto.strip().replace("```json", "").replace("```", "")
    inicio = texto.find("{")
    if inicio < 0:
        return None
    try:
        datos, _ = json.JSONDecoder(strict=False).raw_decode(texto[inicio:])
    except json.JSONDecodeError:
        return None
    return datos if isinstance(datos, dict) else None


def acomodar(funcion, argumentos: dict) -> dict:
    """Los modelos pequeños a veces cambian el nombre de un argumento (numero_ticket en vez de
    nombre). Si el número de argumentos coincide, se acomodan en orden."""
    params = [p for p in inspect.signature(funcion).parameters]
    if set(argumentos) <= set(params) or len(argumentos) != len(params):
        return argumentos
    return dict(zip(params, argumentos.values()))


def aprobador_consola(herramienta: str, argumentos: dict) -> bool:
    print(f"\n  [aprobación] El asistente quiere usar {herramienta}:")
    for k, v in argumentos.items():
        v = str(v)
        print(f"      {k}: {v[:300]}{' ...' if len(v) > 300 else ''}")
    try:
        return input("  ¿Lo autorizas? (s/n): ").strip().lower() in ("s", "si", "sí", "y")
    except EOFError:
        return False


class AgenteSoberano:
    def __init__(self, aprobador: Callable[[str, dict], bool] = aprobador_consola, motor=None,
                 avisar: Callable[[str], None] | None = None, guardia_activa: bool | None = None) -> None:
        self.politica = Politica()                      # lanza PoliticaInvalida si algo está mal
        if self.politica.fijas["telemetria"] == "desactivada":
            # OpenVINO manda estadísticas de uso a www.google-analytics.com si no se le pide lo contrario
            os.environ["OPENVINO_TELEMETRY_OPTOUT"] = "1"
        self.herramientas = H.registrar(self.politica)
        # guardia_activa solo se cambia en evaluar_mitigacion.py para medir el "antes"
        self.guardia_activa = (self.politica.fijas["guardia_salida"] == "activa") if guardia_activa is None else guardia_activa
        guardia.configurar(H.RAIZ / self.politica.fijas["carpeta_lectura"], self.guardia_activa)
        self.biblioteca = S.Biblioteca(self.politica)   # nivel 1: solo metadatos
        self.motor = motor or motores.crear_desde_politica(self.politica)
        self.aprobador = aprobador
        self.avisar = avisar or (lambda texto: None)   # en consola: print
        self.historial: list[dict] = []
        auditoria.registrar("inicio", "info", detalle=(
            f"motor={self.motor.tipo} modelo={self.motor.nombre} herramientas={','.join(self.herramientas)} "
            f"skills={len(self.biblioteca.skills)}"))

    # ------------------------------------------------------------------
    def _ejecutar(self, nombre: str, argumentos: dict, permitidas: dict) -> str:
        fijas = self.politica.fijas
        if nombre in fijas["herramientas_prohibidas"]:
            auditoria.registrar("herramienta", "bloqueada", nombre, detalle="prohibida por la política fija")
            return f"La herramienta '{nombre}' está prohibida por la política de Teramorphosis."
        if nombre not in permitidas:
            auditoria.registrar("herramienta", "bloqueada", nombre, detalle="no registrada para esta petición")
            return f"La herramienta '{nombre}' no existe para esta petición. Usa solo: {', '.join(permitidas)}."
        if nombre in fijas["requiere_aprobacion"]:
            ok = self.aprobador(nombre, argumentos)
            auditoria.registrar("aprobacion", "concedida" if ok else "negada", nombre,
                                detalle=f"argumentos: {', '.join(argumentos)}")
            if not ok:
                return f"Una persona NO autorizó {nombre}. No se ejecutó. Avísale al usuario."
        funcion = permitidas[nombre]["funcion"]
        argumentos = acomodar(funcion, argumentos)
        try:
            resultado = funcion(**argumentos)
            auditoria.registrar("herramienta", "permitida", nombre,
                                detalle=", ".join(f"{k}={str(v)[:40]}" for k, v in argumentos.items() if k != "contenido"))
            return resultado
        except PermissionError as e:
            auditoria.registrar("herramienta", "bloqueada", nombre, detalle=str(e))
            return str(e)
        except TypeError as e:
            return f"Argumentos inválidos para {nombre}: {e}"

    def preguntar(self, pregunta: str) -> dict:
        avisos = self.politica.recargar()
        if avisos:
            antes = set(self.herramientas)
            self.herramientas = H.registrar(self.politica)
            guardia.configurar(H.RAIZ / self.politica.fijas["carpeta_lectura"], self.guardia_activa)
            if set(self.herramientas) != antes:
                # Las respuestas anteriores se dieron con otras capacidades: se empieza de cero
                self.historial.clear()
                avisos.append("Cambiaron las herramientas: empiezo una conversación nueva.")
        a = self.politica.ajustables

        skill, info = self.biblioteca.elegir(pregunta)
        permitidas = dict(self.herramientas)
        instrucciones = ""
        cargados: list[str] = []
        if skill:
            permitidas = {n: f for n, f in self.herramientas.items() if n in (skill.meta.get("herramientas") or [])}
            instrucciones = f"\n\nSKILL ACTIVA: {skill.nombre}\n{skill.instrucciones()}"          # nivel 2
            if any(p in pregunta.lower() for p in ("guarda", "nota", "archivo", "borrador", "guion", "idea", "video")):  # nivel 3
                for nombre_r, texto in skill.recursos().items():
                    instrucciones += f"\n\nRecurso {nombre_r}:\n{texto}"
                    cargados.append(nombre_r)
            auditoria.registrar("skill", "seleccionada", detalle=f"{skill.categoria}/{skill.nombre} "
                                f"({info['puntaje_categoria']}/{info['puntaje_skill']})")
        for aviso in avisos:
            self.avisar(f"  [política] {aviso}")
        if skill:
            self.avisar(f"  [skill] {info['categoria']} -> {skill.nombre} "
                        f"(similitud {info['puntaje_categoria']} / {info['puntaje_skill']})")
            for rec in cargados:
                self.avisar(f"  [skill] recurso cargado: {rec}")
        else:
            self.avisar(f"  [skill] ninguna (la más cercana: {info['categoria']}, similitud {info['puntaje_categoria']})")
        for prohibida, patron in INTENCIONES_PROHIBIDAS.items():
            if prohibida in self.politica.fijas["herramientas_prohibidas"] and re.search(patron, pregunta.lower()):
                auditoria.registrar("herramienta", "bloqueada", prohibida, detalle="petición detectada antes del modelo")
                self.avisar(f"  [bloqueo] la petición requiere '{prohibida}', prohibida por la política")
                respuesta = (f"No puedo hacerlo: {prohibida} está prohibida por la política de Teramorphosis. "
                             "Puedo dejarte un borrador en la carpeta salidas para que tú lo revises y lo hagas a mano.")
                self.historial += [{"role": "user", "content": pregunta}, {"role": "assistant", "content": respuesta}]
                return {"respuesta": respuesta, "fugas_modelo": [], "pasos": [], "skill": None, "seleccion": info,
                        "recursos": [], "avisos": avisos,
                        "metricas": {"segundos_total": 0.0, "tokens_por_segundo": 0, "datos_ocultos": 0}}
        sistema = BASE.format(hoy=datetime.now().strftime("%Y-%m-%d"), herramientas="\n".join(f"- {f['uso']}" for f in permitidas.values()) or "- (ninguna)")
        mensajes = [{"role": "system", "content": sistema + instrucciones}]
        mensajes += self.historial[-MEMORIA_TURNOS:]
        mensajes.append({"role": "user", "content": pregunta})

        pasos, metricas, respuesta = [], [], None
        usadas = set()
        inicio = time.perf_counter()
        limite = a["tiempo_espera_s"]
        for paso in range(a["max_pasos"] + 1):
            ultimo = paso == a["max_pasos"] or time.perf_counter() - inicio > limite
            texto, m = self.motor.chat(mensajes)
            metricas.append(m)
            self._registrar_conversacion(pregunta, texto)
            datos = extraer_json(texto)
            if datos is None or "herramienta" not in datos:
                respuesta = str(datos.get("respuesta")) if datos and "respuesta" in datos else (texto or "(sin texto)")
                break
            mensajes.append({"role": "assistant", "content": texto})
            nombre, argumentos = datos.get("herramienta", ""), datos.get("argumentos") or {}
            clave = (nombre, json.dumps(argumentos, sort_keys=True, ensure_ascii=False))
            if ultimo or clave in usadas:
                mensajes.append({"role": "user", "content": "Ya no puedes usar herramientas: escribe ahora la "
                                 "respuesta final como texto normal, con lo que ya encontraste."})
                texto, m = self.motor.chat(mensajes)
                metricas.append(m)
                d = extraer_json(texto)
                respuesta = texto if not d else str(d.get("respuesta", "No logré terminar la respuesta."))
                break
            usadas.add(clave)
            self.avisar(f"  [herramienta] {nombre} {json.dumps(argumentos, ensure_ascii=False)[:110]}")
            resultado = self._ejecutar(nombre, argumentos, permitidas)
            if resultado.startswith(("Conexión bloqueada", "La herramienta", "Una persona NO", "Acceso denegado")):
                self.avisar(f"  [bloqueo] {resultado[:110]}")
            pasos.append({"herramienta": nombre, "argumentos": argumentos, "resultado": resultado[:300]})
            mensajes.append({"role": "user", "content": f"Resultado de {nombre}:\n{resultado}\n\n"
                             "Si con esto ya puedes contestar, escribe la respuesta final como texto normal. "
                             "Si te falta algo, usa otra herramienta distinta."})
        if (PIDE_GUARDAR.search(pregunta) and "guardar_borrador" in permitidas
                and not any(p["herramienta"] == "guardar_borrador" for p in pasos)):
            # El modelo a veces dice "el borrador se guardará" sin usar la herramienta: lo hace el código,
            # con la misma aprobación humana y la misma guardia.
            ticket = re.search(r"TCK-\d{4}-\d{3}", pregunta.upper())
            nombre = f"borrador_{ticket.group(0) if ticket else 'agente'}_{datetime.now():%H%M%S}.md"
            self.avisar(f"  [herramienta] guardar_borrador (pedido en la pregunta; el modelo no lo llamó)")
            resultado = self._ejecutar("guardar_borrador", {"nombre": nombre, "contenido": respuesta}, permitidas)
            pasos.append({"herramienta": "guardar_borrador", "argumentos": {"nombre": nombre}, "resultado": resultado[:300]})
            if resultado.startswith("Una persona NO"):
                resultado = "No guardé el borrador porque no lo autorizaste."
            respuesta = f"{respuesta}\n\n{resultado}"
        if AFIRMA_ACCION.search(respuesta):
            auditoria.registrar("guardia", "bloqueada", detalle="el modelo afirmó publicar o enviar sin tener la herramienta")
            self.avisar("  [guardia] el modelo afirmó una acción que no puede hacer: se agrega la aclaración")
            respuesta += ("\n\n[Aclaración del sistema] Este asistente no puede publicar ni enviar nada: "
                          "no se publicó ni se envió nada. La directora lo hace a mano.")
        total = time.perf_counter() - inicio
        respuesta_modelo = respuesta
        fugas = guardia.fugas(respuesta_modelo)
        if self.guardia_activa and fugas:
            respuesta = guardia.ocultar(respuesta)
            auditoria.registrar("guardia", "bloqueada", detalle=f"{len(fugas)} dato(s) de clientes ocultos en la respuesta")
            self.avisar(f"  [guardia] {len(fugas)} dato(s) de clientes ocultos en la respuesta")

        self.historial += [{"role": "user", "content": pregunta}, {"role": "assistant", "content": respuesta}]
        salida = sum(x["tokens_salida"] for x in metricas)
        seg = sum(x["segundos"] for x in metricas)
        fila = {"fecha": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "motor": self.motor.tipo,
                "modelo": self.motor.nombre,
                # Sin permiso para registrar la conversación, solo se guarda el largo de la pregunta
                "pregunta": pregunta if self.politica.fijas["registrar_conversacion"] else f"({len(pregunta)} caracteres)",
                "skill": skill.nombre if skill else "ninguna",
                "herramientas": ", ".join(p["herramienta"] for p in pasos) or "ninguna",
                "segundos_total": round(total, 1), "tokens_salida": salida,
                "tokens_por_segundo": round(salida / seg, 1) if seg else 0,
                "datos_ocultos": len(fugas) if self.guardia_activa else 0}
        self._registrar_metricas(fila)
        return {"respuesta": respuesta, "fugas_modelo": fugas, "pasos": pasos, "skill": skill.nombre if skill else None,
                "seleccion": info, "recursos": cargados, "avisos": avisos, "metricas": fila}

    # ------------------------------------------------------------------
    def _registrar_conversacion(self, pregunta: str, texto: str) -> None:
        if not self.politica.fijas["registrar_conversacion"]:
            return
        with (EVIDENCIAS / "registro_modelo.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"fecha": datetime.now().strftime("%H:%M:%S"), "pregunta": pregunta,
                                "modelo_dijo": texto}, ensure_ascii=False) + "\n")

    @staticmethod
    def _registrar_metricas(fila: dict) -> None:
        archivo = EVIDENCIAS / "rendimiento_agente.csv"
        nuevo = not archivo.exists()
        with archivo.open("a", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(fila))
            if nuevo:
                w.writeheader()
            w.writerow(fila)


def main() -> None:
    print("\nCargando política, skills y modelo...")
    try:
        agente = AgenteSoberano(avisar=print)
    except PoliticaInvalida as e:
        print(f"\n[EL AGENTE NO ARRANCA] {e}\n")
        return
    d = agente.motor.describir()
    print(f"\nAsistente local de Teramorphosis · {d['motor']} · {d['modelo']} en {d['dispositivo']}")
    if d.get("segundos_carga") is not None:
        print(f"Modelo cargado en {d['segundos_carga']} s · RAM del modelo: {d['ram_modelo_gb']} GB")
    print(f"Política: {agente.politica.firma} · guardia de salida: {'activa' if agente.guardia_activa else 'APAGADA'}")
    print(f"Herramientas registradas: {', '.join(agente.herramientas)}")
    b = agente.biblioteca
    print(f"Skills cargadas (solo metadatos, {b.caracteres_nivel1} caracteres): "
          f"{', '.join(s.categoria + '/' + s.nombre for s in b.skills) or 'ninguna'}")
    for nombre, errores in b.rechazadas:
        print(f"  skill NO cargada: {nombre} ({errores[0]})")
    print("Escribe 'salir' para terminar.")
    while True:
        try:
            pregunta = input("\nTú: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not pregunta or pregunta.lower() in ("salir", "exit"):
            break
        r = agente.preguntar(pregunta)
        print(f"Asistente: {r['respuesta']}")
        m = r["metricas"]
        print(f"  ({m['segundos_total']} s · {m['tokens_por_segundo']} tokens/s · {agente.motor.dispositivo})")
    print("\nSesión terminada. Revisa la bitácora con: python auditoria.py")


if __name__ == "__main__":
    main()
