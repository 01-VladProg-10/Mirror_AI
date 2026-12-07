# Inteligentne lustro — audyt i propozycja głosu

Data przeglądu: 19 listopada 2026.  
Źródło faktów: kod w tym repozytorium. Nic nie zostało zmienione.

To nie jest jeszcze asystent. Działa podgląd z kamery, odbity jak w lustrze, oraz polski zegar. Nie ma mikrofonu, mowy, modelu językowego ani sterowania urządzeniami. Głos należy dołożyć obok tego, co już jest: przeglądarka zostaje ekranem, kamerą, mikrofonem i głośnikiem, a Django decyduje, co zrobić z wypowiedzią.

Poniższy plan zastępuje wcześniejszą propozycję z płatnymi silnikami głosu. Obowiązuje wariant darmowy i cztery etapy.

---

## 1. Co jest w kodzie

Dwa programy, uruchamiane ręcznie.

**Frontend** (`frontend/`): Vite 6 i TypeScript 5.7, bez Reacta. Strona to `index.html`, logika to jeden plik `src/main.ts`, wygląd to `src/style.css`.

**Backend** (`backend/`): Django 6.1.3. Jedyna trasa to `GET /api/now/` w `backend/mirror/views.py`. Nie ma modeli, logowania, middleware ani szablonów.

Vite na porcie 5173 przekazuje `/api` pod `http://127.0.0.1:8001`. Ten adres jest wpisany na sztywno w `frontend/vite.config.ts`.

Django ma skonfigurowane SQLite, ale nic z tej bazy nie czyta ani do niej nie pisze. `DEBUG` jest włączone, a `SECRET_KEY` to dosłowny tekst `dev-mirror-local-only` w `backend/config/settings.py`.

Nie ma pliku `.env`, testów, Dockera ani kodu sprzętu. W repozytorium nie występuje Raspberry Pi, GPIO, czujnik, mikrofon ani głośnik.

### Działa

- Kamera jest odbita przez CSS `scaleX(-1)`. Pobierany jest tylko obraz (`audio: false`), a element wideo jest wyciszony.
- Gdy brak zgody na kamerę, strona to wyjaśnia i może spróbować ponownie po nadaniu uprawnienia.
- Zegar odpytuje Django co sekundę. Odpowiedź ma postać `{"time": "HH:MM", "day": "środa, 18 listopada"}`. Nazwy dni i miesięcy są na sztywno po polsku, strefa to `Europe/Warsaw`.
- Głośność to suwak od 0 do 100. Ruch zmienia liczbę na ekranie. Nie zmienia żadnego urządzenia audio.

### Tylko rysunek

Cztery schematy SVG opisują przyszły produkt: przebieg udany, świadome przerwanie, złe dane i awarię systemu. Żaden kod ich nie wykonuje.

### Brakuje do asystenta

Słowa wybudzającego, rozpoznawania mowy, modelu, syntezy mowy, pamięci rozmowy, pogody, kalendarza, zadań, wiadomości, przypomnień, oświetlenia oraz jakiejkolwiek ścieżki, którą model mógłby zmienić ekran.

### Co poprawić, zanim dojdzie głos

Inaczej `main.ts` stanie się nie do utrzymania.

- Rozdzielić kamerę, zegar i głośność na osobne moduły.
- Przestać pytać serwer co sekundę o zegar, który pokazuje tylko minuty. Pobrać czas raz i dalej liczyć go lokalnie.
- Brać adres API z konfiguracji. Port proxy psuje się, gdy Django nie stoi na 8001.
- Dodać dźwięk tak, żeby nie restartować kamery. Drugie `getUserMedia`, które podmieni strumień wideo, wygasi lustro.
- Traktować serwer deweloperski Django jako jeden proces. Dwusekundowa transkrypcja w obecnym, synchronicznym widoku zatrzyma zegar.

### Bezpieczeństwo — fakty, nie obawy na przyszłość

Sekret jest w kodzie, debug jest włączony, API nie ma uwierzytelnienia. Dopóki wszystko zostaje na localhost, da się z tym żyć. Nie wolno wystawiać przyszłego endpointu głosu poza ten komputer bez osobnego zabezpieczenia.

---

## 2. Wariant, który ma działać i być głównie darmowy

Cel: rozmowa głosowa po polsku na komputerze, który już stoi przy tym projekcie (Windows, przeglądarka, Django, Vite, kamera). Bez abonamentu, bez karty płatniczej i bez dokładania sprzętu.

| Warstwa | Wybór | Dlaczego ten, a nie droższy |
| --- | --- | --- |
| Start rozmowy | Przycisk „Mów” na lustrze | Działa od razu. Płatne słowo wybudzające (Porcupine) odpada. Ciągły nasłuch dochodzi później, darmowym openWakeWord, jeśli fraza będzie naprawdę potrzebna |
| Mowa na tekst | Web Speech API w Chrome albo Edge | Zero złotych, zero instalacji, polski `pl-PL`. Dźwięk idzie do usługi mowy przeglądarki, nie do naszego serwera. To ograniczenie darmowej ścieżki, nie błąd |
| Mózg | Gemini Flash, darmowy próg w Google AI Studio | Jedyny darmowy model, który sensownie woła narzędzia i mówi po polsku. Klucz zostaje tylko w Django. Po wyczerpaniu limitu lustro mówi, że asystent jest chwilowo niedostępny, a zegar i kamera działają dalej |
| Tekst na mowę | `speechSynthesis` i polski głos Windows (np. Paulina albo Zofia) | Już jest w systemie. Suwak 0–100 ustawia `utterance.volume`. Piper jest lepszy, ale to dodatkowa instalacja — nie jest potrzebny, żeby usłyszeć odpowiedź |
| Pamięć | Krótka lista tur w pamięci procesu, potem SQLite | Baza już jest skonfigurowana i pusta. Nie trzeba nowej usługi |

Czego świadomie nie bierzemy na start: OpenAI Realtime, ElevenLabs, Deepgram, Porcupine, Claude. Są lepsze w brzmieniu albo w opóźnieniu i kosztują albo wymagają konta płatniczego.

W pełni lokalny zapas, też za 0 zł, ale nie jako pierwszy krok: Ollama z małym modelem, faster-whisper i Piper. Wchodzi dopiero wtedy, gdy darmowy próg Gemini nie wystarcza albo mowa nie ma wychodzić z komputera. Na Windows ta trójka potrafi nie wstać za pierwszym razem, więc nie blokuje nią działającego wariantu.

Klucz Gemini nie może trafić do Vite. Zmienna z przedrostkiem `VITE_` jest widoczna w przeglądarce.

---

## 3. Cztery etapy wdrożenia

Każdy etap kończy się czymś, co da się pokazać na lustrze. Nie ma etapu „sama architektura”.

### Etap 1 — Mózg odpowiada tekstem

Lustro dostaje jedną turę: tekst wchodzi, tekst wychodzi, model może zapytać o godzinę.

- Django: `POST /api/voice/turn`. Ciało to `{ "text": "..." }`. Odpowiedź to `{ "reply": "...", "volume": null }`.
- Wywołanie Gemini idzie z serwera. Klucz jest w zmiennej środowiska, nie w kodzie frontu.
- Jedno narzędzie: `get_local_time`, czyli obecny zegar warszawski. Model nie wymyśla pogody.
- Gdy brak klucza, brak sieci albo limit, endpoint zwraca spokojny komunikat, a `GET /api/now/` działa jak dotychczas.
- Na stronie, tymczasowo, pole tekstu i odpowiedź z boku. Środek zostaje kamerą. Pole znika w etapie 2.

Pliki: `backend/mirror/providers/base.py`, `backend/mirror/providers/gemini.py`, `backend/mirror/tools.py`, nowa trasa w `backend/config/urls.py`, odczyt klucza w `backend/config/settings.py`.

Test: „która jest godzina” zwraca czas z Django. „jaka jest pogoda” jest odmową, nie zmyśloną prognozą.

### Etap 2 — Da się powiedzieć i usłyszeć

Przycisk „Mów” uruchamia rozpoznawanie w przeglądarce. Wynik leci do etapu 1. Odpowiedź czyta głos systemu.

- Rozpoznawanie: `SpeechRecognition`, język `pl-PL`, jedna wypowiedź na klik.
- Odtwarzanie: `SpeechSynthesisUtterance`. Głośność bierzemy z istniejącego suwaka (`value / 100`).
- Stany na krawędzi, nie na twarzy: słucham, myślę, mówię, błąd.
- Kamera się nie restartuje. Mikrofon przeglądarki jest osobno od `getUserMedia` wideo.
- Brak wsparcia Web Speech (inna przeglądarka) zostawia pole tekstu z etapu 1.

Pliki: `frontend/src/voice.ts`, podpięcie w `frontend/src/main.ts`, styl stanu w `frontend/src/style.css`. Backend się nie zmienia.

Test: klik, zdanie po polsku, słychać odpowiedź, suwak na 0 ją wycisza, obraz z kamery nie mruga.

### Etap 3 — Model rusza lustrem

Model przestaje tylko mówić. Woła narzędzia, a Django je wykonuje.

- `get_local_time` — już z etapu 1.
- `set_volume` — liczba 0–100. Django oddaje ją w odpowiedzi, strona przesuwa suwak i ustawia głośność kolejnych kwestii.
- `mirror_capabilities` — lista tego, co lustro naprawdę umie. Dzięki temu model nie obiecuje kalendarza, wiadomości ani światła.
- Krótka historia ostatnich tur w SQLite, przypięta do jednego urządzenia. Dźwięku nie zapisujemy.

Test: „ustaw głośność na 20” przesuwa pasek. „co potrafisz” wymienia godzinę i głośność. Pytanie o pogodę nadal jest odmową.

### Etap 4 — Ciągły nasłuch, nadal za darmo

Dopiero gdy etapy 1–3 są stabilne.

- Zamiast samego kliknięcia: lokalny openWakeWord albo detektor mowy, fraza do ustalenia. Gotowego darmowego „Hey Mirror” w repozytorium nie ma, więc frazy nie obiecujemy z góry.
- Przerywanie: nowa mowa zatrzymuje `speechSynthesis`.
- Gdy limit Gemini padnie na stałe: ten sam interfejs dostawcy, pod spodem Ollama. Strona i narzędzia zostają.
- Angielski jako drugi język rozpoznawania, przełączany jawnie, nie zgadywany po jednym słowie.

Ten etap można odłożyć. Lustro po etapie 3 już rozmawia.

---

## 4. Czego ten wariant nie udaje

- Web Speech nie jest offline i nie jest prywatnym mikrofonem. Kto chce, żeby nagranie nie wychodziło z komputera, przechodzi później na faster-whisper. To nie jest etap 1.
- Darmowy próg Gemini ma limit dzienny. Po nim zostaje kamera, zegar i komunikat. Nie dokładamy karty.
- Pogoda, kalendarz, wiadomości, przypomnienia i światło nie wchodzą do tych czterech etapów. Nie ma ich w kodzie. Dodanie ich jako tekstu w prompcie skłoni model do zmyślania.
- Słowo wybudzające nie jest warunkiem pierwszej działającej rozmowy.

---

## 5. Kolejność, której się trzymamy

1. Tekstowa tura z darmowym Gemini i prawdziwą godziną.
2. Przycisk, rozpoznawanie w przeglądarce, głos Windows, suwak.
3. Narzędzia: godzina, głośność, lista możliwości, krótka pamięć.
4. Ciągły nasłuch i lokalny zapas modelu, gdy pierwsze trzy etapy już stoją.

Kod lustra przy tej aktualizacji planu nie został zmieniony. Wdrożenie zaczyna się od etapu 1 po akceptacji.
