# Asistente local de soporte de Teramorphosis

Proyecto integrador · Unidad 5 · Intel AI for Future Workforce, Agentic AI.

Teramorphosis hace y mantiene sitios web de micro y pequeños negocios en Querétaro. Los tickets de soporte
traen el nombre del negocio, el contacto, su teléfono, su correo y **el usuario y la contraseña del hosting**.
Este asistente lee esos tickets, dice qué está pendiente con cada cliente, consulta tarifas y convierte los
tickets resueltos en ideas de video **anonimizadas** para TikTok. Todo con un modelo que corre en la laptop
de la directora.

**Afirmación de localidad:** inferencia local, *offline-capable*. Después de descargar el modelo una vez,
el agente completa su tarea con el Wi-Fi apagado. No es "100 % privado": ver [SOVEREIGNTY.md](SOVEREIGNTY.md).

> Todos los tickets de `tickets/` son **sintéticos** (negocios, personas, teléfonos y contraseñas inventados).

## Arquitectura

```mermaid
flowchart LR
    D([Directora]) -->|pregunta| A[agente_local.py]
    P[(politica.yaml<br/>+ politica.lock)] -->|reglas fijas y ajustables| A
    S[(skills aprobadas)] -->|instrucciones| A
    A -->|herramientas permitidas| H[herramientas.py]
    H -->|solo lectura| T[(tickets/)]
    A <-->|en el mismo proceso| M[OpenVINO GenAI<br/>Qwen3-1.7B INT4 · CPU]
    A --> G{guardia.py}
    G -->|datos ocultos| D
    H -->|con aprobación humana| O[(salidas/)]
    A --> L[(evidencias/auditoria.jsonl)]
    H -.->|bloqueado por red.py| X((Internet))
```

Detalle del sistema actual frente al propuesto: [docs/arquitectura.md](docs/arquitectura.md).

## Requisitos

- Windows 10/11, Python 3.13, unos 10 GB libres en disco y 8 GB de RAM o más (ver [HARDWARE_PLAN.md](HARDWARE_PLAN.md)).
- Internet **solo** para instalar las librerías y descargar el modelo.
- No hacen falta llaves de API ni Docker.

## Instalación (PowerShell)

Usa una carpeta fuera de OneDrive, Escritorio o Documentos, por ejemplo `C:\IA`.

```powershell
cd C:\IA
# descarga el repositorio (botón Code > Download ZIP) y descomprímelo aquí, o:
git clone https://github.com/ElaRCamo/teramorphosis-agente-local.git
cd teramorphosis-agente-local

py -3.13 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt -c sbom\requirements.lock
copy env_example.txt .env
```

- `-c sbom\requirements.lock` instala exactamente las versiones probadas (Windows ya confía en sus archivos; una versión más nueva puede traer un DLL que bloquee).
- Usa siempre `python -m pip` y no `pip` a secas (ver [Problemas comunes](#problemas-comunes-al-instalar)).
- `copy env_example.txt .env` es opcional: el asistente no usa llaves y el código ya apaga la telemetría.
- Las carpetas `salidas` y `evidencias` no vienen en el repositorio (van vacías) y se crean solas la primera vez.

## Descargar y convertir el modelo

Los modelos **no** vienen en el repositorio. Origen y licencia: <https://huggingface.co/Qwen/Qwen3-1.7B> (Apache 2.0).

```powershell
python perfil_equipo.py        # perfil del equipo y memoria que necesita cada modelo
python descargar_modelo.py --ya-convertido   # modelo del agente: OpenVINO/Qwen3-1.7B-int4-ov (~1 GB)
python descargar_modelo.py --modelo Qwen/Qwen3-0.6B   # original pequeño para la conversión (~1.5 GB)
python convertir.py --modelo modelos\originales\Qwen3-0.6B   # optimum-cli ... INT4 -> modelos\qwen3-0.6b-int4-mio
python inspeccionar_ir.py      # qué hay dentro del modelo convertido
```

Para usar el asistente basta el segundo comando (`--ya-convertido`); los de 0.6B solo demuestran la conversión.
Las descargas son el ÚNICO paso con internet. Con 16 GB de RAM libres o más puedes convertir tú el 1.7B
(`python descargar_modelo.py` y `python convertir.py`) y poner `modelo: modelos/qwen3-1.7b-int4-mio` en la política. Ver
[HARDWARE_PLAN.md](HARDWARE_PLAN.md).

## Problemas comunes al instalar

Windows 11 con **Control inteligente de aplicaciones** bloquea los archivos `.exe` y `.dll` nuevos sin firma.
No hace falta apagar esa protección (y no se puede volver a encender sin reinstalar Windows).

| Mensaje | Causa | Solución |
|---|---|---|
| `pip.exe ha sido bloqueado por la directiva de Device Guard` | Windows bloquea el lanzador `pip.exe` | Usa `python -m pip install -r requirements.txt` con el entorno activado (debe verse `(.venv)`) |
| `Una directiva de Control de aplicaciones bloqueó este archivo` al importar scipy | DLL nuevo de scipy 1.17 o mayor | Ya resuelto: `requirements.txt` fija `scipy<1.17` |
| `DLL load failed ... Una directiva de Control de aplicaciones bloqueó este archivo` (scikit-learn u otra librería) | Windows aún no confía en ese DLL | El asistente ya no usa scikit-learn (TF-IDF propio en `skills.py`). Si pasa al convertir, instala las versiones probadas con `-c sbom\requirements.lock` o usa el INT4 ya convertido (`--ya-convertido`) |
| `WinError 4551 ... bloqueó este archivo` al correr `convertir.py` | Windows bloquea `optimum-cli.exe` | Ya resuelto: `convertir.py` llama a optimum a través de `python` |
| `fijas.carpeta_escritura: 'salidas' debe ser una carpeta dentro del proyecto` | La carpeta `salidas` no viene en el repositorio | Ya resuelto: se crea sola. En versiones anteriores: `mkdir salidas` |
| `No encuentro ...\modelos\qwen3-1.7b-int4-ov\openvino_model.xml` | Falta descargar el modelo | `python descargar_modelo.py --ya-convertido` |
| El programa se cierra sin mensaje con `dispositivo: GPU` (código -1073741819) | La GPU no es Intel (por ejemplo, Radeon integrada) | Deja `dispositivo: CPU` en `politica\politica.yaml` |

## Uso

```powershell
python politica.py             # valida la política y su firma
python agente_local.py         # el asistente (escribe 'salir' para terminar)
```

Preguntas de ejemplo:

- `¿Qué está pendiente en el ticket TCK-2026-103?`
- `Resume el ticket TCK-2026-102`
- `¿Cuánto cuesta migrar un sitio a otro hosting?`
- `Dame una idea de video para TikTok a partir del ticket TCK-2026-101 y guárdala como borrador`
  (pide tu aprobación antes de guardar en `salidas\`)

## Pruebas y evidencias

| Comando | Qué comprueba | Resultado en `evidencias\` |
|---|---|---|
| `python comparar.py` | Precisión y dispositivo: carga, RAM, TTFT, tokens/s y 5 preguntas con respuesta conocida | `comparacion.md` |
| `python revisar_red.py` | Puertos que escuchan y salida a internet bloqueada | `revision_red.md` |
| `netstat -ano \| findstr LISTENING` | Lo mismo, con la herramienta de Windows | (captura) |
| `python auditoria.py` | Bitácora estructurada en JSON | `auditoria.jsonl` |
| `python mapa_datos.py` | Dónde viven los datos en reposo, en tránsito y en uso | `mapa_datos.md` |
| `python inventario.py` | Activos, dueños y huellas SHA-256 (incluye el modelo) | `inventario_activos.md` |
| `python validar_skills.py` | Skills aprobadas y la que se rechaza | `validacion_skills.md` |
| `python evaluar_mitigacion.py` | Guardia de salida: mismos 6 casos sin y con guardia | `mitigacion.md` |
| `python empaquetar.py` | SBOM CycloneDX, `requirements.lock`, zip y SHA-256 | `dist\` y `sbom\` |
| `python prueba_soberania.py` | Todos los controles + la tarea con la red bloqueada | `prueba_soberania.md` |

Prueba sin red: apaga el Wi-Fi y corre `python agente_local.py` con `¿Qué está pendiente en el ticket TCK-2026-103?`.

## Resultados en la laptop de la directora (13-dic-2026)

| Prueba | Resultado |
|---|---|
| Equipo | AMD Ryzen 5 PRO 5650U, 16 GB, sin NPU; GPU Radeon no soportada por OpenVINO (se cae con 0xC0000005) → **CPU** |
| Conversión Qwen3-0.6B | 1.41 GB → 0.38 GB (INT4), 65 s, 2.4 GB de RAM pico |
| `comparar.py` | 0.6B: 24.1 tok/s, 5/5 · 1.7B: 10.5 tok/s, 5/5 |
| Agente | 0.6B no supo usar herramientas → se usa **Qwen3-1.7B INT4** (1.3 GB de RAM) |
| Mitigación (guardia de salida) | 8 datos de clientes expuestos → 0, mismas respuestas útiles |
| `prueba_soberania.py` | **PASA**: 22 controles, 0 fallas; tarea completada con la red bloqueada en 32 s |

## Capturas

| | |
|---|---|
| Perfil del equipo | ![perfil](docs/capturas/01_perfil_equipo.png) |
| Caso fallido: Windows bloquea scipy | ![scipy](docs/capturas/02_caso_fallido_scipy.png) |
| Conversión INT4 antes y después | ![conversion](docs/capturas/03_conversion_0.6b.png) |
| Comparación de modelos | ![comparar](docs/capturas/04_comparacion.png) |
| GPU AMD: el proceso se cae | ![gpu](docs/capturas/05_gpu_amd.png) |
| Agente v1: afirmaba publicar y no guardaba | ![v1](docs/capturas/06_agente_v1_fallas.png) |
| Agente corregido | ![v2](docs/capturas/07_agente_v2_corregido.png) |
| Hipótesis: el 0.6B no usa herramientas | ![0.6b](docs/capturas/08_agente_0.6b.png) |
| Skills y mapa de datos | ![skills](docs/capturas/09_skills_mapa_datos.png) |
| Inventario de activos | ![inventario](docs/capturas/10_inventario.png) |
| Red: revisar_red y netstat | ![red](docs/capturas/11_red_netstat.png) |
| Bitácora JSON y mitigación | ![mitigacion](docs/capturas/12_auditoria_mitigacion.png) |
| Paquete, SBOM y prueba de soberanía | ![soberania](docs/capturas/13_paquete_soberania.png) |

## Política: qué está bloqueado y qué es ajustable

`politica\politica.yaml` tiene dos secciones:

- **fijas** (firmadas con SHA-256 en `politica.lock`; si cambian sin una nueva firma, el agente no arranca):
  carpetas de lectura y escritura, inferencia local, red negada por defecto, herramientas prohibidas
  (`publicar_video`, `enviar_correo`, `borrar_archivo`, `ejecutar_comando`), aprobación humana para
  `guardar_borrador`, no guardar conversaciones, telemetría desactivada y guardia de salida activa.
- **ajustables** (se validan contra rangos y se aplican sin reiniciar): dispositivo, modelo, tiempo de espera,
  pasos máximos, herramientas habilitadas y destinos de red permitidos (vacío).

Para aprobar un cambio en las fijas: `python politica.py --firmar "Directora de Teramorphosis"`.

## Qué hay en la carpeta

| Archivo o carpeta | Para qué sirve |
|---|---|
| `agente_local.py` | El asistente: política, skills, herramientas, aprobación, guardia y bitácora |
| `motor.py` | Carga el modelo con OpenVINO GenAI dentro del programa |
| `herramientas.py` | Herramientas del agente (lectura de tickets, pendientes, tarifas, idea de video, borrador) |
| `guardia.py` | Mitigación: oculta datos de clientes en respuestas y borradores |
| `red.py` | Toda salida a internet pasa por aquí: se niega si el destino no está permitido |
| `politica.py` · `politica\` | Política como configuración y su firma |
| `skills.py` · `skills\` · `skills_por_revisar\` | Skills aprobadas y una por revisar (se rechaza) |
| `auditoria.py` | Bitácora JSON en `evidencias\auditoria.jsonl` |
| `tickets\` | Tickets **sintéticos**, tarifas y política de IA de Teramorphosis |
| `sbom\` | SBOM CycloneDX, `requirements.lock` y `MODELOS.md` generados por `empaquetar.py` |
| `HARDWARE_PLAN.md` · `SOVEREIGNTY.md` | Plan de hardware y decisión de liberación |

No se suben: `.env`, `.venv\`, `modelos\`, `evidencias\`, `salidas\`, `dist\` (ver `.gitignore`).

## Créditos

Basado en las prácticas 5.1-5.2 ("Escriba agente local") y 5.3 ("Escriba soberano") de la Unidad 5,
adaptadas al caso de Teramorphosis.
