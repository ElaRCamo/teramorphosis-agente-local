"""
Asistente local de Teramorphosis · Los dos caminos para que el agente use el modelo
---------------------------------------------------------------
- MotorGenAI: OpenVINO GenAI. El modelo se carga DENTRO de este programa.
  No hay servidor ni Docker; puedes elegir CPU, GPU o NPU.
- MotorOVMS:  OpenVINO Model Server. El modelo vive en un servidor aparte
  en Docker y el agente le habla por HTTP en localhost.

Los dos regresan lo mismo: el texto y sus métricas. Así el agente no
necesita saber cuál de los dos está usando.
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

import psutil

RAIZ = Path(__file__).resolve().parent
try:
    from dotenv import load_dotenv
    load_dotenv(RAIZ / ".env")
except ImportError:
    pass

GB = 1024 ** 3

# Los modelos viven en modelos/ dentro del proyecto (la carpeta no se sube a GitHub ni al paquete).
MODELOS = RAIZ / "modelos"


def limpiar(texto: str) -> str:
    """Quita el bloque <think>...</think> que Qwen3 puede generar."""
    texto = re.sub(r"<think>.*?</think>", "", texto, flags=re.DOTALL)
    return texto.replace("<think>", "").replace("</think>", "").strip()


def ram_proceso_gb() -> float:
    return psutil.Process().memory_info().rss / GB


class MotorGenAI:
    tipo = "genai"

    def __init__(self, ruta: str | Path, dispositivo: str = "CPU") -> None:
        import openvino_genai as ov_genai  # se importa aquí para que OVMS no lo necesite

        self.ruta = Path(ruta)
        if not (self.ruta / "openvino_model.xml").exists():
            raise FileNotFoundError(
                f"No encuentro {self.ruta / 'openvino_model.xml'}. "
                "Descarga y convierte el modelo: python descargar_modelo.py y python convertir.py")
        self.dispositivo = dispositivo.upper()
        self.nombre = self.ruta.name
        ram_antes = ram_proceso_gb()
        inicio = time.perf_counter()
        # La primera vez en GPU o NPU, OpenVINO compila el modelo para ese dispositivo:
        # tarda más. CACHE_DIR guarda esa compilación para la siguiente vez.
        cache = MODELOS / ".cache"
        self.pipe = ov_genai.LLMPipeline(str(self.ruta), self.dispositivo, CACHE_DIR=str(cache))
        self.segundos_carga = time.perf_counter() - inicio
        self.ram_modelo_gb = max(0.0, ram_proceso_gb() - ram_antes)
        self.tokenizer = self.pipe.get_tokenizer()
        self.ov_genai = ov_genai

    def _prompt(self, mensajes: list[dict]) -> str:
        try:  # Qwen3: apagamos el modo de razonamiento para responder más rápido
            return self.tokenizer.apply_chat_template(
                mensajes, add_generation_prompt=True, extra_context={"enable_thinking": False})
        except TypeError:  # versiones anteriores de OpenVINO GenAI
            mensajes = [dict(m) for m in mensajes]
            mensajes[-1]["content"] += " /no_think"
            return self.tokenizer.apply_chat_template(mensajes, add_generation_prompt=True)

    def chat(self, mensajes: list[dict], max_tokens: int = 600) -> tuple[str, dict]:
        config = self.ov_genai.GenerationConfig()
        config.max_new_tokens = max_tokens
        config.do_sample = False          # respuestas repetibles para poder comparar
        config.repetition_penalty = 1.1
        config.apply_chat_template = False  # ya aplicamos la plantilla en _prompt
        inicio = time.perf_counter()
        resultado = self.pipe.generate([self._prompt(mensajes)], config)
        segundos = time.perf_counter() - inicio
        pm = resultado.perf_metrics
        return limpiar(resultado.texts[0]), {
            "segundos": segundos,
            "tokens_entrada": pm.get_num_input_tokens(),
            "tokens_salida": pm.get_num_generated_tokens(),
            "ttft_ms": round(pm.get_ttft().mean, 1),
            "tokens_por_segundo": round(pm.get_throughput().mean, 1),
        }

    def describir(self) -> dict:
        return {"motor": "OpenVINO GenAI (dentro del programa)", "modelo": self.nombre,
                "dispositivo": self.dispositivo, "endpoint": "ninguno: sin red",
                "local": True, "segundos_carga": round(self.segundos_carga, 1),
                "ram_modelo_gb": round(self.ram_modelo_gb, 2)}


class MotorOVMS:
    tipo = "ovms"

    def __init__(self, url: str, modelo: str) -> None:
        import requests
        from urllib.parse import urlparse
        self.requests = requests
        self.url = url.rstrip("/")
        self.nombre = modelo
        self.dispositivo = "CPU (contenedor)"
        self.local = (urlparse(self.url).hostname or "") in ("localhost", "127.0.0.1", "::1")

    def chat(self, mensajes: list[dict], max_tokens: int = 600) -> tuple[str, dict]:
        cuerpo = {"model": self.nombre, "messages": mensajes, "temperature": 0, "max_tokens": max_tokens,
                  "stream": False, "chat_template_kwargs": {"enable_thinking": False}}
        inicio = time.perf_counter()
        r = self.requests.post(f"{self.url}/chat/completions", json=cuerpo, timeout=300)
        if r.status_code == 400 and "chat_template_kwargs" in r.text:
            cuerpo.pop("chat_template_kwargs")
            r = self.requests.post(f"{self.url}/chat/completions", json=cuerpo, timeout=300)
        segundos = time.perf_counter() - inicio
        r.raise_for_status()
        datos = r.json()
        uso = datos.get("usage") or {}
        texto = limpiar(datos["choices"][0]["message"].get("content") or "")
        salida = uso.get("completion_tokens") or max(1, len(texto) // 4)
        return texto, {"segundos": segundos, "tokens_entrada": uso.get("prompt_tokens", 0),
                       "tokens_salida": salida, "ttft_ms": None,
                       "tokens_por_segundo": round(salida / segundos, 1) if segundos else 0}

    def describir(self) -> dict:
        return {"motor": "OpenVINO Model Server (servidor aparte)", "modelo": self.nombre.split("/")[-1],
                "dispositivo": self.dispositivo, "endpoint": self.url, "local": self.local,
                "segundos_carga": None, "ram_modelo_gb": None}


def crear_motor(motor: str | None = None, modelo: str | None = None,
                dispositivo: str | None = None) -> MotorGenAI | MotorOVMS:
    """Crea el motor. Lo que no se indique se toma de .env o de los valores por defecto."""
    motor = (motor or os.getenv("MOTOR", "ovms")).lower()
    if motor == "ovms":
        return MotorOVMS(os.getenv("OVMS_URL", "http://localhost:8000/v3"),
                         modelo or os.getenv("OVMS_MODELO", "OpenVINO/Qwen3-1.7B-int4-ov"))
    ruta = Path(modelo or os.getenv("MODELO_DIR", "qwen3-0.6b-int4"))
    if not ruta.is_absolute():
        ruta = MODELOS / ruta
    return MotorGenAI(ruta, dispositivo or os.getenv("DISPOSITIVO", "CPU"))


def crear_desde_politica(politica) -> MotorGenAI | MotorOVMS:
    """El motor, el modelo y el dispositivo salen de la política (sección ajustables)."""
    a = politica.ajustables
    if a["motor"] == "ovms":
        return MotorOVMS(a["ovms_url"], a["ovms_modelo"])
    ruta = Path(a["modelo"])
    if not ruta.is_absolute():
        ruta = (RAIZ / ruta).resolve()
    return MotorGenAI(ruta, a["dispositivo"])
