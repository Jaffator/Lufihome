# Web Push na iPhonu a Androidu (Flask + Vue CLI)

Rešerše k issue #5. Stav k 2026-11-28. Tvrzení jsou podložená primárními zdroji (odkazy u každé sekce).

## TL;DR

- **Android (Chrome):** Web Push funguje v prohlížeči i v nainstalované PWA. Podporuje obrázek (`image`), akční tlačítka i `requireInteraction`.
- **iPhone:** potřebuje **iOS 16.4+**. Funguje jen v **web appce přidané na plochu** (Sdílet → Přidat na plochu), ne v běžném panelu Safari. Oprávnění se musí vyžádat **po kliknutí uživatele**. Notifikace **nezobrazí velký obrázek** (`image` Safari/iOS nepodporuje).
- **Backend:** `pywebpush` + jeden pár VAPID klíčů. Subscription se ukládá **na zařízení** (endpoint + klíče) a navazuje na uživatele. Při odpovědi **404/410** subscription smazat.
- **Vue CLI:** projekt už má `@vue/cli-plugin-pwa` (manifest + `registerServiceWorker.js`). Pro push je potřeba přepnout Workbox do režimu **`InjectManifest`** a napsat vlastní service worker s handlery `push` a `notificationclick`.

## 1. iOS / iPadOS: požadavky

| Požadavek | Detail | Zdroj |
|---|---|---|
| Verze | iOS / iPadOS **16.4+** | [WebKit blog][wk-164], [Apple docs][apple] |
| Přidání na plochu | Push je dostupný jen pro Home Screen web app. Stránka otevřená v Safari push nemá. | [WebKit blog][wk-164] |
| Manifest | Web app vznikne jen se servírovaným manifestem s `display: standalone` nebo `fullscreen`. `id` je podporováno od 16.4. Když existuje `apple-touch-icon`, má přednost před ikonami z manifestu. | [WebKit blog][wk-164] |
| iOS 26 | „Open as Web App“ je při přidání na plochu zapnuté ve výchozím stavu, i když stránka manifest nemá. Manifest a ikony je ale pořád dobré mít. | [WebKit – Safari 26.0][wk-26] |
| Uživatelské gesto | Oprávnění žádat **v handleru kliknutí** (např. tlačítko „Zapnout notifikace“) a `pushManager.subscribe()` zavolat hned v tom handleru. | [Apple docs][apple], [WebKit blog][wk-164] |
| Žádné tiché pushe | Každý push musí **okamžitě zobrazit notifikaci**. Jinak Safari webu oprávnění **odebere**. | [Apple docs][apple] |
| Apple Developer účet | Není potřeba. | [Apple docs][apple] |
| Firewall | Server musí mít povolený odchozí přístup na `https://*.push.apple.com`. | [Apple docs][apple] |
| EU (DMA) | Apple v únoru 2024 oznámil, že v iOS 17.4 Home Screen web appky v EU odstraní, a 1. 3. 2024 to odvolal. Web appky postavené na WebKitu v EU fungují dál. | [MacRumors (citace Apple)][eu] |

Další vlastnosti na iOS:
- Notifikace se zobrazují na zamčené obrazovce, v Oznamovacím centru a na Apple Watch a respektují režimy Soustředění. ([WebKit blog][wk-164])
- Odznak na ikoně se nastavuje přes `navigator.setAppBadge()` / `clearAppBadge()`. ([Apple docs][apple])
- **Declarative Web Push** (iOS/iPadOS 18.4+) je JSON payload s `"web_push": 8030`, který systém zobrazí i bez service workeru. Starší prohlížeče stejnou zprávu zpracují klasicky v service workeru. Je to volitelné vylepšení spolehlivosti na iOS, ne nutnost. ([WebKit – Declarative Web Push][wk-decl])

## 2. Spolehlivost doručení a limity

- **TTL** (povinná hlavička) určuje, jak dlouho push služba drží zprávu pro offline zařízení. Při `TTL: 0` se zpráva zahodí, když zařízení není hned dostupné. Push služba může TTL zkrátit. ([web.dev][webdev])
- **Urgency** (`very-low` | `low` | `normal` | `high`) se hodí pro poplach: `high`. ([web.dev][webdev])
- **Topic** zajistí, že nová zpráva se stejným topicem nahradí ještě nedoručenou (např. stav alarmu). ([web.dev][webdev])
- **Velikost payloadu**: push služby musí podporovat minimálně **4096 B**. Při překročení vrací 413. Obrázky proto neposílat v payloadu, jen URL. ([web.dev][webdev], [Apple docs][apple])
- **Apple push služba**: maximálně 100 nepotvrzených požadavků na HTTP/1.1 spojení. Odpověď obsahuje `apns-id` a při chybě JSON s klíčem `reason`. ([Apple docs][apple])
- Web Push je „best effort“. Doručení neovlivníme, když je telefon offline, v úsporném režimu nebo v režimu Soustředění. Pro alarm proto nechat i druhý kanál (dnes Pushbullet, případně SMS).

### Stavové kódy (co s nimi)

| Kód | Význam | Akce |
|---|---|---|
| 201 | přijato | – |
| 400 | špatný požadavek / hlavička | opravit kód |
| 403 | chyba autentizace (VAPID) | zkontrolovat klíče a `sub` |
| 404 | subscription vypršela | **smazat subscription** |
| 410 | subscription už neplatí (Apple: „device token has expired“) | **smazat subscription** |
| 413 | payload je moc velký | zmenšit |
| 429 | moc požadavků | zkusit znovu podle `Retry-After` |
| 500/503 | chyba / výpadek služby | zkusit znovu později |

Zdroje: [Apple docs][apple], [web.dev][webdev], [pywebpush][pywebpush] (`WebPushException.response.status_code`, `retry_after`).

## 3. Obrázek v notifikaci (snímek z kamery)

| Volba `showNotification` | Android Chrome | iOS Safari |
|---|---|---|
| `image` (velký obrázek) | ano (Chrome 56+) | **ne** |
| `icon` (malá ikona) | ano | BCD ji samostatně neuvádí, ověřit na zařízení |
| `actions` (tlačítka) | ano (Chrome 48+) | **ne** |
| `requireInteraction` | ano | **ne** |
| `badge` | ano (monochromní maska) | **ne** |

Zdroj: [MDN browser-compat-data – ServiceWorkerRegistration.showNotification][bcd] (u `safari` je `version_added: false`, `safari_ios` přebírá hodnoty ze Safari) a [MDN showNotification][mdn-show].

**Závěr:** na Androidu se snímek z kamery zobrazí přímo v notifikaci (`image: <URL>`). Na iPhonu ne. Tam má notifikace jen text a po klepnutí (`notificationclick` → `clients.openWindow(url)`) se otevře stránka se snímkem. Obrázek si zařízení stahuje z URL, takže URL musí být dostupná z internetu přes HTTPS. Bezpečnější je krátkodobý podepsaný odkaz než veřejný snímek.

## 4. PWA ve Vue CLI projektu

Současný stav (`main`): `@vue/cli-plugin-pwa ~5.0.0`, `register-service-worker`, `pwa.manifestOptions` ve `vue.config.js` (`display: standalone`, ikony 192/512) a `src/registerServiceWorker.js`. Workbox běží ve výchozím režimu `GenerateSW` (s `skipWaiting`).

Co plugin dělá ([Vue CLI – PWA plugin][vuecli-pwa]):
- Obaluje `workbox-webpack-plugin` a generuje `manifest.json` z `pwa.manifestOptions`.
- Service worker je aktivní **jen v produkčním buildu**. V `serve` se místo něj použije `noopServiceWorker.js`. Push se proto testuje na `npm run build` přes HTTPS.
- `workboxPluginMode: 'GenerateSW'` (výchozí) vygeneruje SW bez vlastního kódu. Pro push je potřeba **`'InjectManifest'`** s `workboxOptions.swSrc` (vlastní soubor, do kterého plugin vloží precache manifest).

Postup:
1. Ve `vue.config.js` nastavit `pwa.workboxPluginMode: 'InjectManifest'` a `pwa.workboxOptions: { swSrc: 'src/service-worker.js' }`. `skipWaiting` se v tomto režimu řeší v kódu SW (`self.skipWaiting()`).
2. V `src/service-worker.js` zavolat `precacheAndRoute(self.__WB_MANIFEST)` (Workbox) a přidat:
   - `push`: `event.waitUntil(self.registration.showNotification(title, { body, image, tag, data: { url } }))`. Notifikaci zobrazit vždy (kvůli pravidlu Apple).
   - `notificationclick`: `event.notification.close()` a otevřít / zaměřit `data.url`.
3. Ve Vue (např. v nastavení účtu) přidat tlačítko, které v click handleru zavolá `Notification.requestPermission()` a `registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey })` a výsledek `subscription.toJSON()` pošle přes `POST` na backend.
4. Na iOS zobrazit nápovědu „Přidejte LufiHome na plochu“, když `'PushManager' in window` chybí nebo když `!matchMedia('(display-mode: standalone)').matches`. Detekovat funkce, ne prohlížeč ([WebKit blog][wk-164]).
5. Celý web musí běžet přes HTTPS (nginx konfigurace přesměrování na HTTPS už v repu je).

Ruční varianta (bez pluginu) je také možná: statický `public/manifest.json` + `<link rel="manifest">` + vlastní `public/sw.js` registrovaný přes `navigator.serviceWorker.register`. Protože plugin už v projektu je, `InjectManifest` je menší změna.

## 5. Backend: pywebpush + VAPID

- **Klíče:** stačí jeden pár VAPID pro celý server. Generují se přes `vapid --gen` (py_vapid, vytvoří `private_key.pem` a `public_key.pem`). `vapid --applicationServerKey` vypíše veřejný klíč pro frontend. Alternativa je `openssl ecparam -name prime256v1 -genkey -noout -out private_key.pem`. Při změně klíče přestanou platit všechny dosavadní subscriptions. ([py_vapid][pyvapid], [pywebpush][pywebpush])
- Privátní klíč patří do `.env` nebo do souboru mimo git, nikdy ne do repa. Do `.env.example` přidat jen názvy proměnných (např. `VAPID_PRIVATE_KEY`, `VAPID_PUBLIC_KEY`, `VAPID_SUBJECT`).
- **Claim `sub`:** povinný, ve tvaru `mailto:...` nebo `https://...`. Je to kontakt pro provozovatele push služeb. ([py_vapid][pyvapid])
- **Odeslání:**
  ```python
  from pywebpush import webpush, WebPushException
  try:
      webpush(subscription_info=sub, data=json.dumps(payload),
              vapid_private_key=VAPID_PRIVATE_KEY,
              vapid_claims={"sub": VAPID_SUBJECT},
              ttl=3600, headers={"Urgency": "high", "Topic": "alarm"})
  except WebPushException as ex:
      if ex.response is not None and ex.response.status_code in (404, 410):
          delete_subscription(sub["endpoint"])
  ```
  Výchozí šifrování je `aes128gcm` (RFC 8188). Starší `aesgcm` některé prohlížeče nedešifrují. Claim `aud` doplní pywebpush z endpointu a `exp` nastaví na +12 h. ([pywebpush][pywebpush])
- **Ukládání (MariaDB):** tabulka např. `PushSubscriptions(Id, UserId → Users, Endpoint UNIQUE, P256dh, Auth, UserAgent/DeviceLabel, CreatedAt, LastSuccessAt)`. Jeden uživatel může mít víc zařízení. Na `endpoint` použít upsert, protože se při opakovaném subscribe může změnit. Endpointy Apple mají doménu `*.push.apple.com`, Chrome FCM.
- **API:** `POST /api/push/subscribe` (JWT, uloží nebo aktualizuje subscription), `DELETE /api/push/subscribe` (odhlášení zařízení), `GET /api/push/vapid-public-key`.
- **Expirace:** při 404/410 řádek smazat. Frontend při každém startu PWA může zavolat `pushManager.getSubscription()` a výsledek znovu poslat na server (upsert), aby se obnovené subscription synchronizovaly.

## Doporučení pro LufiHome

1. **Web Push přidat jako nový kanál vedle Pushbulletu**, ne místo něj. `modules/Notification.py` rozšířit tak, aby pro uživatele s `SendMsg == 'yes'` poslal push na všechna jeho zařízení. Pushbullet nechat jako zálohu, dokud se Web Push neosvědčí.
2. **Frontend:** přepnout PWA plugin na `InjectManifest`, napsat vlastní `src/service-worker.js` (`push` + `notificationclick`) a do nastavení účtu přidat tlačítko „Povolit notifikace na tomto zařízení“. Na iPhonu bez instalace na plochu zobrazit návod.
3. **Backend:** přidat do `requirements.txt` `pywebpush`, vytvořit tabulku `PushSubscriptions`, tři endpointy výše a mazání subscriptions při 404/410. VAPID klíče brát z `.env`.
4. **Payload:** malý JSON (`title`, `body`, `url`, volitelně `image`, `tag`). Pro poplach použít `Urgency: high`, rozumné `TTL` (např. 1 h) a `Topic` / `tag` podle typu události, aby se notifikace nevršily.
5. **Snímek z kamery:** posílat jen URL na krátkodobě platný, autentizovaný odkaz. Android ho zobrazí v notifikaci, iPhone ne, tam po klepnutí otevřít stránku se snímkem.
6. **Testovat** na produkčním buildu přes HTTPS na skutečném iPhonu (iOS 16.4+, nainstalovaném na plochu) a na Androidu s Chromem.
7. Declarative Web Push (iOS 18.4+) zatím nepoužívat. Případně později přidat do payloadu pole `web_push: 8030` pro spolehlivější zobrazení na iOS.

## Zdroje

- [WebKit: Web Push for Web Apps on iOS and iPadOS][wk-164]
- [Apple Developer: Sending web push notifications in web apps and browsers][apple]
- [WebKit: Meet Declarative Web Push][wk-decl]
- [WebKit: Features in Safari 26.0][wk-26]
- [MDN: ServiceWorkerRegistration.showNotification()][mdn-show]
- [MDN browser-compat-data: ServiceWorkerRegistration.json][bcd]
- [web.dev: The Web Push Protocol][webdev]
- [Vue CLI: @vue/cli-plugin-pwa][vuecli-pwa]
- [pywebpush (GitHub)][pywebpush]
- [py_vapid (GitHub)][pyvapid]
- [MacRumors: Apple Walks Back Decision to Disable Home Screen Web Apps in the EU][eu] (sekundární zdroj s citací vyjádření Apple)

[wk-164]: https://webkit.org/blog/13878/web-push-for-web-apps-on-ios-and-ipados/
[apple]: https://developer.apple.com/documentation/usernotifications/sending-web-push-notifications-in-web-apps-and-browsers
[wk-decl]: https://webkit.org/blog/16535/meet-declarative-web-push/
[wk-26]: https://webkit.org/blog/17333/webkit-features-in-safari-26-0/
[mdn-show]: https://developer.mozilla.org/en-US/docs/Web/API/ServiceWorkerRegistration/showNotification
[bcd]: https://github.com/mdn/browser-compat-data/blob/main/api/ServiceWorkerRegistration.json
[webdev]: https://web.dev/articles/push-notifications-web-push-protocol
[vuecli-pwa]: https://cli.vuejs.org/core-plugins/pwa.html
[pywebpush]: https://github.com/web-push-libs/pywebpush
[pyvapid]: https://github.com/web-push-libs/vapid/tree/main/python
[eu]: https://www.macrumors.com/2024/03/01/apple-walks-back-decision-to-disable-eu-web-apps/
