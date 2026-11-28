# Tapo C210 – lokální ovládání po LAN (bez cloudu) z Pythonu

Rešerše k issue #3. Stav k 2026-11-28. Zdroje jsou primární (TP-Link FAQ a specifikace, zdrojové kódy a issue trackery knihoven). Body označené **(neověřeno)** je potřeba změřit na vlastní kameře.

## 1. Předpoklady a dva různé účty

Kamera má dvě nezávislé lokální rozhraní a každé používá jiné přihlášení:

| Rozhraní | Port | Přihlášení | K čemu |
|---|---|---|---|
| RTSP / ONVIF (Profile S) | TCP 554 / TCP 2020 | **Camera Account** (Tapo app → kamera → Advanced Settings → Camera Account, 6–32 znaků, jiné heslo než Tapo účet) | stream, ONVIF události |
| Proprietární HTTPS API (to, co používá `pytapo`) | TCP 443 (+ 8800 pro media stream) | `admin` + **heslo k TP-Link cloud účtu** | siréna, detekce, citlivost, snímek, nahrávky |

- Pro HTTPS API musí být v aplikaci zapnuto **Me → Third-Party Services → Third-Party Compatibility**. Jde o jiné nastavení než Camera Account. Bez něj se na firmwaru 1.5.2 vrací `Invalid authentication data`. ([pytapo #188](https://github.com/JurajNyiri/pytapo/issues/188), [README HA Tapo Control](https://github.com/JurajNyiri/HomeAssistant-Tapo-Control))
- Autor pytapo píše: „always use admin username and cloud password on new firmwares“ ([pytapo #160](https://github.com/JurajNyiri/pytapo/issues/160)). Novější firmware jiných modelů už přijímá jen přihlášení SPAKE2+ (chyba `-40211`). pytapo ho detekuje sám, ale potřebuje cloud heslo ([pytapo README](https://github.com/JurajNyiri/pytapo)).
- Cloud heslo se do kamery propisuje přes internet. Kamera ho tedy musí aspoň jednou získat: potřebuje DNS a NTP a telefon při přepínání Third-Party Compatibility musí být ve stejné síti ([pytapo #188](https://github.com/JurajNyiri/pytapo/issues/188)). Za běhu ovládání cloud nepotřebuje, ale **heslo cloud účtu potřebuje**.
- Porty 443, 8800, 554, 2020 a UDP 20005 jsou určené jen pro LAN a nemají se forwardovat ven ([HA Tapo Control](https://github.com/JurajNyiri/HomeAssistant-Tapo-Control)). TP-Link pro vzdálený přístup doporučuje VPN ([FAQ 4465](https://www.tp-link.com/support/faq/4465/)).

## 2. Stream (RTSP / ONVIF)

- URL: `rtsp://<user>:<pass>@<host>:554/stream1` (high) a `/stream2` (standard). ONVIF služba běží na portu 2020. ([TP-Link FAQ 2680](https://www.tp-link.com/us/support/faq/2680/))
- Video: **H.264**, max. 2304×1296 (3 MP), výchozí 15 fps, max. 30 fps ([specifikace C210](https://www.tp-link.com/en/home-networking/cloud-camera/tapo-c210/)). Rozlišení stream2 TP-Link neuvádí, je nižší **(neověřeno, zjistit `ffprobe`)**.
- Audio v RTSP: **G.711 A-law (PCMA)**. Proto `camera.record` v HA nahrává bez zvuku ([HA Tapo Control](https://github.com/JurajNyiri/HomeAssistant-Tapo-Control)). Vzorkovací frekvenci zdroje neuvádějí, typicky 8 kHz **(neověřeno)**.
- Omezení:
  - ONVIF umí jen Profile S, tedy bez obousměrného audia ([FAQ 724](https://www.tapo.com/id/faq/724/)).
  - Současně jdou jen 2 streamy ([HA Tapo Control](https://github.com/JurajNyiri/HomeAssistant-Tapo-Control)).
  - Ze tří způsobů ukládání (Tapo Care, SD karta, NVR/ONVIF) běží najednou jen dva. Pokud běží Tapo Care a SD karta, NVR/ONVIF se vypne ([FAQ 2680](https://www.tp-link.com/us/support/faq/2680/)).
- Alternativa: [go2rtc](https://github.com/AlexxIT/go2rtc/blob/master/internal/tapo/README.md) se zdrojem `tapo://` (proprietární protokol s cloud heslem, má i obousměrné audio). Pro LufiHome stačí RTSP.

## 3. Siréna

Jde jen přes HTTPS API (pytapo, synchronní třída `Tapo`, [`pytapo/__init__.py`](https://github.com/JurajNyiri/pytapo/blob/main/pytapo/__init__.py)):

- `startManualAlarm()` / `stopManualAlarm()`: ruční spuštění a vypnutí sirény (88 dB podle specifikace).
- `setAlarm(enabled, soundEnabled, lightEnabled, alarmVolume, alarmDuration, alarmType)`: automatický alarm při detekci. Dál `getAlarmConfig()` a `getSirenTypeList()`.
- ONVIF sirénu neumí.

## 4. Detekce pohybu a osob, citlivost

Také jen přes pytapo:

- `setMotionDetection(enabled=None, sensitivity=False)` / `getMotionDetection()`
- `setPersonDetection(enabled, sensitivity=False)` / `getPersonDetection()`
- Citlivost je 0–100, nebo `"low"` / `"normal"` / `"high"` (= 20 / 50 / 80).
- `setPrivacyMode(enabled)`: vypne obraz i detekci (hodí se při deaktivaci alarmu).

## 5. Události v reálném čase

| Varianta | Jak | Latence a spolehlivost |
|---|---|---|
| **ONVIF PullPoint** (doporučeno) | `CreatePullPointSubscription` + smyčka `PullMessages` (long-poll), Camera Account | Zpráva přijde hned při události, latence je kolem 1 s **(neověřeno, změřit)**. Na Tapo se nemá subscription obnovovat příliš často, protože kamery pak zlobí ([HA `onvif/event_manager.py`](https://github.com/home-assistant/core/blob/dev/homeassistant/components/onvif/event_manager.py)). Některé firmwary mají pull-point rozbitý (C200 1.3.6). Jedno ONVIF spojení nemá používat víc klientů najednou. ([HA Tapo Control](https://github.com/JurajNyiri/HomeAssistant-Tapo-Control)) |
| ONVIF webhook (Basic Notify) | kamera POSTuje na URL serveru | Rychlejší a lehčí, ale jen **HTTP** (Tapo neumí HTTPS webhooky). Některé firmwary zamrznou, když se vytvoří webhook i pull-point současně. ([HA Tapo Control](https://github.com/JurajNyiri/HomeAssistant-Tapo-Control)) |
| pytapo `getEvents()` polling | dotaz na seznam detekcí za posledních N minut | Latence = interval pollingu plus zpoždění zápisu. Každý dotaz je HTTPS login nebo request a paralelní přihlášení se vzájemně odhlašují. Hodí se jen jako záloha nebo historie. |

ONVIF topicy na Tapo ([onvif-parsers `tapo.py`](https://github.com/openvideolibs/onvif-parsers/blob/main/src/onvif_parsers/parsers/tapo.py), knihovna, kterou používá HA):

- pohyb: `tns1:RuleEngine/CellMotionDetector/Motion`, položka `IsMotion`
- osoba: `tns1:RuleEngine/PeopleDetector/People` (příp. `.../CellMotionDetector/People`), `IsPeople`
- tamper: `.../Tamper`, `IsTamper`
- chytré události: `tns1:RuleEngine/TPSmartEventDetector/TPSmartEvent`

Událost přijde jen tehdy, když je detekce v kameře zapnutá a privacy mode vypnutý ([HA Tapo Control](https://github.com/JurajNyiri/HomeAssistant-Tapo-Control)).

Python knihovny pro ONVIF:

- [`onvif-zeep-async`](https://pypi.org/project/onvif-zeep-async/) 4.3.0 (09/2026, Py ≥ 3.10): čistě asyncio, používá ji HA.
- Synchronní [`onvif-zeep`](https://pypi.org/project/onvif-zeep/) je opuštěná (0.2.12 z roku 2018).

## 6. Snímek (snapshot)

- **Z RTSP**: `ffmpeg -rtsp_transport tcp -i rtsp://.../stream2 -frames:v 1 snap.jpg`. Funguje s Camera Account, ale spotřebuje jeden ze 2 streamů a trvá zhruba 1–3 s **(neověřeno)**.
- **pytapo** `pytapo.media_stream.snapshot.getSnapshot(tapo)`: živý snímek přes proprietární media stream (port 8800), bez RTSP i ffmpeg. Funkce je `async`. `getRecordingSnapshot()` vrací náhled nahrávky z detekce. ([pytapo README](https://github.com/JurajNyiri/pytapo))
- ONVIF `GetSnapshotUri`: zdroje ho pro Tapo nezmiňují **(neověřeno)**.

## 7. Stav knihoven a firmware

- **pytapo** (neoficiální, autor JurajNyiri):
  - PyPI 3.4.43, poslední commity 2026-11-25/27, aktivně udržované.
  - README uvádí Python 3.13.
  - Je to backend integrace [HomeAssistant-Tapo-Control](https://github.com/JurajNyiri/HomeAssistant-Tapo-Control) (v7.3.13 z 2026-11-27). Kompatibilita se proto rychle opravuje.
  - Autor nic negarantuje.
- C210 a firmware:
  - Historicky aktualizace opakovaně rozbily přihlášení: [#86](https://github.com/JurajNyiri/pytapo/issues/86) FW 1.3.11, [#92](https://github.com/JurajNyiri/pytapo/issues/92), [#160](https://github.com/JurajNyiri/pytapo/issues/160) FW 1.4.8, [#188](https://github.com/JurajNyiri/pytapo/issues/188) FW 1.5.2 Build 251217.
  - Řešení bylo vždy v nastavení (`admin` + cloud heslo, Third-Party Compatibility, propagace hesla), ne v kódu.
  - Na FW 1.5.2 funguje pytapo 3.4.11 i ONVIF s Camera Account.
- Otevřené: [#234](https://github.com/JurajNyiri/pytapo/issues/234) `getRecordings()` hlásí -71105 (týká se jen nahrávek).

## Závěr pro LufiHome

1. **Stream:** RTSP `stream1`/`stream2` (H.264 + PCMA) s Camera Account. Bez cloudu, stabilní, oficiálně podporované TP-Linkem.
2. **Události pohybu a osob:** ONVIF PullPoint na portu 2020 s Camera Account, topicy `IsMotion` / `IsPeople`. Webhook je možný jen přes HTTP a do serveru za nginx/HTTPS se nehodí. Polling `getEvents()` jen jako záloha.
3. **Siréna, zapnutí a vypnutí detekce, citlivost, privacy mode:** pytapo. Vyžaduje `admin` + heslo TP-Link cloud účtu a zapnutou Third-Party Compatibility. Cloud za běhu nepotřebuje, ale heslo do configu (env, ne do repa) ano. Jde o neoficiální API: po každé aktualizaci firmwaru se může rozbít, takže auto-update kamery vypnout a aktualizovat ručně.
4. **gevent:**
   - Synchronní třída `pytapo.Tapo` stojí na `requests`, takže po `monkey.patch_all()` funguje v greenletu. Volání serializovat (jedna instance, zámek), protože paralelní přihlášení se odhlašují.
   - ONVIF (`onvif-zeep-async`) a `getSnapshot` jsou asyncio. Spustit je v samostatném vlákně nebo procesu s vlastním event loopem (nativní vlákno přes `gevent.threadpool` / `threading._original`, nebo malý sidecar proces) a události předávat do Flasku frontou nebo lokálním HTTP. Alternativa: vlastní minimální SOAP PullMessages klient nad `requests` (WS-UsernameToken), který je gevent-friendly.
5. **Snapshot:** ffmpeg z `stream2` (jednoduché, bez cloud hesla), nebo pytapo `getSnapshot` (bez ffmpeg, ale async).
6. **Ověřit na kameře:** verzi Pythonu na Pi (pytapo uvádí 3.13), latenci PullPoint, rozlišení stream2 a audio parametry (`ffprobe`), podporu `GetSnapshotUri` a konflikt streamů s SD kartou.
