# MediaKit

Outil local de manipulation média, accessible depuis Chrome. Aucune dépendance cloud, tout tourne en local.

## Lancement

```bat
start.bat
```

Double-clic sur `start.bat` — crée le venv, installe les dépendances et ouvre automatiquement `http://localhost:7842` dans le navigateur.

> **Prérequis** : Python 3.10+ (FFmpeg est téléchargé automatiquement via `static-ffmpeg`)

---

## Fonctionnalités

### Image

| Fonctionnalité | Détail |
|---|---|
| Import | Drag & drop ou clic |
| Crop interactif | Rectangle déplaçable avec poignées (Cropper.js), ratios libres ou fixes (1:1, 16:9, 9:16) |
| Resize | Largeur × hauteur avec verrouillage du ratio |
| Rotation | 90° horaire / anti-horaire, 180° |
| Flip | Horizontal, vertical |
| Conversion | PNG, JPG (qualité réglable), WEBP, BMP |

### Audio

| Fonctionnalité | Détail |
|---|---|
| Import | Drag & drop — MP3, WAV, FLAC, AAC, OGG, M4A |
| Extraction depuis vidéo | Importer une vidéo pour en extraire la piste audio |
| Waveform | Visualisation interactive (WaveSurfer.js) |
| Sélection de segment | Cliquer-glisser sur la waveform pour délimiter une région |
| Preview de sélection | Lecture en boucle du segment sélectionné uniquement |
| Trim | Export du segment sélectionné uniquement |
| Conversion | MP3, WAV, FLAC, AAC, OGG + réglage bitrate |
| Volume | Ajustement du gain en dB |

### Video

| Fonctionnalité | Détail |
|---|---|
| Import local | Drag & drop — MP4, MKV, MOV, WebM, AVI |
| Téléchargement URL | YouTube, TikTok et autres via yt-dlp — choix du format/qualité |
| Player preview | Lecteur HTML5 intégré |
| Trim | Deux marqueurs start/end sur la timeline — le marqueur gauche seek directement dans le player, le marqueur droit lance un preview des 3 dernières secondes du segment |
| Crop interactif | Overlay canvas sur la vidéo — rectangle draggable avec grille de tiers, ratios 9:16 / 16:9 / 1:1 / 4:5 / libre |
| Resize | Changement de résolution (largeur et/ou hauteur) |
| Conversion | MP4, WebM, MOV, GIF + réglage qualité CRF |
| Extraction audio | Export de la piste audio en MP3, WAV ou FLAC |

---

## Stack technique

| Composant | Technologie |
|---|---|
| Backend | FastAPI + Uvicorn (Python) |
| Traitement image | Pillow |
| Traitement audio/vidéo | FFmpeg (via `static-ffmpeg`, aucune installation manuelle) |
| Téléchargement | yt-dlp |
| UI | Vanilla JS, CSS — aucun framework, aucun build step |
| Waveform | WaveSurfer.js v7 (ESM CDN) |
| Crop image | Cropper.js v1.6 (CDN) |

## Structure

```
media-toolkit/
├── app.py              # Serveur FastAPI — toutes les routes API
├── requirements.txt    # Dépendances Python
├── start.bat           # Lanceur Windows
├── static/
│   └── index.html      # Interface complète (3 onglets)
└── workspace/
    ├── uploads/        # Fichiers source temporaires (nettoyage auto après 1h)
    └── output/         # Fichiers traités téléchargeables
```

## API

| Méthode | Endpoint | Action |
|---|---|---|
| POST | `/api/upload` | Upload d'un fichier source |
| POST | `/api/image/process` | Crop, resize, rotation, conversion |
| POST | `/api/audio/extract` | Extraction audio depuis une vidéo |
| POST | `/api/audio/trim` | Découpe d'un segment audio |
| POST | `/api/audio/convert` | Conversion de format / gain |
| POST | `/api/video/formats` | Récupération des formats disponibles (yt-dlp) |
| POST | `/api/video/download` | Téléchargement depuis URL |
| POST | `/api/video/process` | Crop, trim, resize, conversion |
| POST | `/api/video/extract-audio` | Extraction de la piste audio |
| GET | `/api/preview/{id}` | Streaming du fichier source (Range requests) |
| GET | `/api/download/{id}` | Téléchargement du fichier traité |
