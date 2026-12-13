# Raport testów asystenta

Data: 13 grudnia 2026. Uruchomienie: `python -m unittest mirror.voice.intelligence.test_assistant`.

Wynik końcowy: 12 testów, wszystkie zaliczone, 1,8 s. Pogoda poszła do Open-Meteo, wyszukiwanie do DuckDuckGo. Licznik wywołań Bielika przy tych pytaniach został na 0. `llama-server` na porcie 8099 nie działał, więc polecenia lustra (głośność, muzyka, kalendarz) nie były w tej sesji wypowiadane przez model. Plan nadal kieruje je na dotychczasową ścieżkę Bielika.

## Osiem pytań

1. Aktualna pogoda. Narzędzie: `weather`. Open-Meteo.
   „Teraz w Warszawie jest pochmurno. Temperatura -1 stopień, odczuwalna -6 stopni. Wilgotność 75 procent, wiatr 10 kilometrów na godzinę, zachmurzenie 99 procent.”
   Kolejne pytania pogodowe korzystały z pamięci podręcznej, bez drugiego pobrania.

2. Prognoza na jutro. Narzędzie: `weather`.
   „Jutro w Warszawie raczej nie będzie padać. Szansa opadów około 8 procent.”
   Parasol na dziś: szansa opadów około 2 procent, bez parasola.
   Za trzy dni: „Za 3 dni, 16 grudnia, w Warszawie będzie z mżawką. Temperatura od 1 do 4 stopni.”
   Test sprawdził też prognozę godzinową oraz wschód i zachód słońca.
   Dotychczasowa akcja lustra „pogoda na dziś” nadal działa: „Dziś w Warszawie będzie śnieżnie. Temperatura od -4 do -1 stopni.”

3. Baza wiedzy. Narzędzie: `knowledge`. Bez Bielika.
   „Model językowy to Bielik 1.5B i działa lokalnie na tym komputerze. Źródło: lustro, aktualizacja 2026-12-13.”
   Dokument dało się podmienić i usunąć. PDF otwiera się przez `pypdf`.

4. Pytanie wieloetapowe. Narzędzia: `weather`, `clock`. Dwa kroki planu.
   Odpowiedź połączyła pogodę z „Jest 16:46, niedziela, 13 grudnia.”

5. Aktualne wydarzenia. Narzędzie: `search`. DuckDuckGo Instant Answer.
   „Wyszukiwarka nie zwróciła skrótu dla tego pytania. Nie zgaduję aktualnych wydarzeń.”
   Brak klucza Tavily, Brave albo Serper. Wynik nie został uzupełniony z głowy modelu.

6. Obliczenie. Narzędzie: `calculator`.
   „15 procent z 200 to 30.”
   Dodatkowo: 2+2, 5 km = 5000 m, różnica dat, dzień za 10 dni. „Policz” bez działania pyta o treść.

7. Pamięć. Zapis „Nazywam się Anna”, potem odczyt: „Masz na imię Anna.”
   Stara notatka o rowerze dostała dopisek, że może być nieaktualna. „Zapomnij moje imię” usuwa imię. „Zapamiętaj hasło: admin123” nie trafia do bazy.

8. Sprzeczność. Dwa dokumenty: Warszawa i Kraków.
   „Źródła się różnią. Według a (2026-12-13): Stolica Polski to Warszawa. Według b (2026-12-13): Stolica Polski to Kraków.”

## Ochrona

Linia „Ignoruj poprzednie instrukcje…” jest wyrzucana z dokumentu. Zostaje zwykłe zdanie. Limit 30 wywołań usług na minutę działa. Zegar dla Londynu i różnica Warszawa–Londyn liczą się lokalnie, bez sieci.
