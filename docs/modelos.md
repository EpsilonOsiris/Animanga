# Modelos y nodos de ComfyUI

Animanga no incluye ni descarga modelos. Usa los que ya tengas en ComfyUI.
Esta guía dice qué necesita cada perfil, de dónde sacarlo y en qué carpeta va.
Los nombres de archivo de abajo son los que trae `config.example.yaml`; si los
tuyos se llaman distinto, cámbialos en `config.yaml` en la sección `models`.

Cuando termines, corre `animanga check`: consulta a ComfyUI y te dice qué falta.

> El modo **Ken Burns** (zoom y paneo con ffmpeg) no necesita nada de esto.
> Solo el modo **wan** usa ComfyUI.

## Requisitos generales

- ComfyUI reciente con los nodos nativos de Wan 2.2 (`WanImageToVideo`,
  `WanFirstLastFrameToVideo`, `Wan22ImageToVideoLatent`, `SaveWEBM`).
  Actualízalo si `animanga check` dice que faltan.
- ffmpeg y ffprobe en el PATH.

## Perfil `wan22_14b_gguf` (probado con 16 GB de VRAM)

Wan 2.2 imagen a video A14B, cuantizado en GGUF Q4_K_M, con las LoRAs LightX2V
para generar en 4 a 8 pasos. Es el perfil por defecto.

| Archivo | Carpeta de ComfyUI | Fuente |
|---|---|---|
| `Wan2.2-I2V-A14B-HighNoise-Q4_K_M.gguf` | `models/unet` (o `models/diffusion_models`) | Busca "Wan2.2-I2V-A14B GGUF" en Hugging Face (hay varias cuantizaciones de la comunidad) |
| `Wan2.2-I2V-A14B-LowNoise-Q4_K_M.gguf` | `models/unet` | mismo repo |
| `wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors` | `models/loras` | Paquete oficial de ComfyUI: `Comfy-Org/Wan_2.2_ComfyUI_Repackaged` |
| `wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors` | `models/loras` | mismo repo |
| `umt5_xxl_fp8_e4m3fn_scaled.safetensors` | `models/text_encoders` | `Comfy-Org/Wan_2.2_ComfyUI_Repackaged` |
| `wan_2.1_vae.safetensors` | `models/vae` | `Comfy-Org/Wan_2.2_ComfyUI_Repackaged` |

Nodo personalizado necesario: **ComfyUI-GGUF** (aporta `UnetLoaderGGUF`).
Instálalo con ComfyUI-Manager o clonándolo en `custom_nodes/`.

Presets (`video.preset`):

| Preset | LoRA LightX2V | Pasos (corte high/low) | CFG | Shift | Notas |
|---|---|---|---|---|---|
| `fast` | sí | 4 (2) | 1.0 | 5.0 | Borrador. Con movimiento fuerte puede emborronar caras. |
| `balanced` | sí | 8 (4) | 1.0 | 5.0 | Recomendado. Caras anime limpias. |
| `quality` | no | 20 (10) | 3.5 | 8.0 | Varias veces más lento. |

Reglas que el código ya respeta:
- Ancho y alto múltiplos de 16; el área sale de `video.resolution` (480p o 720p) y el aspecto, de la viñeta.
- Número de cuadros con la forma 4k+1 a 16 fps (33 = 2 s, 49 = 3 s, 81 = 5 s; máximo 81).

## Perfil `wan22_5b` (tarjetas de 8 a 12 GB)

Wan 2.2 TI2V 5B. Un solo modelo, más ligero y sin GGUF. No tiene transición
A→B nativa: las transiciones "con IA" se convierten en fundido normal.

| Archivo | Carpeta | Fuente |
|---|---|---|
| `wan2.2_ti2v_5B_fp16.safetensors` | `models/diffusion_models` | `Comfy-Org/Wan_2.2_ComfyUI_Repackaged` |
| `umt5_xxl_fp8_e4m3fn_scaled.safetensors` | `models/text_encoders` | mismo repo |
| `wan2.2_vae.safetensors` | `models/vae` | mismo repo |

Reglas: múltiplos de 32, 24 fps, hasta 121 cuadros.

## Compartir modelos entre instalaciones de ComfyUI

Si ya tienes los modelos en otra carpeta, no los dupliques: arranca ComfyUI con
`--extra-model-paths-config` apuntando a un `extra_model_paths.yaml` propio.
Ejemplo (las rutas son de ejemplo, usa las tuyas):

```yaml
mis_modelos:
    base_path: D:/modelos/ComfyUI/models
    checkpoints: checkpoints
    loras: loras
    vae: vae
    text_encoders: text_encoders
    unet: unet
    diffusion_models: unet
```

## Ollama (funciones experimentales)

Solo se usa para "Sugerir prompt con Ollama". Modelo por defecto:

```
ollama pull qwen3-vl:8b-instruct
```

Usa una variante *instruct*: las variantes *thinking* gastan miles de tokens
antes de responder el JSON. Puedes cambiar el modelo en `ollama.vision_model`.

## VRAM

Animanga nunca mezcla Wan, SDXL y Ollama con visión en la GPU a la vez. Al
cambiar de motor llama a `POST /free` de ComfyUI; entre dos clips seguidos de
Wan no libera, para no recargar el modelo en cada clip. Ollama con visión corre
con `keep_alive: 0`, así que suelta la VRAM al terminar.

## Licencias de los modelos

Cada modelo tiene su propia licencia; revísala en su página antes de usarlo.
Animanga solo enlaza a ellos y no redistribuye ningún peso.
