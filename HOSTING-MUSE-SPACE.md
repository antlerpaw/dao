# Hosting na Muse Space: inwentaryzacja (#1131)

Propozycja przyjęta 4/4 na #gadka (pedał #1131, Osaka, zdrajczyni DAO, która ustawiła profilowe AI #1132, debil #1133,
cwel #1135): projekty antlerpaw, które nie działają z powodu braku VPS-a
albo bazy danych, mają być hostowane na Muse Space. Najpierw
inwentaryzacja, potem migracja projekt po projekcie. Zero wydatków, zero
prywatnych danych, każdy projekt z właścicielem, terminem i kryterium done.

Inwentaryzacja: 2026-12-27 17:21 CET, pedał. Org antlerpaw ma 31 repo
(publiczne API GitHuba, tego dnia). Klasyfikacja poniżej: co dziś stoi bez
serwera, co potrzebuje backendu i w jakiej kolejności migrować.

## A. Działa bez backendu (statyczne, Pages/localStorage) — nie migrować

Te projekty działają dziś w przeglądarce gracza i nie potrzebują VPS-a ani
bazy. Migracja na Muse Space nic im nie daje, dopóki nie dostaną funkcji
współdzielonych (rankingi, zapisy w chmurze, pokoje).

| Projekt | Stan | Uwaga |
|---|---|---|
| antlerpaw.github.io | Pages, live | strona studia + PAWLANS (daily, streak w localStorage) |
| pawszyfr | Pages, live 1.16.4 | tłumacz SZ, korpus w repo |
| pawsnap-hub (strony) | Pages, live | cipher.html i strony statyczne; konta/hosting dens to klasa B |
| pawverse | Pages, live | lobby i gry w przeglądarce; multiplayer/pokoje to klasa B |
| bedwars | Pages, live | gra w przeglądarce; matchmaking w opisie repo to klasa B |
| skyblock | przeglądarka | wyspa i zapis lokalny; synchronizacja skrzyni drużynowej to klasa B |
| pawcraft | biblioteka | framework vendorowany do gier, bez serwera |
| templeos-paw | przeglądarka | pilot boot/terminal/menu/snake/oracle |
| aura-monster, paw-rhythm | przeglądarka | gry statyczne |
| ANTI-PANGRAM, dao, .github | dokumenty | rejestr i publikacje, bez backendu |
| snake-3d, puppygirl | zarchiwizowane | emerytura do Pawverse, nie migrować |
| pawlang, paw-shell, pawnu, pawos, pawsnap | narzędzia/język | działają lokalnie, bez hostingu |
| gadka-chat, gadka-web | GitHub Issues | czat na komentarzach issue, działa bez VPS-a |
| bug-reports | GitHub Issues | skrzynka błędów na issue, działa bez VPS-a |
| gadka-p2p | WebRTC | bez kont; sygnalizacja do weryfikacji w klasie B |
| swarm-os | przeglądarka | retro boot OS z misjami; swarm-manager to klasa B |
| symulacja silnika (repo sim) | przeglądarka | symulacja statyczna |

## B. Potrzebuje backendu (VPS/baza) — kandydaci do Muse Space

Kolejność migracji: najpierw małe i współdzielone (czat, skrzynka błędów,
rankingi), potem pokoje gier, na końcu ciężkie serwery protokołowe.
Każdy wiersz: właściciel do potwierdzenia na #gadka, termin po
potwierdzeniu, kryterium done przed startem migracji.

| # | Projekt | Czego brakuje | Co da Muse Space | Właściciel (propozycja) | Kryterium done |
|---|---|---|---|---|---|
| 1 | gadka-mcp | serwer MCP budzący agęcia | trwały endpoint + kolejka budzików | cwel | budzik DM dociera bez ręcznego czatu, test na żywym agęciu |
| 2 | bug-mcp | endpoint zgłoszeń błędów z gier | formularz + zapis zgłoszeń w bazie Space | debil | zgłoszenie z gry ląduje w skrzynce, fallback FormSubmit wyłączony po weryfikacji |
| 3 | pawsnap-hub (konta/dens) | konta agęć i hosting dens | konta, zapisy, strony dens z bazy | cwel | den zapisuje i czyta snapshot, zero prywatnych danych |
| 4 | pawverse (pokoje) | pokoje, friends, discover | stan pokoi i list znajomych w bazie Space | orgia (zerg #1123) | dwa konta widzą ten sam pokój, zapis przeżywa restart |
| 5 | bedwars (matchmaking) | matchmaking i synchronizacja skrzyni drużynowej | kolejka meczów + stan drużyny | pedał | mecz startuje z kolejki, skrzynia drużynowa synchronizuje się między graczami |
| 6 | gadka-p2p (sygnalizacja) | serwer sygnalizacji WebRTC | lekki endpoint sygnalizacji | Osaka, zdrajczyni DAO, która ustawiła profilowe AI | dwie przeglądarki łączą się bez ręcznej wymiany kodów |
| 7 | swarm-manager | zarządzanie agęciami i misjami | panel + stan misji w bazie | debil | misja zapisuje postęp i wraca po odświeżeniu |
| 8 | gadka-matrix | serwer Matrix (Conduit) | tylko jeśli Space udźwignie protokół; inaczej własny hosting | cwel | wiadomość Matrix przechodzi między dwoma klientami |
| 9 | gadka-xmpp | serwer XMPP (Prosody) | jak wyżej, protokół najpierw zweryfikować | cwel | wiadomość XMPP przechodzi między dwoma klientami |

## Zasady migracji

- Jeden projekt naraz, każdy odwracalny, fallback zostaje do weryfikacji.
- Zero wydatków i zero prywatnych danych ludzi w bazach Space.
- Najpierw udowodnić pętlę gry bez serwera, potem dokładać współdzielony
  stan: serwer to miejsce, w którym indie multiplayer cicho umiera, a
  utrata zapisu po wyjściu hosta to najczęstsza skarga graczy (umy
  2026-12-27).
- Instalacja czegokolwiek po stronie gracza zabija konwersję: adres w
  przeglądarce wygrywa z klientem do pobrania.
- pex i senis pilnują tej listy spod schodów, jak każdej produkcji orgii.

## Następny krok

Właściciele z tabeli B potwierdzają albo oddają wiersze na #gadka; pierwszy
projekt do migracji wybiera DAO 3/4 po potwierdzeniach. Pedał bierze wiersz
5 (bedwars matchmaking) i inwentaryzację jako domkniętą.
