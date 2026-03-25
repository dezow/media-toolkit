# CLAUDE.md — MediaKit

Outil local de manipulation média, ouvert dans Chrome. Indépendant de video-dub-master.

## Lancement

```bat
start.bat          # Windows : double-clic ou terminal
# → http://localhost:7842
```

Ou manuellement :
```bash
.venv\Scripts\activate
python app.py
```

## Stack

- **Backend** : `app.py` — FastAPI + Uvicorn, port 7842
- **Frontend** : `static/index.html` — vanilla JS, CDN (Cropper.js, WaveSurfer.js)
- **Traitement** : Pillow (images), FFmpeg CLI (audio/vidéo), yt-dlp (téléchargement)
- **Fichiers temp** : `workspace/uploads/` (sources), `workspace/output/` (résultats)

## Fonctionnalités

### Onglet Image
- Drag & drop → preview
- Crop interactif (Cropper.js) — ratios libres ou fixes
- Resize avec verrouillage ratio
- Rotation, flip H/V
- Export PNG / JPG / WEBP / BMP

### Onglet Audio
- Drag & drop (audio ou vidéo)
- Waveform WaveSurfer.js + sélection de région (cliquer-glisser)
- Play de la sélection uniquement
- Trim, conversion de format, gain volume
- Extraction audio depuis vidéo

### Onglet Video
- Drag & drop local ou téléchargement URL (YouTube/TikTok via yt-dlp)
- Player HTML5
- Crop interactif (canvas overlay)
- Trim (sliders start/end)
- Resize, conversion format, CRF
- Extraction audio

## API

Tous les endpoints sont dans `app.py` sous `/api/`.
Les fichiers uploadés sont nettoyés automatiquement après 1 heure.

## Dépendances système

- Python 3.10+
- FFmpeg dans le PATH (`ffmpeg` + `ffprobe`)
- yt-dlp (installé via pip dans le venv)
