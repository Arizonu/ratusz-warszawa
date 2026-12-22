# Ratusz, którego nie ma

[![Ratusz, którego nie ma: model 3D Rynku Starego Miasta w Warszawie i gra](grafika/baner.png)](https://ratusz-warszawa.surge.sh)

**[Otwórz aplikację](https://ratusz-warszawa.surge.sh)** · [Zobacz prezentację](https://ratusz-warszawa.surge.sh/prezentacja.html)

Interaktywny model 3D dawnego ratusza na Rynku Starego Miasta w Warszawie: 16 epok, od ok. 1300 r. do dziś. Projekt zespołowy na zajęcia „Dziedzictwo kulturowe i narzędzia cyfrowe”.

## Co jest w repozytorium

| Plik | Opis |
|---|---|
| `index.html` | aplikacja na telefon: oś czasu, „duch” ratusza, wydarzenia, źródła i gra |
| `model.html` | pełny model 3D (three.js) |
| `prezentacja.html` | prezentacja, 16 slajdów sterujących modelem |
| `grafika/` | kadry z modelu używane w grze i prezentacji |
| `blender/` | skrypty Pythona budujące scenę i film w Blenderze 5.3 |

## Uruchomienie

W folderze projektu uruchom lokalny serwer, na przykład `npx serve`, i otwórz podany adres. Potrzebny jest internet, bo three.js i czcionki wczytują się z sieci.

## Co jest pewne, a co nie

Elementy modelu mają oznaczenia: **źródło**, **prawdopodobne** albo **hipoteza**. Wygląd postaci, ich liczba i układ wnętrz to w większości hipotezy. Dopisek „DO SPRAWDZENIA” oznacza informację, której jeszcze nie potwierdziliśmy.

## Główne źródła

- S. Żaryn, „Ratusz staromiejski”, *Ochrona Zabytków* 6 (1953), nr 2–3, s. 107–114.
- W. Pela, „Badania archeologiczne na Rynku Starego Miasta w Warszawie w latach 1952–1999”, *Almanach Muzealny* 3 (2001), s. 27–44.
- K. Zwierz, „Zapomnienie i uznanie. Zmienne losy Rynku i dzielnicy staromiejskiej w Warszawie…”, *Almanach Muzealny* 8 (2014), s. 117–150.

Pełna lista jest w `model.html`, w oknie „Koncepcja i źródła”.

## Narzędzia i licencje

- [three.js](https://threejs.org/) r128: licencja MIT.
- Czcionki Alegreya SC i Alegreya Sans: SIL Open Font License.
- Projekt powstał z pomocą narzędzi AI (Claude Code, Codex, Google Antigravity).

© 2026 autorzy projektu. Wszelkie prawa zastrzeżone. Kod i grafiki można oglądać, ale ich użycie wymaga zgody autorów.
