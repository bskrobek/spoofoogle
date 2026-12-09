# Spoofoogle

[English](README.md) · [Kreator konfiguracji](docs/pl/first-run.md) · [Instalacja](docs/pl/installation.md) · [Konfiguracja](docs/pl/configuration.md) · [Rozwiązywanie problemów](docs/pl/troubleshooting.md)

> **Projekt w aktywnym rozwoju · eksperymentalna wersja alfa.** Funkcje, instalacja i konfiguracja mogą się zmieniać. Mogą występować błędy i niedopracowane ścieżki obsługi; zgodność z każdym głośnikiem i wersją firmware nie jest gwarantowana. Sprawdź działanie u siebie przed codziennym użytkowaniem. Zgłoszenia błędów i pomoc w rozwoju są mile widziane.

Lokalny most asystenta głosowego dla Google Home Mini (Gen1) i Nest Mini (Gen2): rozpoznawanie Whisper, synteza Piper i sterowanie Home Assistant. Odpowiedzi korzystają z natywnego połączenia głosowego głośnika. Każde urządzenie ma osobną rozmowę i przypisany pokój.

**Wydanie eksperymentalne.** Zgodność zależy od firmware. Mechanizm zgodności TLS zawiera znany unieważniony certyfikat pośredni. Wygenerowanie plików nie potwierdza, że głośnik je zaakceptuje. Każde urządzenie musi przejść test głosowy w konfiguratorze. Projekt nie jest alternatywnym firmware ani oficjalną integracją Google.

<p align="center"><img src="docs/assets/spoofoogle-logo.png" alt="Asystent głosowy Spoofoogle" width="720"></p>

Jeśli Spoofoogle Ci się przydaje, możesz wesprzeć jego rozwój:

[![Postaw mi kawę](https://img.shields.io/badge/Buy_me_a_coffee-FFDD00?style=for-the-badge&logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/bskrobek)

## Zobacz panel

[![Panel Spoofoogle: przegląd, głośniki i ustawienia mowy](docs/assets/ui-collage-pl.png)](docs/assets/ui-overview-pl.png)

Rzeczywisty panel z **syntetycznymi danymi demonstracyjnymi**. Zrzuty są ilustracją; karty konfiguracji mogą się różnić w miarę rozwoju aplikacji. Nazwy urządzeń, aktywność i czasy są przykładami, a nie benchmarkiem ani potwierdzeniem zgodności sprzętu. Osobne widoki: [Przegląd](docs/assets/ui-overview-pl.png) · [Głośniki](docs/assets/ui-speakers-pl.png) · [Mowa i pokoje](docs/assets/ui-speech-pl.png).

## Jak to działa

[![Jak działa Spoofoogle - otwórz diagram w pełnym rozmiarze](docs/assets/how-it-works-pl.svg)](docs/assets/how-it-works-pl.svg)

Rozpoznawanie i synteza mowy działają lokalnie. Codex CLI korzysta z AI w chmurze; opcjonalną alternatywą jest eksperymentalna obsługa OpenAI API. Timery natywne korzystają z protokołu timerów głośnika. Diagram pokazuje główny przepływ, bez wszystkich etapów transportu; odpowiedzi nie korzystają z Cast TTS.

Przerywana ramka obejmuje Twój serwer Linux i sieć lokalną; AI w chmurze znajduje się poza nią. Panel WWW służy do konfiguracji i diagnostyki. Codex CLI korzysta ze zgodnych narzędzi Home Assistant przez MCP.

## Wymagania

- Głośniki wcześniej skonfigurowane w **aplikacji Google Home** i połączone z Twoim Wi-Fi. Najpierw wykonaj pierwsze parowanie w Google Home — Spoofoogle nie zastępuje tej konfiguracji.
- Po konfiguracji w Google Home oraz udanym przygotowaniu i teście głosowym w Spoofoogle możesz zablokować **dostęp głośnika do Internetu** na routerze. Pozostaw komunikację lokalną z serwerem Spoofoogle i Home Assistant, również wykrywanie urządzeń. Serwer Linux nadal potrzebuje Internetu do AI w chmurze i pobierania plików. Przy ponownym przygotowaniu reguły routera muszą umożliwić prowadzony przez kreator, tymczasowy etap pobrania konfiguracji.
- Stale włączony host Linux: Ubuntu 24.04+ lub Debian 13, Python 3.12+, systemd i prywatna sieć IPv4 LAN.
- Serwer i głośniki w tej samej sieci lokalnej, działające mDNS i bezpośrednia komunikacja. Sieć gościnna, izolacja klientów i routowane VLAN-y wymagają dodatkowej konfiguracji.
- Opcjonalnie, do sterowania domem przez HA i powiązania pokoi HA: Home Assistant z głośnikami wykrytymi przez Google Cast i przypisanymi pokojami oraz zgodny serwer HA MCP udostępniający `ha_search`, `ha_get_state`, `ha_call_service`, `ha_get_device`, `ha_list_floors_areas`, `ha_set_device`, `ha_set_area_or_floor` i `ha_get_skill_guide`. Sama wbudowana integracja MCP w HA nie zapewnia tego samego zestawu narzędzi.
- Codex CLI z własnym obsługiwanym logowaniem ChatGPT (domyślny backend; instalowany automatycznie, jeśli go brakuje). OpenAI API jest opcją eksperymentalną z osobnym rozliczeniem.
- Internet do instalacji zależności, pobrania modeli, AI i jednorazowego pobrania własnej konfiguracji głośnika po wyraźnym uruchomieniu tego etapu. Whisper i Piper działają lokalnie. Cały asystent nie jest w pełni offline.

Na początek zalecany jest procesor x86-64. Zużycie RAM zależy od wybranych modeli Whisper/Piper i liczby jednocześnie przetwarzanych wypowiedzi; sama liczba skonfigurowanych głośników nie określa wymaganej pamięci. ARM64 zależy od dostępności pakietów i wydajności CPU.

## Instalacja

Pobierz źródła na serwer Linux i uruchom instalator jako zwykły użytkownik:

```bash
git clone https://github.com/bskrobek/spoofoogle.git
cd spoofoogle
bash install.sh --speech-language pl
```

Katalog musi należeć do tego użytkownika. Możesz też pobrać i rozpakować archiwum źródeł, wejść do jego katalogu i uruchomić `bash install.sh --speech-language pl`.

Wybierz język odpowiedzi i model Whispera, ustaw hasło panelu i otwórz `http://IP_SERWERA_LAN:8088`. Wybierz **PL** albo **EN** na ekranie logowania. Automatycznie otworzy się [kreator pierwszej konfiguracji](docs/pl/first-run.md):

1. Potwierdź sparowanie w Google Home; w razie potrzeby wstrzymaj lokalne przechwytywanie.
2. Połącz AI, następnie przeskanuj sieć i wybierz głośniki.
3. Połącz HA albo pomiń ten krok; lokalne pokoje działają bez HA.
4. Przygotuj każdy głośnik, wykonaj restart i pobieranie według instrukcji, a potem potwierdź słyszalną odpowiedź.

Okno pobierania danych urządzenia trwa **do 5 minut**. **Po restarcie otwórz ten głośnik w aplikacji Google Home i zmień jego głośność**, następnie powiedz „Hey Google” i zadaj pytanie podczas odliczania. Zgoda na jednorazowe pobranie jest domyślnie zaznaczona i można ją odznaczyć. TLS przygotowuje się automatycznie.

Kreator można uruchomić ponownie, a te same ustawienia zmieniać również w zwykłych zakładkach panelu. Paczka nie zawiera prywatnej konfiguracji, danych logowania ani wag modeli.

[Szczegółowa instalacja, tryb bezobsługowy i usuwanie](docs/pl/installation.md).

## Backend AI i zakres testów

**Domyślnym backendem jest Codex CLI**, oparty na działającej instalacji głośników. Instalator zachowuje obecny CLI lub pobiera przypiętą oficjalną paczkę i sprawdza jej SHA-256. Użytkownik loguje się na własne konto ChatGPT w panelu. Zgodne połączenie HA MCP dodaje, jeśli chce sterować Home Assistant; rozmowy i natywne timery mogą działać bez HA. Paczka nie zawiera danych logowania.

**OpenAI API jest opcją eksperymentalną, włączaną świadomie.** Adapter ma testy automatyczne, ale pełna obsługa głosowa z fizycznym głośnikiem nie została jeszcze potwierdzona. Można je wybrać przez `--ai-backend openai` lub w panelu, a następnie przetestować swoją konfigurację. To osobna kwestia od zgodności oczyszczonego publicznego szablonu protokołu z firmware.

## Języki i modele

Cały panel obsługuje PL/EN niezależnie od języka mowy. Katalog głosów obejmuje polski, angielski, niemiecki, francuski, hiszpański, włoski i niderlandzki. Whisper może rozpoznawać wybrany język lub wykrywać go automatycznie. Modele: `tiny`, `base`, `small`, `medium`. Głosy Pipera można pobierać i odsłuchiwać w przeglądarce. Pobranie modelu nie zmienia głosu urządzenia; wybór trzeba zapisać po zakończeniu pobierania.

Domyślne komendy wynikają z **języka rozpoznawania Whispera**: polskie dla PL, angielskie dla EN/auto/innych języków. W **Mowa i pokoje → Komendy lokalne** pola są już wypełnione bieżącymi frazami, jednostkami czasu i liczebnikami. Zmień, usuń lub dopisz linie i zapisz; **Przywróć domyślne** ponownie wypełni zestaw wybranego języka. Każdy język rozpoznawania zachowuje osobny profil, wspólny dla domu lub nadpisany dla głośnika.

Dostosujesz tworzenie/anulowanie timerów, zatrzymywanie dzwonka, kończenie rozmowy i synchronizację urządzeń HA. Szablony timerów przyjmują `{duration}` i opcjonalnie `{name}`; jednostki i liczebniki też można edytować. Dotychczasowe własne zakończenia rozmowy pozostają zachowane. [Przykłady i ustawienia komend](docs/pl/voice-commands.md).

Dostępność języka nie oznacza testów sprzętowych wszystkich poleceń w każdym języku. Podstawowe komendy timerów mają testy automatyczne; interpretacja HA zależy od konfiguracji HA. Więcej: [konfiguracja](docs/pl/configuration.md).

## Bezpieczeństwo i prywatność

Po świeżej instalacji transkrypcje w panelu są włączone z **retencją 24 godzin**; zapis wyłączysz lub zmienisz retencję w **Ustawieniach**. Nagrania dźwięku są domyślnie wyłączone. Ponowna instalacja na istniejącym katalogu zachowuje wybory prywatności.

Korzystaj wyłącznie z własnych lub administrowanych urządzeń i sieci. Transport ma ograniczone uprawnienia sieciowe, a procesy nie działają jako root. Nie wystawiaj portu 8088 do Internetu. OAuth urządzeń oraz klucze AI/MCP pozostają w lokalnych ignorowanych plikach. Nigdy nie publikuj katalogu działającej instalacji. Zobacz [SECURITY.md](SECURITY.md) i [prywatność](docs/pl/privacy.md).

Kod projektu: [MIT](LICENSE). Zależności i modele mają osobne licencje: [informacje o komponentach](THIRD_PARTY_NOTICES.md). Projekt nie jest powiązany z Google.

Testy i przygotowanie czystej paczki opisuje [dokumentacja dla współtwórców](docs/pl/development.md).

Publiczny szablon protokołu ma usunięty historyczny kontekst sesji/logowania i syntetyczne identyfikatory. Na świeżej instalacji sprawdzono przygotowanie przez kreator i natywne odpowiedzi głosowe Gen1 i Gen2 z Codex CLI. To dowód działania w sprawdzonym zakresie, a nie gwarancja dla innych firmware, sieci czy backendu OpenAI API. Wykonaj test każdego własnego urządzenia.

Zacznij od instrukcji [Kreator pierwszej konfiguracji](docs/pl/first-run.md).
