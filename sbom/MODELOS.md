# Modelos del asistente local de Teramorphosis v1.0.0

Los pesos NO van dentro del paquete. Se descargan con `python descargar_modelo.py`, se convierten con
`python convertir.py` y se verifican con su huella.

| Modelo | Uso | Origen | SHA-256 de openvino_model.bin |
|---|---|---|---|
| qwen3-1.7b-int4-ov | motor genai (OpenVINO GenAI) en CPU | https://huggingface.co/OpenVINO/Qwen3-1.7B-int4-ov | 2f15d719cab2e475444ff84d77d432ecf757e0ec5b93dc1b48710802f96ef34f |

Licencia de Qwen3: Apache 2.0. Equipo probado: ver HARDWARE_PLAN.md.
