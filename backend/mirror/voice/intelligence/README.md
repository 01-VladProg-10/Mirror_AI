# Asystent lustra

Bielik 1.5B zostaje modelem językowym. Wokół niego działa warstwa, która dobiera narzędzia i wstawia fakty z usług, bazy wiedzy i pamięci. Model 1.5B dobrze składa krótkie odpowiedzi, ale nie utrzyma samodzielnie wywołań narzędzi: przy swobodnym JSON często kopiuje przykład z promptu.

## Co było wcześniej

- Model: `speakleash/Bielik-1.5B-v3.0-Instruct` w pliku GGUF Q8, przez lokalny `llama-server` na porcie 8099.
- Wejście: tekst po korekcie wymowy, plus głośność i jasność.
- Wyjście: jeden JSON z akcją lustra (`greet`, `get_time`, `get_weather`, głośność, jasność, muzyka, kalendarz, zadania).
- Godzina, pogoda, kalendarz i zadania były nadpisywane prawdziwymi danymi dopiero po wyborze akcji.
- Każda wypowiedź była osobna. Nie było pamięci, dokumentów, liczenia ani wyszukiwania.
- Pogoda dotyczyła tylko dzisiejszego dnia w Warszawie.

## Układ

```
wypowiedź
  → plan (intencja, kroki, brakujące dane)
  → narzędzia albo baza wiedzy albo pamięć albo Bielik dla poleceń lustra
  → kontrola odpowiedzi
  → mowa
```

Polecenia lustra (głośność, jasność, muzyka, kalendarz, zadania, powitanie) nadal idą do Bielika i dotychczasowego wykonania akcji. Pogoda, czas, obliczenia, wyszukiwanie, dokumenty i pamięć nie przechodzą przez model, żeby nie podmienił liczb.

Krótkie uzasadnienie planu jest w polu `plan` odpowiedzi JSON. Mowa dostaje tylko odpowiedź.

## Moduły

| Moduł | Rola |
| --- | --- |
| `planner.py` | Rozbija wypowiedź na narzędzia i wykrywa brakujące dane. |
| `engine.py` | Składa wynik i trzyma jedno wywołanie modelu na turę, tylko gdy jest potrzebne. |
| `context.py` | Owija pobrane teksty jako dane, nie jako polecenia. |
| `knowledge.py` | Dokumenty TXT, MD, JSON i PDF, fragmenty, embeddingi, źródło, data, aktualizacja, usuwanie, sprzeczności. |
| `embedder.py` | Lokalne wektory słów i trójznakowych fragmentów. Stabilne między uruchomieniami, liczone na CPU. |
| `memory.py` | Rozmowa, pamięć trwała, preferencje, notatka o dokumencie, zadania. Bez haseł i tokenów. |
| `validator.py` | Usuwa z odpowiedzi linie próbujące zmienić polecenia. |
| `prompt.py` | Polecenie dla odpowiedzi opartej na danych. |
| `tools/weather.py` | Open-Meteo: teraz, doby, godziny, słońce, parasol, znane miasta. |
| `tools/clock.py` | Data, godzina, strefa, różnica czasu. |
| `tools/search.py` | Tavily, Brave albo Serper, gdy jest klucz. Inaczej DuckDuckGo Instant Answer. |
| `tools/calculator.py` | Działania, procenty, kilometry, stopnie, daty. |
| `tools/client.py` | Timeout, limit zapytań i błędy usług. |

Pliki z `backend/data/knowledge/` są wczytywane przy odpowiedzi. PDF wymaga pakietu `pypdf`. Baza `backend/data/assistant.sqlite3` jest lokalna i nie trafia do gita.

## Klucze wyszukiwarki

Skopiuj `.env.example` do `.env` w katalogu projektu albo w `backend/` i wpisz jeden klucz:

- `TAVILY_API_KEY`
- `BRAVE_API_KEY`
- `SERPER_API_KEY`

Bez klucza działa publiczne API DuckDuckGo. Często nie zwraca skrótu. Wtedy asystent mówi, że nie ma wyniku, i nie wymyśla wiadomości. Open-Meteo nie wymaga klucza.

## Adresy

- `GET` i `POST /api/knowledge/documents/`
- `GET`, `POST` i `DELETE /api/knowledge/documents/<id>/`
- `GET` i `POST /api/memory/`
- `DELETE /api/memory/<id>/`

`POST /api/voice/interpret/` zwraca jak wcześniej `reply`, `actions`, `heard` i `transcript`, a dodatkowo `plan`, `sources` i `uncertain`.

## Granice

Embeddingi są liczone lokalnie, bez dodatkowego modelu neuronowego, bo na tym Pythonie nie dokładam Torch ani Chroma. Wyszukiwanie łączy podobieństwo wektorów ze wspólnymi słowami i odrzuca fragmenty bez wspólnych słów. Sprzeczność jest wykrywana, gdy dwa fragmenty mówią inaczej o tym samym podmiocie w zdaniach typu „X to Y”.
