# CEPREMIX en el TV box (Termux)

Servidor liviano en un TV box Android 10 (Allwinner H616, 1 GB de RAM), dentro de **Termux**.

```
internet ──► Cloudflare Tunnel ──► nginx :8081 ──┬─► frontend/dist (estático)
LAN  http://192.168.100.23:8081 ─────────────────┘   /api /audio /stream /ws /health
                                                      └─► FastAPI (main.py) 127.0.0.1:8000
```

## Archivos de esta carpeta

| Archivo | Dónde va en el TV box | Qué hace |
|---|---|---|
| `deploy.sh` | (se ejecuta en la PC) | Publica front y/o backend por ADB y reinicia |
| `nginx-cepremix.conf` | `$PREFIX/etc/nginx/sites/cepremix.conf` | Sitio en :8081: SPA con fallback a `index.html`, caché larga para `/assets`, proxy al backend |
| `cepremix.env.example` | `~/apps/cepremix/cepremix.env` | Variables del backend (sin secretos) |
| `start.sh` | `~/apps/start.sh` | Arranca o reinicia el backend (guarda el PID) |
| `tunnel.sh` | `~/apps/tunnel.sh` | Túnel rápido de Cloudflare; la URL queda en `~/apps/tunnel-url.txt` |
| `termux-boot-start-server` | `~/.termux/boot/start-server` | Al encender: sshd, nginx, backend y túnel |
| `requirements-tvbox.txt` | | Dependencias que funcionan en armv7 **sin compilador** |

`nginx.conf` principal: dentro de `http { }` lleva `include sites/*.conf;`.

## Publicar cambios

```bash
cd frontend && npm run build && cd ..
bash deploy/tvbox/deploy.sh          # todo
bash deploy/tvbox/deploy.sh front    # solo el frontend
bash deploy/tvbox/deploy.sh back     # solo los .py (reinicia el backend)
```

Variables: `BOX` (IP del TV box, por defecto 192.168.100.23) y `ADB` (ruta a `adb.exe`).

## Diferencias con el servidor de la PC

- **Pydantic 1 + FastAPI 0.115.14**: `pydantic-core` no tiene binario para Android armv7.
  El código solo usa `BaseModel` simple, así que funciona igual.
- **yt-dlp** resuelve el reto JS de YouTube con **Node** (`nodejs-lts`): no desinstalarlo.
- **Caché de audio**: 300 MB en total y 20 MB por canción (`AUDIO_CACHE_MAX_FILE_MB`).
  Los mixes largos se escuchan por streaming sin guardarse.
- **`cepremix.db` es independiente** de la de la PC: las cuentas creadas en un servidor
  no existen en el otro. `deploy.sh` no toca la base de datos.
- nginx siempre añade `X-Forwarded-For`, así que el backend trata **todo** como "proxied":
  `/api/admin/*` queda bloqueado también desde la LAN (solo se usa desde la propia caja).

## Rendimiento medido

| | Tiempo |
|---|---|
| Búsqueda (`/api/music/search`), primera tras reiniciar | ~9 s |
| Búsqueda nueva | 1–2 s |
| Búsqueda repetida (caché de 15 min) | ~0.1 s |
| Primera extracción de una canción nueva (yt-dlp) | ~70 s (mientras tanto suena por el iframe) |
| Canción ya en caché | ~0.1 s |

El backend usa unos 60 MB de RAM, nginx unos 3 MB y cloudflared unos 30 MB.

## Dirección fija en internet (pendiente)

El túnel rápido (`*.trycloudflare.com`) cambia de URL en cada reinicio. Para una fija
con `cepreuna.info`: Cloudflare Zero Trust → Networks → Tunnels → crear túnel →
hostname (por ejemplo `tvbox.cepreuna.info`) → `http://localhost:8081`. Después, en el
TV box, cambiar `tunnel.sh` por `cloudflared tunnel run --token <TOKEN>`.
