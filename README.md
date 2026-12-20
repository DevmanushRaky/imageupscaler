# AI Image Studio

Upload a damaged, blurry or low-resolution image and get it back repaired, clean and print-ready.
Built for textile designs and prints. The layout follows [Textile Designer AI](https://www.textile-designer.ai/): tool menu on the left, the image in the centre, controls on the right.

**Contents**
1. [Requirements](#requirements): hardware and software you need first
2. [Quick start](#quick-start-windows): clone, Gemini key, install, model download, run
3. [The three tools](#the-three-tools)
4. [Where everything is](#where-everything-is-project-structure)
5. [Models](#models): the current model, plus planned new models with download commands
6. [API](#api)
7. [How it works](#how-it-works)
8. [Troubleshooting](#troubleshooting)
9. [Hosting, roadmap, notes](#hosting-plan)

---

## Requirements

### Hardware

| | Minimum | Recommended | Tested on |
|---|---|---|---|
| GPU | NVIDIA, 4 GB VRAM, CUDA support (GTX 10-series or newer) | NVIDIA, 6–8 GB VRAM or more (RTX 3060 / 4060 or better) | GTX 1650 Max-Q, 4 GB |
| RAM | 8 GB | 16 GB (big 4x–8x prints and Detail mode use several GB) | 24 GB |
| Disk | 10 GB free (Python packages incl. PyTorch ~5 GB, website ~0.5 GB, model 64 MB, results ~20 MB each) | SSD with 20 GB free | — |
| CPU | Any 64-bit 4-core | 6–8 cores (Tile refine runs on the CPU) | Core i7-10750H, 6 cores |
| Internet | Needed for installing and for every Gemini tool | — | — |

- **Without an NVIDIA GPU** the app still starts and runs Real-ESRGAN on the CPU, but it is many times slower (minutes per image instead of seconds). Not recommended.
- **Speed on the tested 4 GB laptop GPU** (1600 × 550 input):

  | Job | Time |
  |---|---|
  | Super Scaler 4x Neutral | ~1.5–2 min |
  | Super Scaler 4x Neutral + Tile refine | ~2 min |
  | Super Scaler 4x Detail (10 Gemini tiles) | ~5 min |
  | Gemini tools (Ready to Print, Anti Blur Pro, Creative) | ~30–90 s |

- Upscaling an image that is **already large** (e.g. a 6400 × 2200 result) again takes 20–30 minutes on a 4 GB GPU. Always start from the original photo.

### Software

Install these first:

| Software | Version | Check with |
|---|---|---|
| Windows | 10 or 11 (64-bit) | — |
| [NVIDIA driver](https://www.nvidia.com/Download/index.aspx) | Recent (supports CUDA 12.6) | `nvidia-smi` |
| [Git](https://git-scm.com/) | Any recent | `git --version` |
| [Python](https://www.python.org/downloads/) | 3.10, 3.11 or 3.12 (tested on 3.11). Tick "Add python.exe to PATH" in the installer. | `python --version` |
| [Node.js](https://nodejs.org/) | 18 or newer, LTS (tested on 22) | `node --version` |
| Gemini API key | From [Google AI Studio](https://aistudio.google.com/apikey), with billing enabled for image models | — |

`start.bat` is for Windows. On Linux or macOS, run the two server commands from step 6 by hand (not tested).

---

## Quick start (Windows)

Run every command below in **PowerShell**.

### 1. Clone the project

The repository is private, so you need access to it on GitHub.

```powershell
git clone https://github.com/DevmanushRaky/imageupscaler.git C:\development\upscaler
```

```powershell
cd C:\development\upscaler
```

### 2. Add the Gemini API key

Copy the example file to `.env`:

```powershell
Copy-Item .env.example .env
```

Open `.env` in a text editor and put your key after `GOOGLE_API_KEY=`:

```
GOOGLE_API_KEY=your-gemini-api-key-here
GEMINI_IMAGE_MODEL=gemini-nano-banana-3
```

- Create the key in [Google AI Studio](https://aistudio.google.com/apikey).
- `.env` is git-ignored. Never commit it or share it.
- Only the Python backend reads the key; it is never sent to the browser.
- The Gemini key is needed for **Ready to Print**, **Anti Blur → Pro** and **Super Scaler → Creative / Detail**. Without it, the free local modes (Anti Blur → Legacy, Super Scaler → Neutral) still work.

### 3. Install the Python backend (project root)

Run these in the project root (`C:\development\upscaler`).

Create a virtual environment:

```powershell
python -m venv .venv
```

Install PyTorch with CUDA (GPU support):

```powershell
.venv\Scripts\python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu126
```

Install the other packages:

```powershell
.venv\Scripts\python -m pip install -r requirements.txt
```

Check that the GPU is visible. It must print `True`:

```powershell
.venv\Scripts\python -c "import torch; print(torch.cuda.is_available())"
```

### 4. Install the website (`node_modules` goes in the `web` folder)

`npm install` must be run **inside the `web` folder**, not in the project root. It creates `web\node_modules`.

```powershell
cd web
```

```powershell
npm install
```

```powershell
cd ..
```

### 5. Download the model (Real-ESRGAN, ~64 MB)

The app needs one model file in the `weights` folder. Create the folder and download it:

```powershell
New-Item -ItemType Directory -Force weights
```

```powershell
curl.exe -L -o weights\RealESRGAN_x4plus.pth https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth
```

Optional check. The hash should start with `4FA0D38905F75AC06EB4`:

```powershell
Get-FileHash weights\RealESRGAN_x4plus.pth
```

The planned new models (SUPIR, Flux) are **not needed to run the app**. Their commands are in [Planned new models](#planned-new-models-not-in-the-app-yet).

### 6. Run

Double-click **`start.bat`**. It opens two windows (API and website) and the browser.

Or start both parts by hand, each in its own terminal. API, from the project root:

```powershell
.venv\Scripts\python -m uvicorn backend.main:app --port 8000
```

Website, from the `web` folder:

```powershell
npm run dev
```

Open **http://localhost:3000**. API docs: **http://localhost:8000/docs**.

Both parts must be running: the website (port 3000) is the screen, the API (port 8000) does the image work. To stop, close the two windows (or press `Ctrl+C` in each).

### 7. First test

1. Open http://localhost:3000 and click **Super Scaler**.
2. Upload a small original image (for example 1600 × 550).
3. Choose **Neutral**, **4x**, Tile refine **Medium**, and click **Submit**.
4. Drag the before/after slider and use **100%** to check detail; click **Download** for the full file.

---

## The three tools

| Tool | What it does | Engine | Speed / cost |
|---|---|---|---|
| **Ready to Print** | Repairs and enhances: broken faces, faded colour, torn or missing parts, scratches, blur. Then sizes to 1x–4x. | Gemini (`gemini-nano-banana-3`) + Real-ESRGAN for sizing | ~30–90 s, paid per image |
| **Anti Blur** | Removes blur, noise and JPEG/WhatsApp damage. Same size as the input. | **Pro** = Gemini (Neutral / Creative+) · **Legacy** = Real-ESRGAN | Pro ~30–60 s paid · Legacy seconds, free |
| **Super Scaler** | Enlarges 2x / 4x / 8x for print. | **Neutral** = Real-ESRGAN · **Creative** = Gemini · **Detail** = Real-ESRGAN + Gemini tiles | Neutral free · Creative / Detail paid |

The tools chain: **Ready to Print → Anti Blur → Super Scaler → print file**. After a run, switching tool uses the latest result as input; "Start again from the original" goes back to the upload.

### Options per tool

**Ready to Print** (all textile-designer.ai options except "Preview region"):
- Basic: size 2x / 3x / 4x · Less / More / A lot of changes · Fresh / Similar / Same look.
- Advanced: scale 1–4 · Creativity 0–100 % · Resemblance 0–100 · Output JPEG/PNG · optional prompt.
- Creativity also sets Gemini's temperature (0.3–1.2). Transparency is kept for PNG output.

**Anti Blur:** Pro Mode (Neutral = only sharpen and clean, Creative+ = also re-creates lost detail) or Legacy Mode (Real-ESRGAN, then back to the original size).

**Super Scaler:**
- AI mode: Neutral (faithful, local GPU) · Creative (Gemini adds new detail) · Detail (Real-ESRGAN, then Gemini redraws the image tile by tile for rich fine detail; one paid Gemini call per tile, e.g. 10 tiles and ~5 min for a 6400×2200 result; max 40 tiles).
- Detail enhancement: Pure Match (colours pulled back to the original's) · Prism Shift (richer colours).
- Quality mode: Keep original · Enlarge to 1100px (small images first enlarged so the long side is 1100 px).
- Output size: 2x · 4x · 8x. Max output 200 MP. The app suggests the largest size that fits.
- Tile refine (no AI): Off · Soft · Medium (default) · Strong. After scaling, the image is cut into overlapping 512 px tiles; each tile is sharpened as much as its own detail allows (busy areas more, flat areas less, brightness only so colours stay), then the tiles are blended back with feathered edges, so there are no seams. Already-crisp images get a lighter touch automatically. It cannot invent new detail; it makes the detail that is there clearly visible.

**All tools:**
- Upload, drag-and-drop or paste an image URL. PNG/JPG/WebP, up to 60 MB and 4096 × 4096 px.
- Before/after slider, zoom up to 1600 %, Fit and 100 % (1:1). Results over 40 MP show a lighter preview; the download is always full size.
- **DPI:** "Keep as is" keeps the original's DPI; if it has none (WhatsApp, screenshots), 300 DPI is written. The print size is shown live (in, cm, ft). DPI never changes pixels: print size = pixels ÷ DPI.

---

## Where everything is (project structure)

```
upscaler/                        ← project root: Python venv, .env, start.bat
├── README.md
├── requirements.txt             # Python packages (torch is installed separately, see Quick start)
├── start.bat                    # starts API + website and opens the browser
├── .env.example                 # copy to .env and add GOOGLE_API_KEY
├── .env                         # your key (not in git)
├── .venv/                       # Python virtual environment (not in git)
├── weights/                     # model files (not in git)
│   └── RealESRGAN_x4plus.pth
├── assets/                      # not in git
│   ├── input/                   # every uploaded original, untouched
│   └── output/                  # every result (safe to empty any time)
├── backend/                     # Python API (FastAPI, port 8000)
│   ├── main.py                  # creates the app, CORS, registers one router per tool
│   ├── config.py                # folders, size limits, Gemini model name, timeouts
│   ├── prompts.py               # all Gemini prompts (edit wording here)
│   ├── api/                     # one file per tool API
│   │   ├── ready_to_print.py    # POST /api/ready-to-print
│   │   ├── anti_blur.py         # POST /api/anti-blur
│   │   ├── super_scaler.py      # POST /api/super-scaler
│   │   └── files.py             # GET /api/files/{name}, GET /api/fetch-image
│   ├── engines/                 # the AI models, no HTTP code
│   │   ├── realesrgan.py        # Real-ESRGAN: tiling, strips, 4x upscale, print resize
│   │   └── gemini.py            # Gemini image edit (errors, aspect-ratio fix)
│   └── common/                  # shared helpers
│       ├── images.py            # validate, name, save, encode results (DPI, preview)
│       ├── runtime.py           # loaded model, GPU lock, Gemini queue
│       ├── sizing.py            # exact output size, alpha restore, DPI rule
│       ├── colour.py            # Pure Match / Prism Shift
│       ├── tiles.py             # shared tile helpers: positions, feather weights, blur
│       ├── tile_refine.py       # Tile refine: per-tile sharpening + seamless blend (no AI)
│       ├── tile_detail.py       # Detail mode: Gemini per tile, aligned, colour-locked, blended
│       └── url_import.py        # safe download for "Paste image URL"
└── web/                         # Next.js website (port 3000) ← run npm install here
    ├── package.json
    ├── node_modules/            # created by npm install (not in git)
    └── app/
        ├── page.js              # left menu, viewer (zoom/compare), right controls, download
        ├── layout.js
        └── globals.css
```

File names in `assets/` are date-time, a 6-character id, and the original name:

```
assets/input/20261208-232249_4e4dfc_My-Design.png
assets/output/20261208-232249_4e4dfc_My-Design_superscaler_4x_neutral_pure.png
```

---

## Models

### Current model (used by the app)

| | |
|---|---|
| Model | **RealESRGAN_x4plus** (ESRGAN / RRDBNet, 4x, ~16.7 M parameters) |
| File | `weights/RealESRGAN_x4plus.pth` (~64 MB) |
| Download | `https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth` (command in [Quick start step 5](#5-download-the-model-real-esrgan-64-mb)) |
| Source | https://github.com/xinntao/Real-ESRGAN |
| Loader | [spandrel](https://github.com/chaiNNer-org/spandrel) |
| Licence | BSD-3-Clause (commercial use allowed) |
| GPU | Works on 4 GB (tiled) |

Gemini (`gemini-nano-banana-3`) runs in Google's cloud through the API key; there is nothing to download.

**Known limit:** Real-ESRGAN sharpens edges but cannot create new detail. At 4x–8x, fine texture (feathers, fabric, paper grain) looks smooth. Tile refine makes existing detail crisper; only Detail mode (Gemini tiles) or the planned models below add new detail.

### Planned new models (not in the app yet)

These diffusion upscalers rebuild fine detail (like Magnific). They are **not wired into the app yet**. The Super Scaler's Detail mode does the same tile-by-tile idea with Gemini today; these models could replace Gemini there later.

> **Before you download, read this:**
> - **GPU:** both need at least 12–16 GB of GPU memory; 24 GB is recommended. They will not run on a 4–6 GB laptop GPU.
> - **Licence:** both are **non-commercial only**. The SUPIR licence counts processing images intended for sale as commercial use. Client work needs a commercial licence first: SUPIR via Dr. Jinjin Gu (SupPixel), Flux via Black Forest Labs.
> - **Disk:** SUPIR ≈ 10 GB, Flux ≈ 35 GB.

The Hugging Face CLI (`hf`) is used for these downloads. Install it and log in once:

```powershell
.venv\Scripts\python -m pip install -U huggingface_hub
```

```powershell
.venv\Scripts\hf auth login
```

#### SUPIR

| | |
|---|---|
| Code | https://github.com/Fanghua-Yu/SUPIR |
| Weights | `SUPIR-v0Q_fp16.safetensors` (2.66 GB) from [Kijai/SUPIR_pruned](https://huggingface.co/Kijai/SUPIR_pruned) |
| Base model | SDXL base 1.0 (`sd_xl_base_1.0_0.9vae.safetensors`) |
| GPU | 12 GB in low-memory mode, per the SUPIR README |
| Licence | [SUPIR Software License Agreement](https://github.com/Fanghua-Yu/SUPIR/blob/master/LICENSE), non-commercial |

Get the SUPIR code (next to this project, not inside it):

```powershell
git clone https://github.com/Fanghua-Yu/SUPIR.git C:\development\SUPIR
```

Download the SUPIR weights:

```powershell
.venv\Scripts\hf download Kijai/SUPIR_pruned SUPIR-v0Q_fp16.safetensors --local-dir weights\supir
```

Download the SDXL base model:

```powershell
.venv\Scripts\hf download stabilityai/stable-diffusion-xl-base-1.0 sd_xl_base_1.0_0.9vae.safetensors --local-dir weights\supir
```

The two CLIP encoders download automatically on first run when their paths in SUPIR's `CKPT_PTH.py` are set to `None`. The LLaVA captioner (13B) is optional and skipped in low-memory mode.

#### Flux.1-dev ControlNet Upscaler

| | |
|---|---|
| ControlNet | [jasperai/Flux.1-dev-Controlnet-Upscaler](https://huggingface.co/jasperai/Flux.1-dev-Controlnet-Upscaler) |
| Base model | [black-forest-labs/FLUX.1-dev](https://huggingface.co/black-forest-labs/FLUX.1-dev) (12B) |
| GPU | No official figure; community reports 12–16 GB with a compressed (fp8 / 4-bit) model |
| Licence | Flux.1-dev non-commercial licence |

FLUX.1-dev is **gated**: open its Hugging Face page while logged in and accept the licence first, or the download fails.

Download the upscaler ControlNet:

```powershell
.venv\Scripts\hf download jasperai/Flux.1-dev-Controlnet-Upscaler --local-dir weights\flux-upscaler
```

Download FLUX.1-dev in diffusers format. This skips the single 23.8 GB `flux1-dev.safetensors` file, which diffusers does not need:

```powershell
.venv\Scripts\hf download black-forest-labs/FLUX.1-dev --exclude "flux1-dev.safetensors" --local-dir weights\FLUX.1-dev
```

Running Flux also needs the diffusers packages:

```powershell
.venv\Scripts\python -m pip install diffusers transformers accelerate sentencepiece protobuf
```

### Other models considered

| Option | Decision |
|---|---|
| 4x-UltraSharp | Sharper than Real-ESRGAN on illustrations but still adds no new detail; licence CC BY-NC-SA (non-commercial). |
| RealESRGAN_x4plus_anime_6B | BSD-3; worth testing on line-art designs. |
| CodeFormer (face fix) | Non-commercial. Use GFPGAN instead if face restoration is needed. |
| Gemini generative tiles | **Built** as Super Scaler → Detail. Needs no new hardware; one Gemini call per tile (10 for a 6400 × 2200 result). |

---

## API

All endpoints are under `/api`. Interactive docs: **http://localhost:8000/docs**.

| Endpoint | Form fields | Returns |
|---|---|---|
| `GET /api/health` | — | `{"ok": true, "device": "cuda"}` |
| `POST /api/ready-to-print` | `file`, `scale` 1–4 (2), `creativity` 0–100 (35), `resemblance` 0–100 (60), `prompt` (optional, ≤ 500 chars), `output_format` `png`\|`jpg`, `dpi` (leave out = keep) | Image at scale × input size, `<name>_ready_<scale>x.<ext>` |
| `POST /api/anti-blur` | `file`, `model` `pro`\|`legacy`, `style` `neutral`\|`creative` (Pro only), `dpi` | Same-size PNG, `<name>_antiblur_<legacy\|pro-style>.png` |
| `POST /api/super-scaler` | `file`, `mode` `neutral`\|`creative`\|`detail`, `colour` `pure`\|`prism`, `quality` `keep`\|`enlarge`, `size` `2`\|`4`\|`8`, `refine` `off`\|`soft`\|`medium`\|`strong` (off), `dpi` | PNG, `<name>_superscaler_<size>x_<mode>_<colour>[_1100][_refine-<level>].png` |
| `GET /api/files/{name}` | — | Full-size file from `assets/output/` (download) |
| `GET /api/fetch-image?url=` | — | Image from a public http/https link (LAN addresses blocked, ≤ 60 MB), header `X-Filename` |

Response headers: `X-Output-File` (saved file name), `X-Full-Size` (real size when a preview over 40 MP is returned), `X-Model`.

Errors: `400` bad input · `413` too large · `502` Gemini error (readable message) · `504` Gemini timeout · `500` processing failed.

CORS allows only `localhost:3000`. Add the real domain to `CORS_ORIGINS` in `backend/config.py` when deploying.

---

## How it works

```
Browser (Next.js, port 3000)
   │  one endpoint per tool (multipart form)
   ▼
FastAPI  backend/main.py  (port 8000)
   ├─ api/ready_to_print.py ─► engines/gemini.py (+ prompts.py) ─► common/sizing.py
   ├─ api/anti_blur.py      ─► engines/gemini.py (Pro) or engines/realesrgan.py (Legacy)
   ├─ api/super_scaler.py   ─► engines/realesrgan.py (Neutral), engines/gemini.py (Creative),
   │                           common/tile_detail.py (Detail), common/tile_refine.py (Tile refine)
   └─ api/files.py          ─► assets/output, safe URL import
   ▼
result → assets/output/ → returned to the browser
```

| Step | How |
|---|---|
| Super Scaler 2x / 4x (Neutral) | Real-ESRGAN 4x in horizontal strips, each resized straight to the target size (no seams, low memory). |
| Super Scaler 8x (Neutral) | Real-ESRGAN 4x, then Lanczos up + sharpening. |
| Super Scaler · Detail | Real-ESRGAN to the target size, then 1536 px tiles (192 px overlap). Gemini redraws each tile at 4K; the result is shrunk back, aligned to a fraction of a pixel (phase correlation), locked to the original (detail finer than ~10 px from Gemini, tone and colour from Real-ESRGAN) and feather-blended. A tile that fails keeps the Real-ESRGAN pixels. |
| Super Scaler · Tile refine | After scaling: 512 px tiles (64 px overlap), per-tile adaptive sharpening on brightness with a halo guard, feathered blend. CPU only, about 10–15 s per 14 MP. |
| Anti Blur Legacy | Real-ESRGAN 4x, then Lanczos back to the original size. |
| Gemini tools | Gemini returns ~4K, then the result is sized exactly (Lanczos down or Real-ESRGAN up). |

Safeguards:
- **Tiling:** 256 px tiles keep memory bounded, so a 4 GB GPU works. On out-of-memory the tile size halves (256 → 128 → 64).
- **Precision:** FP16 with an FP32 re-run of any tile that overflows.
- **Image handling:** EXIF rotation is applied. Transparency is kept, and the alpha channel gets its own AI pass.
- **Concurrency:** one GPU job at a time, and at most 2 parallel Gemini calls.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| Page says "Could not reach the backend" | The API is not running. Start it (step 6) and refresh the page. |
| `torch.cuda.is_available()` prints `False` | Update the NVIDIA driver, then reinstall torch with the `cu126` command from step 3. |
| `npm install` fails or `npm run dev` says "Missing script" | Run them inside the `web` folder, not the project root. |
| "GOOGLE_API_KEY is missing" / "Gemini rejected the API key" | Check `.env` in the project root and restart the API after editing it. |
| "Gemini quota or rate limit reached" | Wait a minute, or check billing in Google AI Studio. |
| Processing runs for 10+ minutes | The input is probably an already-upscaled image. Cancel, upload the original photo, and try again. |
| "Not enough memory for this size" | Choose a smaller output size, or close other programs. |

---

## Hosting plan

The server needs an NVIDIA GPU (on CPU one image takes 1–3 minutes). For the planned SUPIR/Flux Detail mode, a 24 GB GPU is needed.

| Option | Cost (approx.) | Notes |
|---|---|---|
| Hetzner GEX44 (RTX 4000 Ada 20 GB) | ~€232/month + €114 setup | Everything on one server |
| Normal VPS + RunPod Serverless GPU | VPS ₹500–1,200/month + per-second GPU | Cheapest at low volume |

## Roadmap

- [x] Real-ESRGAN: tiled, FP16, OOM and NaN safe, strip processing for big images
- [x] Ready to Print, Anti Blur, Super Scaler (Gemini + Real-ESRGAN)
- [x] DPI and live print size, tool chaining, URL import
- [x] Detail mode in Super Scaler with Gemini tiles
- [ ] Detail mode with a self-hosted model (SUPIR / Flux on a 24 GB GPU) instead of Gemini
- [ ] User login + PostgreSQL
- [ ] Plans + Razorpay payments, usage limits
- [ ] Admin panel
- [ ] Auto-cleanup of old files in `assets/`
- [ ] Deploy to a GPU server

## Notes

- **Gemini model choice:** `gemini-nano-banana-3` fixed faded colour in tests (saturation 63 → 153); `gemini-3-pro-image` did not. Change it with `GEMINI_IMAGE_MODEL` in `.env`.
- **Generative tools can change details** they were not asked to change. Always check with the before/after slider.
- **Reference only:** textile-designer.ai is used only as a product reference. No code, models or assets come from it.
