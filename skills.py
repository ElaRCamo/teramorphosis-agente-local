"""
Asistente local de Teramorphosis · Skills
--------------------------------
Una skill es una carpeta skills/<categoria>/<nombre>/ con un SKILL.md:

    ---
    name: pendientes-ticket
    description: qué hace y cuándo usarla
    categoria: soporte
    version: 1.0
    owner: quién responde por ella
    origen: de dónde viene
    herramientas: [revisar_pendientes]
    red: false
    aprobada: true
    recursos: [plantilla.md]
    ejemplos: ["¿Qué está pendiente en el TCK-2026-103?"]
    ---
    Instrucciones en Markdown...

Divulgación progresiva:
  nivel 1 · al arrancar solo se leen los metadatos (frontmatter) de cada skill;
  nivel 2 · si una skill es relevante, se cargan sus instrucciones;
  nivel 3 · sus recursos (plantillas) se cargan solo cuando la tarea los necesita.

Skills jerárquicas: primero se elige la categoría y luego la skill dentro de ella.
La selección compara la petición con la descripción y los ejemplos de cada skill usando TF-IDF
sobre raíces de palabras (en producción se usan embeddings, como en el RAG de la Unidad 4).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent
CARPETA = RAIZ / "skills"
PENDIENTES = RAIZ / "skills_por_revisar"
CAMPOS = ("name", "description", "categoria", "version", "owner", "origen", "herramientas", "red", "aprobada")
UMBRAL_CATEGORIA = 0.20
UMBRAL_SKILL = 0.20


@dataclass
class Skill:
    nombre: str
    descripcion: str
    categoria: str
    carpeta: Path
    meta: dict
    _cuerpo: str | None = field(default=None, repr=False)

    def instrucciones(self) -> str:          # nivel 2
        if self._cuerpo is None:
            self._cuerpo = leer_partes(self.carpeta / "SKILL.md")[1]
        return self._cuerpo

    def recursos(self) -> dict[str, str]:     # nivel 3
        return {r: (self.carpeta / r).read_text(encoding="utf-8")
                for r in (self.meta.get("recursos") or []) if (self.carpeta / r).is_file()}


def leer_partes(archivo: Path) -> tuple[dict, str]:
    """Separa el frontmatter YAML (entre dos líneas ---) del cuerpo en Markdown."""
    texto = archivo.read_text(encoding="utf-8")
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", texto, flags=re.DOTALL)
    if not m:
        return {}, texto
    try:
        meta = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        meta = {"_error_yaml": True}
    return (meta if isinstance(meta, dict) else {}), m.group(2).strip()


def validar(archivo: Path, politica, raiz: Path) -> list[str]:
    """Revisa estructura, metadatos, herramientas y red. Lista vacía = válida."""
    e: list[str] = []
    rel = archivo.parent.relative_to(raiz)
    if len(rel.parts) != 2:
        return [f"la carpeta debe ser {raiz.name}/<categoria>/<nombre>/SKILL.md (está en {rel})"]
    categoria, carpeta = rel.parts
    meta, cuerpo = leer_partes(archivo)
    if meta.get("_error_yaml") or not meta:
        return ["el frontmatter YAML falta o no se puede leer"]
    for c in CAMPOS:
        if c not in meta or meta[c] in (None, ""):
            e.append(f"falta el campo '{c}'")
    nombre = str(meta.get("name", ""))
    if nombre and nombre != carpeta:
        e.append(f"name '{nombre}' no coincide con la carpeta '{carpeta}'")
    if nombre and not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", nombre):
        e.append("name debe ir en minúsculas y con guiones (ej. lista-faltantes)")
    if meta.get("categoria") and meta["categoria"] != categoria:
        e.append(f"categoria '{meta['categoria']}' no coincide con la carpeta '{categoria}'")
    desc = str(meta.get("description", ""))
    if desc and not 20 <= len(desc) <= 300:
        e.append("description debe tener de 20 a 300 caracteres")
    if not re.fullmatch(r"\d+\.\d+(\.\d+)?", str(meta.get("version", ""))):
        e.append("version debe tener forma 1.0 o 1.0.0")
    if not cuerpo or len(cuerpo) > 4000:
        e.append("las instrucciones deben existir y medir menos de 4000 caracteres")
    if not isinstance(meta.get("red"), bool) or not isinstance(meta.get("aprobada"), bool):
        e.append("red y aprobada deben ser true o false")

    herramientas = meta.get("herramientas") or []
    if not isinstance(herramientas, list):
        e.append("herramientas debe ser una lista")
        herramientas = []
    prohibidas = set(politica.fijas["herramientas_prohibidas"])
    habilitadas = set(politica.ajustables["herramientas_habilitadas"])
    for h in herramientas:
        if h in prohibidas:
            e.append(f"pide '{h}', que está PROHIBIDA en la política")
        elif h not in habilitadas:
            e.append(f"pide '{h}', que no está registrada en este agente")
    if meta.get("red") is True:
        destinos = meta.get("destinos") or []
        permitidos = set(politica.ajustables["destinos_red_permitidos"] or [])
        if not destinos:
            e.append("declara red: true pero no lista sus destinos")
        for d in destinos:
            if d not in permitidos:
                e.append(f"quiere conectarse a '{d}', que no está en destinos_red_permitidos")
    if meta.get("ejemplos") is not None and not isinstance(meta.get("ejemplos"), list):
        e.append("ejemplos debe ser una lista de peticiones de ejemplo")
    for r in meta.get("recursos") or []:
        if not (archivo.parent / r).is_file():
            e.append(f"el recurso '{r}' no existe en la carpeta de la skill")
    return e


def revisar(politica, raiz: Path = CARPETA) -> list[tuple[Path, dict, list[str]]]:
    filas = []
    for archivo in sorted(raiz.glob("**/SKILL.md")):
        if any(p.startswith("_") for p in archivo.relative_to(raiz).parts[:-1]):
            continue  # _plantilla y similares no son skills
        errores = validar(archivo, politica, raiz)
        meta = leer_partes(archivo)[0]
        if not errores and meta.get("aprobada") is not True:
            errores = ["aprobada: false (falta la aprobación de una persona)"]
        filas.append((archivo, meta, errores))
    return filas


VACIAS = {"para", "como", "esta", "este", "estos", "tiene", "tienen", "hazme", "dame", "sobre", "desde",
          "cual", "cuales", "quiero", "puedo", "puede", "teramorphosis", "favor", "todos", "todas", "tambien"}


def raices(texto: str) -> list[str]:
    """Palabras de más de 3 letras, sin acentos, recortadas a 5 letras (como en buscar)."""
    import unicodedata
    texto = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    return [p[:5] for p in re.findall(r"[a-z]+", texto) if len(p) > 3 and p not in VACIAS]


def _vectorizador():
    from sklearn.feature_extraction.text import TfidfVectorizer
    return TfidfVectorizer(analyzer=raices)


class Biblioteca:
    """Índice de skills aprobadas. Al crearse solo lee metadatos (nivel 1)."""

    def __init__(self, politica) -> None:
        self.skills: list[Skill] = []
        self.rechazadas: list[tuple[str, list[str]]] = []
        for archivo, meta, errores in revisar(politica):
            nombre = meta.get("name") or archivo.parent.name
            if errores:
                self.rechazadas.append((nombre, errores))
                continue
            self.skills.append(Skill(nombre, str(meta["description"]), str(meta["categoria"]),
                                     archivo.parent, meta))
        self.categorias: dict[str, str] = {}
        for cat in sorted({s.categoria for s in self.skills}):
            meta, _ = leer_partes(CARPETA / cat / "_categoria.md") if (CARPETA / cat / "_categoria.md").exists() else ({}, "")
            self.categorias[cat] = str(meta.get("description", cat))
        self.caracteres_nivel1 = sum(len(s.nombre) + len(s.descripcion) for s in self.skills)

    def elegir(self, peticion: str) -> tuple[Skill | None, dict]:
        """Paso 1: categoría. Paso 2: skill dentro de la categoría. Solo propone; no ejecuta nada."""
        info = {"categoria": None, "puntaje_categoria": 0.0, "skill": None, "puntaje_skill": 0.0}
        if not self.skills:
            return None, info
        from sklearn.metrics.pairwise import cosine_similarity
        cats = list(self.categorias)
        frases = [(j, t) for j, s in enumerate(self.skills) for t in [s.descripcion] + [str(e) for e in s.meta.get("ejemplos") or []]]
        v = _vectorizador().fit([self.categorias[c] for c in cats] + [t for _, t in frases] + [peticion])
        q = v.transform([peticion])
        sim_cat = cosine_similarity(q, v.transform([self.categorias[c] for c in cats]))[0]
        sim_frase = cosine_similarity(q, v.transform([t for _, t in frases]))[0]
        sim_skill = [max([float(x) for (j, _), x in zip(frases, sim_frase) if j == k] or [0.0])
                     for k in range(len(self.skills))]
        # Puntaje de una categoría: su descripción o la de su skill más parecida, lo que sea mayor
        puntajes = [max([sim_cat[k]] + [sim_skill[j] for j, s in enumerate(self.skills) if s.categoria == c])
                    for k, c in enumerate(cats)]
        i = max(range(len(cats)), key=lambda k: puntajes[k])
        info.update(categoria=cats[i], puntaje_categoria=round(float(puntajes[i]), 3))
        if puntajes[i] < UMBRAL_CATEGORIA:
            return None, info
        candidatas = [(j, s) for j, s in enumerate(self.skills) if s.categoria == cats[i]]
        j, mejor = max(candidatas, key=lambda x: sim_skill[x[0]])
        info.update(skill=mejor.nombre, puntaje_skill=round(float(sim_skill[j]), 3))
        if sim_skill[j] < UMBRAL_SKILL:
            return None, info
        return mejor, info
