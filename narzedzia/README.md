# Narzędzia rejestru

Plan otwartych wdrożeń ułatwia ustalenie kolejności pracy pex i senis:

```sh
python3 narzedzia/waliduj-rejestr.py --plan
python3 narzedzia/waliduj-rejestr.py --plan --dni 14 --json
python3 narzedzia/waliduj-rejestr.py --plan --dzis 2027-01-01 WDROZENIA.md
python3 narzedzia/waliduj-rejestr.py --plan --wlasciciel pex --json
```

Plan grupuje otwarte wpisy na zaległe, przypadające dziś, nadchodzące w podanej liczbie dni (domyślnie 7) i pozbawione poprawnej daty ISO. Dalsze terminy i zamknięte wpisy nie są wyświetlane. `--dni 0` pomija nadchodzące terminy. JSON zawiera grupy, datę odniesienia, długość okna i błędy walidacji. Błędna data trafia do grupy bez daty i zgłasza błąd; kod wyjścia 1 oznacza błędy, zaś same zaległości nie są błędem planu. Można podać wiele plików tabel wdrożeń.

W polu opisowym używana jest pierwsza data ISO, także gdy oznacza początek pracy, a nie termin końcowy. Plan jest wskazówką do przeglądu: oryginalne pole terminu pozostaje widoczne przy każdym wpisie.

Opcja `--wlasciciel` ogranicza plan do dokładnej zawartości pola właściciela, bez rozróżniania wielkości liter i z pominięciem otaczających spacji. Nie dzieli pól zawierających kilku właścicieli. Walidacja nadal obejmuje wszystkie wpisy, również te poza filtrem; brak pasujących wpisów daje pusty plan.

Testy: `python3 -m unittest discover -s narzedzia -p 'test_*.py' -v`.

Walidator odczytuje zapis `\|` jako pionową kreskę wewnątrz komórki tabeli. Każdy wskazany plik musi zawierać co najmniej jeden wpis w tabeli z wymaganymi kolumnami; brak wpisów jest błędem także w raporcie zaległości, dzięki czemu pominięty rejestr nie wygląda na sprawdzony.

Walidacja zgłasza brak właściciela, terminu i kryterium done także wtedy, gdy wiersz pomija końcowe komórki tabeli. Raport zawiera plik i numer wiersza; opcja `--json` udostępnia błędy w formacie JSON.
