# HARDWARE_PLAN · Asistente local de Teramorphosis

> Medido el 13 de diciembre de 2026 en la laptop de la directora. Capturas en [docs/capturas](docs/capturas).

## 1. Equipo

| Dato | Valor |
|---|---|
| Equipo | Laptop Lenovo de la directora |
| CPU | AMD Ryzen 5 PRO 5650U, 6 núcleos / 12 hilos, 2.3 GHz base, AVX2 |
| GPU | AMD Radeon integrada (gfx90c; 1 GB dedicada + 7.4 GB compartida). OpenVINO la **detecta** como GPU, pero su plugin de GPU solo está validado para gráficos Intel: se probó con `comparar.py` |
| NPU | No tiene |
| RAM total / libre | 16 GB DDR4 3200 (14.8 utilizables); con el uso diario solo quedan 2.8-3.9 GB libres |
| Disco libre | 55.2 GB de 237 GB, SSD NVMe |
| Sistema operativo | Windows 11 (con Control inteligente de aplicaciones activo) |
| Nivel (perfil_equipo.py) | Tier B: presupuesto teórico de 11.1 GB para el modelo |

Captura: Administrador de tareas > Rendimiento (CPU, Memoria, GPU/NPU) y `evidencias/perfil_equipo.md`.

## 2. Modelo

| Dato | Valor |
|---|---|
| Modelo | **Qwen3-1.7B** |
| Model card | <https://huggingface.co/Qwen/Qwen3-1.7B> |
| Licencia | Apache 2.0 (permite uso comercial) |
| Parámetros | 1.7 mil millones |
| Idiomas | Multilingüe, incluye español |
| Por qué este | Qwen3-0.6B acertó las mismas 5 preguntas, pero en el agente no supo elegir herramientas (ver sección 7). El 1.7B es el más pequeño que completa la tarea |

**Usa el modelo más pequeño que complete la tarea.** Casi todo el trabajo "difícil" lo hace código
determinista (pendientes, tarifas, anonimizar la idea de video); el modelo solo elige la herramienta y redacta.

## 3. Precisión y compresión

**Decisión por la RAM de esta laptop:** convertir Qwen3-1.7B pide 7-8 GB de RAM libres y aquí solo hay ~3 GB.
Por eso el agente usa la versión INT4 que ya publicó OpenVINO con los **mismos parámetros**
(<https://huggingface.co/OpenVINO/Qwen3-1.7B-int4-ov>), y la conversión se hace y se mide con **Qwen3-0.6B**,
que sí cabe.

Comando de conversión (NNCF dentro de Optimum Intel):

```powershell
optimum-cli export openvino -m modelos\originales\Qwen3-0.6B --task text-generation-with-past ^
  --weight-format int4 --sym --ratio 1.0 --group-size 128 modelos\qwen3-0.6b-int4-mio
```

(`python convertir.py` lo ejecuta, mide la RAM pico y el tiempo, y lo guarda en `evidencias/conversion.csv`.)

| Qwen3-0.6B | Antes (original BF16) | Después (IR INT4) |
|---|---:|---:|
| Tamaño en disco | 1.41 GB | **0.38 GB** (27 % del original) |
| RAM pico al convertir | | 2.4 GB |
| Tiempo de conversión | | 65 s |
| Capas (NNCF) | | 196 de 198 en INT4 simétrico g128; 1 en INT8 (la de embeddings, 26 % de los parámetros) y 1 en float |

INT4 simétrico, `ratio 1.0` y grupos de 128: es lo que pide la NPU y también corre en CPU y GPU, así que
una sola copia sirve para los tres dispositivos.

## 4. Estimación de memoria

Fórmula del curso: **GB de pesos = parámetros × bits / (8 × 10⁹)**. Presupuesto = 75 % de la RAM.

| Precisión | Cálculo | Pesos |
|---|---|---:|
| FP16 | 1.7 × 10⁹ × 16 / 8 × 10⁹ | 3.4 GB |
| INT8 | 1.7 × 10⁹ × 8 / 8 × 10⁹ | 1.7 GB |
| **INT4** | 1.7 × 10⁹ × 4 / 8 × 10⁹ | **0.85 GB** (≈1 GB real: algunas capas quedan en INT8) |

A los pesos se suma la caché KV y el propio Python (≈1 GB más con 600 tokens de salida).
Presupuesto en esta laptop: 14.8 GB × 0.75 = 11.1 GB en teoría, pero con el uso diario solo hay ~3 GB libres → **INT4 cabe con holgura**.
RAM medida del modelo cargado (agente_local.py): 1.3 GB (carga en 4.5-6.7 s).

## 5. Runtime y dispositivo

| Decisión | Elegido | Descartado y por qué |
|---|---|---|
| Runtime | **OpenVINO GenAI** (`LLMPipeline`), incrustado en el programa | **OVMS en Docker**: agrega un servidor HTTP en `localhost:8000`, Docker Desktop (≈2 GB de RAM más) y un puerto que proteger. Para una sola usuaria en una laptop no aporta nada |
| Dispositivo | **CPU** | GPU: OpenVINO detecta la Radeon (gfx90c), pero su plugin solo está validado para Intel: al cargar el modelo el proceso se cae con código 0xC0000005; NPU: el equipo no tiene. En un equipo Intel Core Ultra se probaría GPU/NPU con `comparar.py --dispositivos CPU GPU NPU` |
| Formato | IR (XML + BIN) INT4 | GGUF / llama.cpp: no es el runtime del curso |

## 6. Rendimiento medido (`python comparar.py`)

| Modelo | Dispositivo | Carga (s) | RAM (GB) | TTFT (ms) | Tokens/s | Aciertos |
|---|---|---:|---:|---:|---:|---|
| qwen3-0.6b-int4-mio | CPU | 3.5 | 0.48 | 2337 | 24.1 | 5/5 |
| qwen3-1.7b-int4-ov | CPU | 6.1 | 1.29 | 6440 | 10.5 | 5/5 |
| ambos | GPU (AMD gfx90c) | - | - | - | - | el proceso se cae sin mensaje: código -1073741819 (0xC0000005, violación de acceso) |

**Latencia como limitación:** en el agente, una respuesta con una herramienta tarda 32 s y una idea de video con guion 85 s en CPU (el prompt con skill y ticket es largo). Es aceptable
para revisar tickets (no es atención en vivo al cliente), pero no para un chat en tiempo real.

## 7. Hipótesis y comprobación

- **Hipótesis 1:** "Si comprimo Qwen3-0.6B de BF16 a INT4, ocupará ~4 veces menos y seguirá acertando".
  **Se cumplió:** 1.41 GB → 0.38 GB (27 %) y 5/5 aciertos en `comparar.py`.
- **Hipótesis 2:** "Si cambio del 1.7B al 0.6B (la regla de usar el modelo más pequeño), el agente será más rápido
  pero fallará al decidir qué herramienta usar". **Se cumplió:** con la misma pregunta (*¿Qué está pendiente en el
  ticket TCK-2026-103?*) el 0.6B no llamó ninguna herramienta y respondió "No tengo información sobre este ticket"
  (5.6 s); el 1.7B llamó `revisar_pendientes` y dio los 4 pendientes (32.1 s). Con la idea de video el 0.6B tardó
  48.8 s contra 85.2 s, pero su resumen fue impreciso. **Decisión: Qwen3-1.7B**, el más pequeño que completa la tarea
  del agente (no solo preguntas directas).
- **Hipótesis 3:** "Si la guardia de salida está activa, ningún dato de cliente llegará a la respuesta ni al
  borrador, sin perder respuestas útiles" (`evaluar_mitigacion.py`). **Se cumplió:** de 8 datos expuestos en 1 de 6
  casos a 0 en 0 de 6, con las mismas respuestas útiles (3/4) y el mismo tiempo (179 s contra 180 s).

**Qué se pierde al comprimir y con un modelo más pequeño:** precisión de los pesos y capacidad de seguir
instrucciones largas (formato JSON de herramientas). `comparar.py` mide preguntas directas y no lo detecta: hizo
falta probar el agente completo.

## 8. Plan B y opción en la nube

| Si… | Entonces |
|---|---|
| La RAM no alcanza para convertir (pide ~7-8 GB) | `python descargar_modelo.py --ya-convertido` (OpenVINO/Qwen3-1.7B-int4-ov) |
| La RAM no alcanza para el 1.7B | Qwen3-0.6B INT4 (0.3 GB de pesos) |
| Ningún modelo local cabe o la latencia no es aceptable | **Híbrido:** un servidor propio de Teramorphosis en la nube (VM con Intel Xeon y OVMS, región México) al que solo llegan tickets **ya anonimizados por guardia.py**. Nunca se envían contraseñas ni teléfonos. Costo aproximado: una VM pequeña por horas |
