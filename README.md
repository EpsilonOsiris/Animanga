# Animanga

Animador de mangas con modelos locales y ComfyUI.

*Local manga animator: import pages or a `.cbz`, detect panels and reading
order, animate each panel with a cheap Ken Burns pass (ffmpeg) or with Wan 2.2
image-to-video through your own ComfyUI, and export one video. Everything runs
on your machine. Docs are in Spanish for now.*

---

Animanga toma páginas de manga, encuentra las viñetas en orden de lectura,
anima cada una y arma un video. Todo corre en tu PC: usa tu ComfyUI para la
animación con IA y ffmpeg para todo lo demás. No sube nada a internet.

## Qué hace hoy (v0.1)

- **Importa** imágenes sueltas (`.png`, `.jpg`, `.webp`…) o capítulos `.cbz` / `.zip`.
- **Detecta viñetas** con OpenCV (medianiles blancos o negros) y calcula el **orden
  de lectura**: derecha → izquierda para manga, izquierda → derecha para cómic o manhwa.
- **Detecta globos de diálogo** para volver a ponerlos encima del clip animado, así
  las letras nunca se deforman.
- **Anima cada viñeta** con uno de tres modos:
  - **Ken Burns** (por defecto): zoom, paneo o temblor con ffmpeg. Rápido y sin GPU.
  - **Wan 2.2**: imagen a video con IA vía la API de ComfyUI.
  - **Fija**: la viñeta quieta el tiempo que digas.
- **Transiciones**: corte seco, fundido, destello, o **transición con IA** entre dos
  viñetas (Wan 2.2 primer y último cuadro).
- **Exporta** un `.mp4` al tamaño y fps que pidas.
- **UI web local** para revisar y corregir viñetas (dibujar, borrar, reordenar),
  elegir modo y prompt por viñeta, y renderizar.
- **Cuida la VRAM**: no mezcla motores en la GPU y no recarga Wan entre clips.

## Requisitos

- Python 3.10 o más nuevo.
- ffmpeg y ffprobe en el PATH.
- Para el modo Wan: ComfyUI corriendo con los modelos de [docs/modelos.md](docs/modelos.md).
  El modo Ken Burns funciona sin ComfyUI.
- Opcional: Ollama, solo para la función experimental de sugerir prompts.

## Instalación y arranque

**Windows**: doble clic en `run.bat` (o `powershell -ExecutionPolicy Bypass -File run.ps1`).

**Linux / macOS**:

```bash
./run.sh
```

La primera vez crea un entorno virtual en `.venv`, instala dependencias y copia
`config.example.yaml` a `config.yaml`. Luego abre http://127.0.0.1:8195.

Instalación manual:

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate   ·   Linux/macOS: source .venv/bin/activate
pip install -e .
cp config.example.yaml config.yaml   # y ajústalo
animanga serve
```

> Usa un entorno virtual propio. Instalarlo dentro del venv de ComfyUI puede
> chocar con su versión de OpenCV.

## Configuración

Todo lo que depende de tu máquina vive en `config.yaml` (no se sube al repo):
URLs de ComfyUI y Ollama, puerto, nombres de archivo de los modelos, perfil de
hardware y presets. Mira los comentarios de [config.example.yaml](config.example.yaml).
Lo que no pongas en tu `config.yaml` toma el valor del ejemplo.

Perfiles de video (`video.profile`):

| Perfil | Para | Notas |
|---|---|---|
| `wan22_14b_gguf` | GPUs de 16 GB | Wan 2.2 I2V A14B en GGUF Q4 + LightX2V. Presets `fast`, `balanced`, `quality`. |
| `wan22_5b` | GPUs de 8 a 12 GB | Wan 2.2 TI2V 5B. Sin transición A→B nativa (usa fundido). |

## Uso

### Desde la UI

1. Crea un proyecto subiendo páginas o un `.cbz`.
2. Revisa las viñetas: los números son el orden de lectura. Haz clic en una para
   editarla; arrastra sobre la página para dibujar una nueva.
3. Elige el modo de cada viñeta. Para Wan, escribe el movimiento en inglés con
   oraciones naturales (por ejemplo *"she slowly turns her head, hair moving in the
   wind, camera locked static"*). Si no escribes nada, se usa el prompt del config.
4. **Animar y exportar**. Los clips quedan en caché: si cambias una sola viñeta,
   solo se vuelve a generar esa.

### Desde la terminal

```bash
animanga check                              # revisa ffmpeg, ComfyUI, nodos, modelos y Ollama
animanga quick capitulo.cbz -o capitulo.mp4 # todo en un paso con Ken Burns
animanga quick capitulo.cbz --mode wan -o capitulo.mp4
animanga sample                             # genera páginas de prueba sintéticas
animanga serve --fake                       # UI sin GPU (Wan simulado), para probar
```

## Cómo probarlo en tu PC

1. Arranca ComfyUI como siempre y verifica que responde en la URL de tu config.
2. Corre `animanga check`. Todo debe salir `OK`; si algo dice `FALTA`, revisa
   [docs/modelos.md](docs/modelos.md) o ajusta los nombres en `config.yaml`.
3. Prueba primero sin IA: `animanga sample` y luego
   `animanga quick samples/sample_01.png -o prueba_kb.mp4`.
4. Luego una sola viñeta con Wan: abre la UI, crea un proyecto con
   `samples/sample_01.png`, borra todas las viñetas menos una, ponla en modo Wan
   y renderiza. Revisa que el globo se vea nítido encima del movimiento.
5. Prueba una transición con IA entre dos viñetas y el preset `quality`.

## Cómo funciona

```
páginas → importar (PNG) → detectar viñetas + orden → por viñeta:
    Ken Burns (ffmpeg zoompan)
    Wan 2.2 (ComfyUI: subir imagen → grafo I2V → SaveWEBM) → globos originales encima (ffmpeg overlay)
→ transiciones → normalizar al lienzo → exportar .mp4
```

Estructura del código:

| Módulo | Qué hace |
|---|---|
| `animanga/importer.py` | Imágenes y `.cbz`/`.zip` a PNG, con límites contra archivos maliciosos |
| `animanga/panels.py` | Detección de viñetas (corte X-Y + contornos), orden de lectura y globos |
| `animanga/kenburns.py` | Zoom, paneo y temblor con ffmpeg |
| `animanga/comfy/workflows.py` | Grafos de la API de ComfyUI para Wan 2.2 |
| `animanga/comfy/client.py` | Cliente HTTP de ComfyUI (`/prompt`, `/history`, `/view`, `/free`) |
| `animanga/comfy/fake.py` | ComfyUI falso para pruebas sin GPU |
| `animanga/engines.py` | Reglas de VRAM entre motores |
| `animanga/pipeline.py` | Viñetas → clips → video, con caché |
| `animanga/timeline.py` | Normalización y transiciones con ffmpeg |
| `animanga/server.py` + `web/` | API y UI web local |

## Pruebas

```bash
pip install -e ".[dev]"
pytest
```

Las pruebas usan un ComfyUI y un Ollama falsos y páginas dibujadas con código,
así que corren en cualquier máquina (y en CI) sin GPU ni modelos.

## Roadmap

- **Lectura de diálogos con Qwen3-VL** (Ollama): transcribir globos para
  subtítulos, traducción y narración con TTS. Interfaz en `animanga/vision/ollama.py`.
- **Sugerir prompts de movimiento** automáticamente para todas las viñetas
  (ya existe por viñeta, experimental).
- **Coloreado** de páginas en blanco y negro con SDXL + ControlNet (lineart) e
  IP-Adapter para mantener la paleta por personaje. Interfaz en `animanga/colorize.py`.
- Importar PDF.
- Música y efectos de sonido en la línea de tiempo.
- Continuar escenas largas encadenando desde el último cuadro.
- Editor de cajas más completo (mover y redimensionar).

## Contenido y licencias

- El código está bajo la licencia Apache 2.0 (ver [LICENSE](LICENSE)).
- Los modelos no vienen incluidos; cada uno tiene su propia licencia.
- Las imágenes de ejemplo y de pruebas se generan con código. No subas páginas
  de manga con derechos de autor a issues ni PRs.
- Usa Animanga con material que tengas derecho a adaptar.
