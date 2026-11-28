# Video se zvukem z RTSP kamery do prohlížeče (i zvenku)

Rešerše k issue #4. Stav k 2026-11-28 (go2rtc v1.9.15, MediaMTX v1.21.4).

**Otázka:** jak dostat živé video **se zvukem** z Tapo C210 (RTSP, H.264 + G.711) do Vue SPA na iPhone Safari i Android Chrome, přes Raspberry Pi za stávajícím nginx (HTTPS) a JWT cookie přihlášením, i mimo domácí síť.

## Shrnutí

- **go2rtc** je pro tento případ nejlepší volba: video se jen přebaluje (bez transkódování), G.711 audio umí poslat přímo přes WebRTC a pro MSE/HLS ho sám převede na FLAC. K tomu má hotový JS přehrávač, který podle prohlížeče vybere WebRTC → MSE → HLS.
- **WebRTC** má nejnižší latenci, ale média jdou **mimo nginx** (vlastní port 8555 TCP/UDP). Zvenku potřebuje přesměrovaný port nebo STUN/TURN.
- **MSE přes WebSocket** jde celé přes nginx a HTTPS na portu 443. Na iPhonu funguje od iOS 17.1 (Managed Media Source). Je to nejjednodušší spolehlivá cesta zvenku.
- **ffmpeg → HLS** je nejhorší: latence v řádu sekund a G.711 je potřeba transkódovat na AAC.
- Autentizaci zajistí **nginx `auth_request`** na existující `GET /api/auth/checktoken`. go2rtc musí poslouchat jen na `127.0.0.1`, protože requesty z localhostu pouští bez hesla.

## Kamera (Tapo C210)

- RTSP: `rtsp://<camera-account>:<pass>@<camera>/stream1` (HD) nebo `/stream2` (SD), port 554. Potřebuje samostatný „camera account“ vytvořený v aplikaci Tapo. Two-way audio přes ONVIF/RTSP nejde. [Tapo FAQ 34](https://www.tapo.com/en/faq/34/)
- Audio kodek oficiální FAQ neuvádí. Předpoklad PCMA/8000 (G.711 A-law) je potřeba **ověřit** příkazem `ffprobe rtsp://…/stream1`.
- go2rtc má i nativní zdroj `tapo://` s **two-way audio**. Používá heslo k cloud účtu, ne RTSP účet. [go2rtc: Tapo](https://github.com/AlexxIT/go2rtc/blob/master/internal/tapo/README.md)

## Podpora kodeků v prohlížečích (podle go2rtc)

| Prohlížeč | WebRTC | MSE | HLS |
|---|---|---|---|
| Android Chrome 136+ | H264, **PCMA/PCMU**, Opus | H264, AAC, FLAC, Opus | ne |
| iPhone Safari 17.1+ | H264, **PCMA/PCMU**, Opus | H264, AAC, FLAC | H264, AAC, FLAC |
| iPhone Safari < 17.1 | H264, PCMA/PCMU, Opus | **ne** | H264, AAC, FLAC |
| latence | nejlepší | střední | špatná |

Zdroj: [go2rtc README – Codecs madness](https://github.com/AlexxIT/go2rtc#codecs-madness).

- WebRTC přehraje G.711 z kamery **bez transkódování** (`PCMA/8000`, `PCMU/8000`, `OPUS/48000/2`).
- Pro MSE/MP4/HLS go2rtc automaticky převádí `PCMA/PCMU → PCM → FLAC`. Je to lehká operace jen nad audiem. [go2rtc: Built-in transcoding](https://github.com/AlexxIT/go2rtc#built-in-transcoding)
- Pokud FLAC někde nehraje, stačí transkódovat jen audio: `ffmpeg:<stream>#video=copy#audio=aac` (nebo `#audio=opus`). Šablony `aac` a `opus` jsou vestavěné. [go2rtc: FFmpeg](https://github.com/AlexxIT/go2rtc/blob/master/internal/ffmpeg/README.md)
- iPhone MSE: WebKit nabízí Managed Media Source na iPhonu od Safari 17.1. Je dostupný jen s AirPlay alternativou (např. HLS `<source>`) nebo při vypnutém remote playback. [WebKit: Safari 17.1](https://webkit.org/blog/14735/webkit-features-in-safari-17-1/)
- Autoplay **se zvukem** povolí prohlížeč až po interakci uživatele. Muted autoplay je povolený. V UI proto patří tlačítko „Zapnout zvuk“ nebo „Přehrát“. [MDN: Autoplay guide](https://developer.mozilla.org/en-US/docs/Web/Media/Guides/Autoplay). go2rtc výslovně uvádí, že WebRTC autoplay v Safari nefunguje. [go2rtc www](https://github.com/AlexxIT/go2rtc/blob/master/www/README.md)

## Porovnání kandidátů

| | go2rtc | MediaMTX | ffmpeg → HLS (nginx servíruje soubory) |
|---|---|---|---|
| Výstupy | WebRTC, MSE/MP4 přes WS, HLS, MJPEG | WebRTC/WHEP, HLS/LL-HLS, RTSP, SRT… | jen HLS |
| G.711 → prohlížeč | WebRTC přímo; MSE/HLS přes vestavěný FLAC | WebRTC přímo (G711 podporován); **HLS G.711 neumí** (jen Opus, FLAC, AAC), takže je potřeba ffmpeg | nutné transkódovat na AAC |
| Video | remux, bez transkódování | remux | `-c:v copy` (remux) |
| iPhone < 17.1 | HLS | HLS | HLS |
| Latence | WebRTC < 1 s, MSE nízká | WebRTC < 1 s, LL-HLS ~ sekundy | několik segmentů (sekundy) |
| Přehrávač | hotový `video-rtc.js` / `video-stream.js` s automatickou volbou technologie | vlastní stránka nebo WHEP klient, pro HLS hls.js | hls.js / nativní `<video>` |
| Auth | Basic auth, localhost bez auth; řešit v nginx | interní / **HTTP callback** / JWT (JWKS) | čistě nginx |

Zdroje: [MediaMTX – read WebRTC](https://github.com/bluenviron/mediamtx/blob/main/docs/4-read/03-webrtc.md), [MediaMTX – read HLS](https://github.com/bluenviron/mediamtx/blob/main/docs/4-read/06-hls.md), [MediaMTX – re-encoding](https://github.com/bluenviron/mediamtx/blob/main/docs/2-features/06-remuxing-reencoding-compression.md), [MediaMTX – authentication](https://github.com/bluenviron/mediamtx/blob/main/docs/2-features/05-authentication.md), [go2rtc HLS](https://github.com/AlexxIT/go2rtc/blob/master/internal/hls/README.md) („HLS is the worst technology for real-time streaming“).

### Zátěž Raspberry Pi

- Remux H.264 (go2rtc, MediaMTX, `ffmpeg -c:v copy`) je levný. Transkódování audia z 8 kHz G.711 je zanedbatelné.
- **Transkódování videa se vyhnout.** Raspberry Pi 5 nemá hardwarový H.264 enkodér. Software libx264 zvládne 1080p30 za cenu 1 až 1,5 jádra. [Raspberry Pi whitepaper RP-010033](https://pip-assets.raspberrypi.com/categories/685-app-notes-guides-whitepapers/documents/RP-010033-WP-1-H.264%20encoding%20performance%20on%20Raspberry%20Pi%205_series%20computers.pdf). Pi 4 má HW enkodér (`h264_v4l2m2m`), ale ani tam to bez důvodu nedělat.
- Pozor na B-snímky: WebRTC je v prohlížečích nepodporuje. [MediaMTX – WebRTC features](https://github.com/bluenviron/mediamtx/blob/main/docs/2-features/24-webrtc-specific-features.md). Pokud by kamera B-snímky posílala, WebRTC by nefungovalo a zbylo by MSE.
- go2rtc spouští zdroj (a případný ffmpeg) až když se někdo dívá. [go2rtc FFmpeg](https://github.com/AlexxIT/go2rtc/blob/master/internal/ffmpeg/README.md)

## Přístup zvenku (NAT)

**MSE / HLS přes nginx.** Jde o běžný HTTPS/WebSocket na 443, takže na routeru není potřeba nic dalšího. Projde se stejnou cookie a stejným `auth_request` jako zbytek aplikace. go2rtc používá pro MSE WebSocket `/api/ws?src=…`.

**WebRTC.** Signalizace jde přes nginx (`/api/ws`), ale **média nejdou přes HTTP ani nginx**. Je to přímé P2P spojení na port 8555. [go2rtc WebRTC](https://github.com/AlexxIT/go2rtc/blob/master/internal/webrtc/README.md)
- Spolehlivě zvenku: přesměrovat 8555 **TCP i UDP** na routeru. Při dynamické veřejné IP dát do configu `candidates: [stun:8555]`.
- Bez přesměrování: STUN + UDP hole punching. Podle go2rtc to „pro asi 20 % uživatelů“ nefunguje (symetrický NAT, typicky mobilní operátoři / CGNAT).
- Poslední možnost je TURN server (coturn) na VPS.
- Otevřený port 8555 nevadí, protože přenáší jen šifrovaná média (DTLS/SRTP). Spojení nelze navázat bez signalizace, a ta je za přihlášením. [go2rtc README – Security](https://github.com/AlexxIT/go2rtc#security)

## Autentizace přes stávající JWT

Backend už má `GET /api/auth/checktoken` s `@jwt_required()` a token se čte i z cookies (`JWT_TOKEN_LOCATION = ["headers", "cookies"]`). CSRF kontrola se ve flask-jwt-extended ve výchozím stavu dělá jen pro `POST, PUT, PATCH, DELETE`, takže GET subrequest projde jen s cookie. [flask-jwt-extended options](https://flask-jwt-extended.readthedocs.io/en/stable/options.html). Cookie má path `/`, takže ji prohlížeč pošle i na `/rtc/…`.

nginx `auth_request` pustí request dál, když subrequest vrátí 2xx. Při 401/403 ho odmítne. Modul není v nginx vždy zkompilovaný (`--with-http_auth_request_module`), proto ověřit `nginx -V`. [nginx auth_request](https://nginx.org/en/docs/http/ngx_http_auth_request_module.html), [nginx WebSocket proxying](https://nginx.org/en/docs/http/websocket.html)

```nginx
location = /_auth {
    internal;
    proxy_pass http://127.0.0.1:<flask-port>/api/auth/checktoken;
    proxy_pass_request_body off;
    proxy_set_header Content-Length "";
    proxy_set_header Cookie $http_cookie;
}

location /rtc/ {                       # go2rtc s api.base_path: /rtc
    auth_request /_auth;
    proxy_pass http://127.0.0.1:1984;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;   # WebSocket pro MSE i WebRTC signalizaci
    proxy_set_header Connection "upgrade";
    proxy_buffering off;
    proxy_read_timeout 1h;
}
```

`auth_request` se ověřuje jen při otevření WebSocketu. Běžící stream po vypršení JWT (90 min) dál poběží až do reconnectu. Pro domácí použití je to přijatelné.

Zabezpečení go2rtc. go2rtc pouští requesty z localhostu **bez autorizace, i když je nastavená**, a výslovně varuje, že přístup k API znamená ohrožení serveru. [go2rtc API](https://github.com/AlexxIT/go2rtc/blob/master/internal/api/README.md), [README – Security](https://github.com/AlexxIT/go2rtc#security). Proto:

```yaml
api:
  listen: "127.0.0.1:1984"
  base_path: "/rtc"
  allow_paths: [/rtc/api/ws]        # ověřit přesný tvar s base_path; nepouštět /api/config, /api/streams
rtsp:
  listen: "127.0.0.1:8554"          # nebo "" pokud RTSP výstup není potřeba
webrtc:
  listen: ":8555"
  candidates: [stun:8555]
exec:
  allow_paths: [ffmpeg]
streams:
  garage: rtsp://<camera-account>:<pass>@<camera>/stream1   # credentials jen v lokálním configu, ne v gitu
```

Alternativa s MediaMTX: `authMethod: http` + `authHTTPAddress` volá externí URL při každém přihlášení. Flask by ale musel implementovat jeho JSON formát. S nginx `auth_request` je to jednodušší a sjednocené pro oba nástroje.

## Doporučení pro LufiHome

1. **go2rtc** jako samostatná služba (systemd, binárka `linux_arm64`) vedle Flasku, zdroj `rtsp://…/stream1` (nebo `stream2` pro mobilní data). Video bez transkódování.
2. **Přehrávač:** do Vue komponenty vložit `video-rtc.js` / `video-stream.js` z go2rtc (`www/`) s `mode=webrtc,mse,hls`. Prohlížeč si sám vybere WebRTC, MSE nebo HLS. Přidat tlačítko pro zapnutí zvuku (autoplay policy).
3. **Fáze 1 (bez zásahu do routeru):** jen nginx + `auth_request` na `/api/auth/checktoken`. Zvenku poběží MSE přes 443 (Android Chrome, iPhone iOS 17.1+), starší iPhone dostane HLS. Audio G.711 go2rtc převede na FLAC. Kdyby FLAC na iPhonu nehrál, přepnout na `#audio=aac`.
4. **Fáze 2 (volitelně, nižší latence):** přesměrovat 8555 TCP+UDP a nastavit `candidates: [stun:8555]`. Pak poběží WebRTC i zvenku, s G.711 bez transkódování.
5. **Bezpečnost:** go2rtc API jen na `127.0.0.1`, `allow_paths` jen pro streamovací endpointy, nevystavovat port 1984 ani WebUI ven. Credentials kamery jen v lokálním configu, mimo repozitář.
6. **Ověřit na místě:** audio kodek kamery (`ffprobe`), absenci B-snímků, přítomnost `auth_request` v nginx (`nginx -V`), přesný tvar `allow_paths` s `base_path`, a přehrání se zvukem na skutečném iPhonu přes mobilní data.

MediaMTX je rozumná záloha (dobře dokumentované WebRTC i LL-HLS, HTTP/JWT auth). Pro iPhone bez MSE by ale potřeboval ffmpeg na audio (G.711 do HLS neumí) a nemá hotový přehrávač s automatickou volbou technologie. Samotný ffmpeg → HLS nedoporučuji kvůli latenci.
